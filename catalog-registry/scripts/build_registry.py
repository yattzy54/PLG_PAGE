#!/usr/bin/env python3
"""Deterministic static registry builder and validator for PlugKeeper Remote Catalog v1."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MODE = "sharded_static"

MAX_MANIFEST_BYTES = 256 * 1024
MAX_REFERENCE_BYTES = 4 * 1024 * 1024
MAX_SHARD_BYTES = 1024 * 1024
DEFAULT_RETENTION_WINDOW = 5
RELEASES_INDEX = "releases/index.json"

ALLOWED_PLUGIN_TYPES = {"effect", "instrument", "midi"}
AU_KEY_RE = re.compile(r"^au:([^\r\n\0]{4})\.([^\r\n\0]{4})\.([^\r\n\0]{4})$")
BUNDLE_KEY_RE = re.compile(r"^bundle:([^\s\0]+)$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HTTPS_RE = re.compile(r"^https://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


class RegistryBuildError(ValueError):
    """Raised when registry input data fails schema or semantic validation."""


def canonical_json_bytes(obj: Any) -> bytes:
    text = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shard_prefix_for_key(key: str) -> str:
    return sha256_hex(key.encode("utf-8"))[:2]


def validate_key(key: str) -> str:
    if not isinstance(key, str):
        raise RegistryBuildError(f"Key must be string, got {type(key).__name__}")
    if AU_KEY_RE.match(key):
        return "au"
    if BUNDLE_KEY_RE.match(key):
        return "bundle"
    raise RegistryBuildError(f"Invalid CatalogKey format: {key!r}")


def validate_https_url(url: Any, field: str, context: str) -> None:
    if url is None:
        return
    if not isinstance(url, str) or not HTTPS_RE.match(url):
        raise RegistryBuildError(f"{context}: {field} must be a valid https:// URL, got {url!r}")


def validate_iso8601_utc(value: Any, field: str, context: str) -> None:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise RegistryBuildError(f"{context}: {field} must be UTC ISO-8601 ending with 'Z', got {value!r}")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryBuildError(f"{context}: invalid {field} timestamp {value!r}: {exc}") from exc


def validate_vendors(vendors: Any) -> tuple[set[str], dict[str, str]]:
    if not isinstance(vendors, list):
        raise RegistryBuildError("vendors.json must be a JSON array")
    vendor_ids: set[str] = set()
    au_code_owner: dict[str, str] = {}
    for idx, v in enumerate(vendors):
        ctx = f"vendors[{idx}]"
        if not isinstance(v, dict):
            raise RegistryBuildError(f"{ctx} must be an object")
        vid = v.get("id")
        vname = v.get("vendorName")
        if not isinstance(vid, str) or not vid:
            raise RegistryBuildError(f"{ctx}: missing id")
        if vid in vendor_ids:
            raise RegistryBuildError(f"{ctx}: duplicate vendor id {vid!r}")
        vendor_ids.add(vid)
        if not isinstance(vname, str) or not vname:
            raise RegistryBuildError(f"{ctx}: missing vendorName")
        validate_https_url(v.get("portalURL"), "portalURL", ctx)
        if not v.get("portalURL"):
            raise RegistryBuildError(f"{ctx}: portalURL is required")
        validate_https_url(v.get("docsURL"), "docsURL", ctx)
        codes = v.get("auManufacturerCodes") or []
        if not isinstance(codes, list):
            raise RegistryBuildError(f"{ctx}: auManufacturerCodes must be an array")
        for code in codes:
            if not isinstance(code, str) or len(code) != 4:
                raise RegistryBuildError(f"{ctx}: invalid AU manufacturer code {code!r}")
            if code in au_code_owner and au_code_owner[code] != vid:
                raise RegistryBuildError(
                    f"Ambiguous AU manufacturer code {code!r}: claimed by {au_code_owner[code]!r} and {vid!r}"
                )
            au_code_owner[code] = vid
    return vendor_ids, au_code_owner


def validate_vendor_aliases(aliases: Any) -> None:
    if not isinstance(aliases, dict):
        raise RegistryBuildError("vendor_aliases.json must be a JSON object")
    for k, vals in aliases.items():
        if not isinstance(k, str) or not k or not isinstance(vals, list) or not all(isinstance(x, str) and x for x in vals):
            raise RegistryBuildError(f"Invalid vendor_aliases entry for {k!r}")


def validate_taxonomy(taxonomy: Any) -> dict[str, set[str]]:
    if not isinstance(taxonomy, dict) or taxonomy.get("schemaVersion") != 1:
        raise RegistryBuildError("taxonomy.json must be an object with schemaVersion == 1")
    cats = taxonomy.get("categories")
    if not isinstance(cats, list):
        raise RegistryBuildError("taxonomy.json categories must be an array")
    cat_subs: dict[str, set[str]] = {}
    for c in cats:
        key = c.get("key")
        subs = c.get("subcategories")
        if not isinstance(key, str) or not key or not isinstance(subs, list):
            raise RegistryBuildError(f"Invalid taxonomy category: {c!r}")
        cat_subs[key] = set(subs)
    return cat_subs


def build_registry(
    data_dir: Path,
    out_dir: Path,
    catalog_version: str,
    generated_at: str | None = None,
    window: int = DEFAULT_RETENTION_WINDOW,
) -> dict[str, Any]:
    if not catalog_version or "/" in catalog_version or ".." in catalog_version:
        raise RegistryBuildError(f"Invalid catalogVersion: {catalog_version!r}")

    if generated_at is None:
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    validate_iso8601_utc(generated_at, "generatedAt", "manifest")

    vendors = json.loads((data_dir / "vendors.json").read_text(encoding="utf-8"))
    aliases = json.loads((data_dir / "vendor_aliases.json").read_text(encoding="utf-8"))
    taxonomy = json.loads((data_dir / "taxonomy.json").read_text(encoding="utf-8"))
    plugins = json.loads((data_dir / "plugins.json").read_text(encoding="utf-8"))

    vendor_ids, _ = validate_vendors(vendors)
    validate_vendor_aliases(aliases)
    cat_subs = validate_taxonomy(taxonomy)

    if not isinstance(plugins, list):
        raise RegistryBuildError("plugins.json must be a JSON array")

    au_shards: dict[str, dict[str, Any]] = {}
    bundle_shards: dict[str, dict[str, Any]] = {}
    seen_keys: set[str] = set()

    for idx, entry in enumerate(plugins):
        ctx = f"plugins[{idx}]"
        if not isinstance(entry, dict):
            raise RegistryBuildError(f"{ctx} must be an object")

        plugin_id = entry.get("pluginId")
        canonical_name = entry.get("canonicalName")
        vendor_id = entry.get("vendorId")
        if not isinstance(plugin_id, str) or not plugin_id:
            raise RegistryBuildError(f"{ctx}: missing pluginId")
        if not isinstance(canonical_name, str) or not canonical_name:
            raise RegistryBuildError(f"{ctx}: missing canonicalName")
        if not isinstance(vendor_id, str) or vendor_id not in vendor_ids:
            raise RegistryBuildError(f"{ctx}: unknown vendorId {vendor_id!r}")

        ptype = entry.get("pluginType")
        if ptype is not None and ptype not in ALLOWED_PLUGIN_TYPES:
            raise RegistryBuildError(f"{ctx}: invalid pluginType {ptype!r}")

        category = entry.get("category")
        subcategory = entry.get("subcategory")
        if category is not None:
            if category not in cat_subs:
                raise RegistryBuildError(f"{ctx}: unknown category {category!r}")
            if subcategory is not None and subcategory not in cat_subs[category]:
                raise RegistryBuildError(f"{ctx}: subcategory {subcategory!r} does not belong to {category!r}")
        elif subcategory is not None:
            raise RegistryBuildError(f"{ctx}: subcategory {subcategory!r} requires category")

        confidence = entry.get("confidence")
        if not isinstance(confidence, (int, float)) or not (0.0 <= float(confidence) <= 1.0):
            raise RegistryBuildError(f"{ctx}: confidence must be in [0.0, 1.0], got {confidence!r}")

        validate_https_url(entry.get("productURL"), "productURL", ctx)
        validate_https_url(entry.get("docsURL"), "docsURL", ctx)
        validate_iso8601_utc(entry.get("updatedAt"), "updatedAt", ctx)

        keys = entry.get("keys")
        if not isinstance(keys, list) or not keys:
            raise RegistryBuildError(f"{ctx}: keys must be a non-empty array")

        record = {
            "pluginId": plugin_id,
            "canonicalName": canonical_name,
            "vendorId": vendor_id,
            "pluginType": ptype,
            "category": category,
            "subcategory": subcategory,
            "hardwareModel": entry.get("hardwareModel"),
            "isARA": entry.get("isARA"),
            "productURL": entry.get("productURL"),
            "docsURL": entry.get("docsURL"),
            "confidence": float(confidence),
            "updatedAt": entry["updatedAt"],
        }

        for key in keys:
            kind = validate_key(key)
            if key in seen_keys:
                raise RegistryBuildError(f"Duplicate CatalogKey: {key!r}")
            seen_keys.add(key)
            prefix = shard_prefix_for_key(key)
            target = au_shards if kind == "au" else bundle_shards
            target.setdefault(prefix, {})[key] = record

    v1_dir = out_dir / "v1"
    release_rel = f"releases/{catalog_version}"
    release_dir = v1_dir / release_rel
    release_dir.mkdir(parents=True, exist_ok=True)

    def write_checked(rel_path: str, obj: Any, max_bytes: int) -> dict[str, Any]:
        full_path = v1_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        raw = canonical_json_bytes(obj)
        if len(raw) > max_bytes:
            raise RegistryBuildError(f"{rel_path} exceeds size limit ({len(raw)} > {max_bytes} bytes)")
        if full_path.exists():
            existing = full_path.read_bytes()
            if existing != raw:
                raise RegistryBuildError(
                    f"Immutable release conflict: {rel_path} already exists with different bytes"
                )
        else:
            full_path.write_bytes(raw)
        return {"path": rel_path, "sha256": sha256_hex(raw), "bytes": len(raw)}

    vendors_desc = write_checked(f"{release_rel}/vendors.json", vendors, MAX_REFERENCE_BYTES)
    aliases_desc = write_checked(f"{release_rel}/vendor_aliases.json", aliases, MAX_REFERENCE_BYTES)
    taxonomy_desc = write_checked(f"{release_rel}/taxonomy.json", taxonomy, MAX_REFERENCE_BYTES)

    au_descs: dict[str, Any] = {}
    for prefix in sorted(au_shards):
        au_descs[prefix] = write_checked(f"{release_rel}/shards/au/{prefix}.json", au_shards[prefix], MAX_SHARD_BYTES)

    bundle_descs: dict[str, Any] = {}
    for prefix in sorted(bundle_shards):
        bundle_descs[prefix] = write_checked(f"{release_rel}/shards/bundle/{prefix}.json", bundle_shards[prefix], MAX_SHARD_BYTES)

    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "mode": MODE,
        "catalogVersion": catalog_version,
        "generatedAt": generated_at,
        "vendors": vendors_desc,
        "vendorAliases": aliases_desc,
        "taxonomy": taxonomy_desc,
        "shards": {
            "au": au_descs,
            "bundle": bundle_descs,
        },
    }

    manifest_raw = canonical_json_bytes(manifest)
    if len(manifest_raw) > MAX_MANIFEST_BYTES:
        raise RegistryBuildError(f"manifest.json exceeds size limit ({len(manifest_raw)} > {MAX_MANIFEST_BYTES} bytes)")
    # Копия манифеста внутри выпуска нужна для сохранения и отката; её байты неизменяемы.
    write_checked(f"{release_rel}/manifest.json", manifest, MAX_MANIFEST_BYTES)
    (v1_dir / "manifest.json").write_bytes(manifest_raw)
    prune_and_index_releases(v1_dir, window, keep=catalog_version)
    return manifest


def _release_manifests(v1_dir: Path) -> list[tuple[str, str]]:
    """Возвращает [(generatedAt, version)] для выпусков с копией манифеста, новые первыми."""
    found: list[tuple[str, str]] = []
    releases = v1_dir / "releases"
    if not releases.is_dir():
        return found
    for entry in releases.iterdir():
        mf = entry / "manifest.json"
        if entry.is_dir() and mf.is_file():
            data = json.loads(mf.read_text(encoding="utf-8"))
            found.append((data.get("generatedAt", ""), entry.name))
    return sorted(found, reverse=True)


def prune_and_index_releases(v1_dir: Path, window: int, keep: str) -> list[str]:
    """Оставляет `window` новых выпусков (текущий выпуск не удаляется) и записывает индекс выпусков."""
    if window < 1:
        raise RegistryBuildError("retention window must be >= 1")
    ordered = [version for _, version in _release_manifests(v1_dir)]
    kept = ordered[:window]
    if keep not in kept:
        kept = kept[: window - 1] + [keep]
    for version in ordered:
        if version not in kept:
            shutil.rmtree(v1_dir / "releases" / version)
    index = {"versions": kept}
    (v1_dir / RELEASES_INDEX).write_bytes(canonical_json_bytes(index))
    return kept


def rollback_to(out_dir: Path, version: str) -> None:
    """Повторно публикует манифест сохранённого выпуска после проверки хешей всех его файлов."""
    v1_dir = out_dir / "v1"
    mf = v1_dir / "releases" / version / "manifest.json"
    if not mf.is_file():
        raise RegistryBuildError(f"release {version!r} is not retained")
    raw = mf.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    descriptors = [manifest["vendors"], manifest["vendorAliases"], manifest["taxonomy"]]
    for kind in ("au", "bundle"):
        descriptors.extend(manifest["shards"].get(kind, {}).values())
    for desc in descriptors:
        file = v1_dir / desc["path"]
        if not file.is_file() or sha256_hex(file.read_bytes()) != desc["sha256"]:
            raise RegistryBuildError(f"release {version!r}: file {desc['path']} is missing or corrupted")
    (v1_dir / "manifest.json").write_bytes(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build PlugKeeper Remote Catalog static registry.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--version")
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--window", type=int, default=DEFAULT_RETENTION_WINDOW)
    parser.add_argument("--rollback-to", default=None, help="повторно опубликовать сохранённый выпуск вместо сборки")
    args = parser.parse_args(argv)
    try:
        if args.rollback_to:
            rollback_to(args.out_dir, args.rollback_to)
        elif args.version:
            build_registry(args.data_dir, args.out_dir, args.version, args.generated_at, args.window)
        else:
            parser.error("--version или --rollback-to обязателен")
    except RegistryBuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
