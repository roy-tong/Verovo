"""The Buyer Ledger has one file owner across Verovo distributions."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DistributionOwnershipTest(unittest.TestCase):
    def test_compat_distribution_ships_no_buyer_ledger_files_or_scripts(self):
        text = (ROOT / "buyer-ledger" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("name = \"verovo-buyer-ledger\"", text)
        self.assertIn("packages = []", text)
        self.assertNotIn("packages = [\"buyer_ledger\"]", text)
        self.assertNotIn("buyer_ledger = \"buyer-ledger/buyer_ledger\"", text)
        self.assertNotIn("[project.scripts]", text)
        self.assertIn("verovo>=1.9.1", text)

    def test_unified_distribution_owns_the_module_and_entry_point(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("\"buyer_ledger\"", text)
        self.assertIn("buyer_ledger = \"buyer-ledger/buyer_ledger\"", text)
        self.assertIn("verovo-ledger = \"buyer_ledger.cli:main\"", text)


if __name__ == "__main__":
    unittest.main()
