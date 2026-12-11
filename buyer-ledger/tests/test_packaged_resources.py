"""Verify buyer_ledger packaged data assets stay byte-identical to source copies."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

import buyer_ledger
from buyer_ledger import catalog, cli, resources

BUYER_LEDGER_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = BUYER_LEDGER_ROOT / "buyer_ledger" / "data"


class PackagedResourcesTests(unittest.TestCase):
    def test_bundled_data_matches_source_tree_byte_for_byte(self):
        expected = {
            "tools.json": BUYER_LEDGER_ROOT / "catalog" / "tools.json",
            "delivery-contract.json": BUYER_LEDGER_ROOT / "docs" / "delivery-contract.json",
            "ocr_image.swift": BUYER_LEDGER_ROOT / "scripts" / "ocr_image.swift",
        }
        self.assertEqual(set(expected.keys()), set(resources.BUNDLED_ASSETS.keys()))
        for filename, source_path in expected.items():
            bundled_path = DATA_DIR / filename
            self.assertTrue(bundled_path.is_file(), "missing bundled asset: %s" % bundled_path)
            self.assertTrue(source_path.is_file(), "missing source asset: %s" % source_path)
            self.assertEqual(
                source_path.read_bytes(),
                bundled_path.read_bytes(),
                "bundled asset drifted from source tree: %s" % filename,
            )

    def test_resource_path_prefers_packaged_data_and_falls_back(self):
        self.assertEqual(
            DATA_DIR / "tools.json",
            resources.resource_path("tools.json", "catalog/tools.json"),
        )
        self.assertEqual(str(DATA_DIR / "tools.json"), catalog.CATALOG_PATH)
        self.assertEqual(DATA_DIR / "ocr_image.swift", cli.DEFAULT_OCR_SCRIPT)
        with mock.patch.object(resources, "DATA_DIR", Path("/nonexistent/buyer_ledger_data")):
            resolved = resources.resource_path("tools.json", "catalog/tools.json")
            self.assertEqual(BUYER_LEDGER_ROOT / "catalog" / "tools.json", resolved)

    def test_version_and_contract_default_action(self):
        self.assertTrue(isinstance(buyer_ledger.__version__, str) and buyer_ledger.__version__)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["contract"])
        self.assertEqual(0, code)
        self.assertEqual(
            json.loads((DATA_DIR / "delivery-contract.json").read_text(encoding="utf-8")),
            json.loads(out.getvalue()),
        )


if __name__ == "__main__":
    unittest.main()
