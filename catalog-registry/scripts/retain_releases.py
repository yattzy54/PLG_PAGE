#!/usr/bin/env python3
"""Скачивает сохраняемые выпуски с опубликованного сайта в out-dir/v1/releases перед сборкой нового выпуска.

Файлы проверяются по SHA-256 из манифеста выпуска. Отсутствие индекса (404) означает первый выпуск.
Любая другая ошибка останавливает публикацию, чтобы не потерять старые выпуски.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

INDEX_PATH = "v1/releases/index.json"


class RetainError(RuntimeError):
    pass


def fetch(base: str, rel: str) -> bytes | None:
    url = f"{base.rstrip('/')}/{rel}"
    if not url.lower().startswith("https://"):
        raise RetainError(f"only https is allowed: {url}")
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise RetainError(f"{url}: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RetainError(f"{url}: {exc.reason}") from exc


def retain(base: str, out_dir: Path, fetcher=fetch) -> list[str]:
    raw_index = fetcher(base, INDEX_PATH)
    if raw_index is None:
        return []
    versions = json.loads(raw_index.decode("utf-8"))["versions"]
    for version in versions:
        if not version or "/" in version or ".." in version:
            raise RetainError(f"invalid version in index: {version!r}")
        rel_manifest = f"v1/releases/{version}/manifest.json"
        raw = fetcher(base, rel_manifest)
        if raw is None:
            raise RetainError(f"{rel_manifest} listed in index but not found")
        manifest = json.loads(raw.decode("utf-8"))
        descs = [manifest["vendors"], manifest["vendorAliases"], manifest["taxonomy"]]
        for kind in ("au", "bundle"):
            descs.extend(manifest["shards"].get(kind, {}).values())
        files = {rel_manifest: raw}
        for desc in descs:
            path = desc["path"]
            if path.startswith("/") or ".." in path:
                raise RetainError(f"unsafe path in release {version}: {path!r}")
            rel = f"v1/{path}"
            body = fetcher(base, rel)
            if body is None or hashlib.sha256(body).hexdigest() != desc["sha256"]:
                raise RetainError(f"{rel}: missing or hash mismatch")
            files[rel] = body
        for rel, body in files.items():
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
    return versions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retain previously published catalog releases.")
    parser.add_argument("--site-url", required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        kept = retain(args.site_url, args.out_dir)
    except (RetainError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"retained releases: {kept}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
