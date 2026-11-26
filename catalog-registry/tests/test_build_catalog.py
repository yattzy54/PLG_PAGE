import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_catalog as bc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TAXONOMY = bc.load_taxonomy(ROOT / "data" / "taxonomy.json")
GOOD = {"keys": ["au:aufx.abcd.Vend"], "name": "X", "category": "fx.eq", "subcategory": "fx.eq.parametric",
        "productURL": "https://example.com/x"}


class TestBuildCatalog(unittest.TestCase):
    def check(self, **changes):
        rec = {**copy.deepcopy(GOOD), **changes}
        return bc.validate([rec], TAXONOMY)

    def test_committed_data_is_valid_and_build_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            bc.build(ROOT / "data" / "catalog.json", ROOT / "data" / "taxonomy.json", a, "t-1")
            bc.build(ROOT / "data" / "catalog.json", ROOT / "data" / "taxonomy.json", b, "t-1")
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertEqual(json.loads(a.read_text())["version"], "t-1")

    def test_accepts_good_record(self):
        self.assertEqual(len(self.check()), 1)

    def test_rejects_bad_keys(self):
        for key in ("au:aufx.abc.Vend", "bundle:has space", "plain"):
            with self.assertRaises(bc.CatalogError):
                self.check(keys=[key])

    def test_rejects_duplicate_key_across_records(self):
        with self.assertRaises(bc.CatalogError):
            bc.validate([GOOD, {**GOOD, "name": "Y"}], TAXONOMY)

    def test_rejects_foreign_subcategory_and_unknown_category(self):
        with self.assertRaises(bc.CatalogError):
            self.check(subcategory="fx.reverb.hall")
        with self.assertRaises(bc.CatalogError):
            self.check(category="nope", subcategory=None)

    def test_rejects_non_https_and_unknown_fields(self):
        with self.assertRaises(bc.CatalogError):
            self.check(productURL="http://example.com")
        with self.assertRaises(bc.CatalogError):
            self.check(pluginId="x")


if __name__ == "__main__":
    unittest.main()
