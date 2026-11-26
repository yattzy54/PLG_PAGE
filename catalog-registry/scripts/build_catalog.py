#!/usr/bin/env python3
"""Проверяет data/catalog.json и собирает публикуемый catalog.json (версия + плоский список записей)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

AU_KEY_RE = re.compile(r"^au:([^\r\n\0]{4})\.([^\r\n\0]{4})\.([^\r\n\0]{4})$")
BUNDLE_KEY_RE = re.compile(r"^bundle:([^\s\0]+)$")
HTTPS_RE = re.compile(r"^https://[^\s/$.?#].[^\s]*$", re.IGNORECASE)
PLUGIN_TYPES = {"effect", "instrument", "midi"}
FIELDS = {"keys", "name", "vendor", "pluginType", "category", "subcategory", "hardwareModel", "productURL", "docsURL"}
MAX_BYTES = 8 * 1024 * 1024  # совпадает с PlugKeeperConfig.RemoteCatalog.maxCatalogBytes


class CatalogError(ValueError):
    """Данные каталога не прошли проверку."""


def load_taxonomy(path: Path) -> dict[str, set[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {c["key"]: set(c["subcategories"]) for c in data["categories"]}


def validate(plugins: Any, taxonomy: dict[str, set[str]]) -> list[dict[str, Any]]:
    if not isinstance(plugins, list):
        raise CatalogError("plugins must be a list")
    seen: dict[str, str] = {}
    for i, rec in enumerate(plugins):
        ctx = f"plugins[{i}]"
        if not isinstance(rec, dict):
            raise CatalogError(f"{ctx}: record must be an object")
        extra = set(rec) - FIELDS
        if extra:
            raise CatalogError(f"{ctx}: unknown fields {sorted(extra)}")
        name = rec.get("name")
        if not isinstance(name, str) or not name.strip():
            raise CatalogError(f"{ctx}: name is required")
        keys = rec.get("keys")
        if not isinstance(keys, list) or not keys:
            raise CatalogError(f"{ctx} ({name}): keys must be a non-empty list")
        for key in keys:
            if not isinstance(key, str) or not (AU_KEY_RE.match(key) or BUNDLE_KEY_RE.match(key)):
                raise CatalogError(f"{ctx} ({name}): invalid key {key!r}")
            if key in seen:
                raise CatalogError(f"{ctx} ({name}): key {key!r} already used by {seen[key]!r}")
            seen[key] = name
        ptype = rec.get("pluginType")
        if ptype is not None and ptype not in PLUGIN_TYPES:
            raise CatalogError(f"{ctx} ({name}): invalid pluginType {ptype!r}")
        category, sub = rec.get("category"), rec.get("subcategory")
        if category is not None and category not in taxonomy:
            raise CatalogError(f"{ctx} ({name}): unknown category {category!r}")
        if sub is not None and (category is None or sub not in taxonomy[category]):
            raise CatalogError(f"{ctx} ({name}): subcategory {sub!r} does not belong to {category!r}")
        for field in ("productURL", "docsURL"):
            url = rec.get(field)
            if url is not None and not (isinstance(url, str) and HTTPS_RE.match(url)):
                raise CatalogError(f"{ctx} ({name}): {field} must be https")
    return plugins


def build(data_file: Path, taxonomy_file: Path, out_file: Path, version: str) -> None:
    plugins = validate(json.loads(data_file.read_text(encoding="utf-8")).get("plugins"), load_taxonomy(taxonomy_file))
    ordered = sorted(({**p, "keys": sorted(p["keys"])} for p in plugins), key=lambda p: p["keys"][0])
    text = json.dumps({"version": version, "plugins": ordered}, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise CatalogError("catalog.json exceeds the size limit the client accepts")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(text, encoding="utf-8")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=root / "data" / "catalog.json")
    ap.add_argument("--taxonomy", type=Path, default=root / "data" / "taxonomy.json")
    ap.add_argument("--out", type=Path, required=True, help="куда записать catalog.json")
    ap.add_argument("--version", required=True)
    args = ap.parse_args()
    try:
        build(args.data, args.taxonomy, args.out, args.version)
    except (CatalogError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
