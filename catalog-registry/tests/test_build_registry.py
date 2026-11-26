import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from build_registry import (  # noqa: E402
    MAX_SHARD_BYTES,
    RegistryBuildError,
    build_registry,
    shard_prefix_for_key,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "catalog-registry" / "data"
FIXTURES_DIR = REPO_ROOT / "catalog-registry" / "fixtures"


class TestBuildRegistry(unittest.TestCase):
    def test_key_vectors_match_contract(self) -> None:
        vectors = json.loads((FIXTURES_DIR / "key_vectors.json").read_text(encoding="utf-8"))["vectors"]
        for v in vectors:
            key = v["key"]
            self.assertEqual(key.encode("utf-8").hex(), v["utf8Hex"])
            self.assertEqual(hashlib.sha256(key.encode("utf-8")).hexdigest(), v["sha256"])
            self.assertEqual(shard_prefix_for_key(key), v["shardPrefix"])

    def test_deterministic_build_and_immutability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            out1 = Path(tmp1)
            out2 = Path(tmp2)
            build_registry(DATA_DIR, out1, "2026.11.26-1", "2026-11-26T12:00:00Z")
            build_registry(DATA_DIR, out2, "2026.11.26-1", "2026-11-26T12:00:00Z")

            files1 = sorted(p.relative_to(out1) for p in out1.rglob("*") if p.is_file())
            files2 = sorted(p.relative_to(out2) for p in out2.rglob("*") if p.is_file())
            self.assertEqual(files1, files2)
            for rel in files1:
                self.assertEqual((out1 / rel).read_bytes(), (out2 / rel).read_bytes(), f"Mismatch in {rel}")

            # Reusing same version with identical data succeeds
            build_registry(DATA_DIR, out1, "2026.11.26-1", "2026-11-26T12:00:00Z")

            # Reusing same version with different data fails
            with tempfile.TemporaryDirectory() as mod_data:
                shutil.copytree(DATA_DIR, Path(mod_data) / "data")
                plugins_path = Path(mod_data) / "data" / "plugins.json"
                plugins = json.loads(plugins_path.read_text(encoding="utf-8"))
                plugins[0]["canonicalName"] = "Changed Name"
                plugins_path.write_text(json.dumps(plugins), encoding="utf-8")
                with self.assertRaises(RegistryBuildError):
                    build_registry(Path(mod_data) / "data", out1, "2026.11.26-1", "2026-11-26T12:00:00Z")

    def _copy_data(self, tmp: Path) -> Path:
        dst = tmp / "data"
        shutil.copytree(DATA_DIR, dst)
        return dst

    def test_rejects_duplicate_keys_from_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = self._copy_data(Path(tmp))
            shutil.copy(FIXTURES_DIR / "conflict_keys" / "plugins.json", data / "plugins.json")
            with self.assertRaises(RegistryBuildError):
                build_registry(data, Path(tmp) / "out", "2026.11.26-1", "2026-11-26T12:00:00Z")

    def test_rejects_ambiguous_au_manufacturer_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = self._copy_data(Path(tmp))
            vendors = json.loads((data / "vendors.json").read_text(encoding="utf-8"))
            vendors[0]["auManufacturerCodes"] = ["Same"]
            vendors[1]["auManufacturerCodes"] = ["Same"]
            (data / "vendors.json").write_text(json.dumps(vendors), encoding="utf-8")
            with self.assertRaises(RegistryBuildError):
                build_registry(data, Path(tmp) / "out", "2026.11.26-1", "2026-11-26T12:00:00Z")

    def test_rejects_foreign_subcategory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = self._copy_data(Path(tmp))
            plugins = json.loads((data / "plugins.json").read_text(encoding="utf-8"))
            plugins[0]["category"] = "fx.eq"
            plugins[0]["subcategory"] = "fx.reverb.hall"
            (data / "plugins.json").write_text(json.dumps(plugins), encoding="utf-8")
            with self.assertRaises(RegistryBuildError):
                build_registry(data, Path(tmp) / "out", "2026.11.26-1", "2026-11-26T12:00:00Z")

    def test_rejects_non_https_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = self._copy_data(Path(tmp))
            plugins = json.loads((data / "plugins.json").read_text(encoding="utf-8"))
            plugins[0]["productURL"] = "http://example.com/plugin"
            (data / "plugins.json").write_text(json.dumps(plugins), encoding="utf-8")
            with self.assertRaises(RegistryBuildError):
                build_registry(data, Path(tmp) / "out", "2026.11.26-1", "2026-11-26T12:00:00Z")

    def test_rejects_oversized_shard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = self._copy_data(Path(tmp))
            plugins = json.loads((data / "plugins.json").read_text(encoding="utf-8"))
            plugins[0]["canonicalName"] = "X" * (MAX_SHARD_BYTES + 100)
            (data / "plugins.json").write_text(json.dumps(plugins), encoding="utf-8")
            with self.assertRaises(RegistryBuildError):
                build_registry(data, Path(tmp) / "out", "2026.11.26-1", "2026-11-26T12:00:00Z")


if __name__ == "__main__":
    unittest.main()


class TestRetentionAndRollback(unittest.TestCase):
    def _build(self, out: Path, version: str, generated_at: str, window: int = 5) -> None:
        build_registry(DATA_DIR, out, version, generated_at, window)

    def test_previous_releases_are_kept_with_same_bytes_and_pruned_by_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self._build(out, "r1", "2026-11-01T00:00:00Z", window=2)
            first_bytes = (out / "v1/releases/r1/vendors.json").read_bytes()
            self._build(out, "r2", "2026-11-02T00:00:00Z", window=2)
            self._build(out, "r3", "2026-11-03T00:00:00Z", window=2)
            index = json.loads((out / "v1/releases/index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["versions"], ["r3", "r2"])
            self.assertFalse((out / "v1/releases/r1").exists())
            self.assertTrue((out / "v1/releases/r2/manifest.json").exists())
            self.assertEqual(first_bytes, (out / "v1/releases/r3/vendors.json").read_bytes())

    def test_rollback_republishes_previous_manifest(self) -> None:
        from build_registry import rollback_to

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self._build(out, "r1", "2026-11-01T00:00:00Z")
            old_manifest = (out / "v1/manifest.json").read_bytes()
            self._build(out, "r2", "2026-11-02T00:00:00Z")
            self.assertNotEqual(old_manifest, (out / "v1/manifest.json").read_bytes())
            rollback_to(out, "r1")
            self.assertEqual(old_manifest, (out / "v1/manifest.json").read_bytes())
            with self.assertRaises(RegistryBuildError):
                rollback_to(out, "missing")

    def test_retain_downloads_verified_releases_and_detects_corruption(self) -> None:
        from retain_releases import RetainError, retain

        with tempfile.TemporaryDirectory() as live, tempfile.TemporaryDirectory() as dst, tempfile.TemporaryDirectory() as bad:
            self._build(Path(live), "r1", "2026-11-01T00:00:00Z")

            def fetcher(_base: str, rel: str):
                f = Path(live) / rel
                return f.read_bytes() if f.is_file() else None

            self.assertEqual(retain("https://x.example", Path(dst), fetcher), ["r1"])
            self.assertEqual(
                (Path(live) / "v1/releases/r1/vendors.json").read_bytes(),
                (Path(dst) / "v1/releases/r1/vendors.json").read_bytes(),
            )
            self.assertEqual(retain("https://x.example", Path(bad), lambda _b, _r: None), [])

            def corrupt(base: str, rel: str):
                body = fetcher(base, rel)
                return body + b" " if body is not None and rel.endswith("vendors.json") else body

            with self.assertRaises(RetainError):
                retain("https://x.example", Path(bad), corrupt)
