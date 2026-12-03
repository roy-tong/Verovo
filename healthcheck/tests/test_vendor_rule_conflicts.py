from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "registry" / "vendor-rules.json"


class VendorRuleConflictTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(RULES.read_text(encoding="utf-8"))

    def test_aliases_do_not_point_at_two_canonical_columns(self):
        owners = {}
        conflicts = []
        for column, aliases in (self.doc.get("column_aliases") or {}).items():
            for alias in [column] + list(aliases or []):
                previous = owners.get(alias)
                if previous and previous != column:
                    conflicts.append((alias, previous, column))
                owners[alias] = column
        self.assertEqual([], conflicts)

    def test_required_columns_are_declared(self):
        declared = set(self.doc.get("canonical_columns") or []) | \
            set(self.doc.get("optional_columns") or [])
        missing = sorted(set(self.doc.get("required_columns") or []) - declared)
        self.assertEqual([], missing)

    def test_each_vendor_has_source_and_consistent_price(self):
        for name, vendor in (self.doc.get("vendors") or {}).items():
            with self.subTest(vendor=name):
                self.assertTrue(str(vendor.get("source") or "").strip())
                self.assertIn("billing_trigger", vendor)
                unit = vendor.get("unit_price")
                currency = vendor.get("currency")
                if unit is None:
                    self.assertIsNone(currency)
                else:
                    self.assertIsInstance(unit, (int, float))
                    self.assertRegex(str(currency or ""), r"^[A-Z]{3}$")
                self.assertIsInstance(vendor.get("closure_timers_hours"), dict)

    def test_vendor_names_are_unique_and_non_empty(self):
        names = [str(vendor.get("name") or "").strip()
                 for vendor in (self.doc.get("vendors") or {}).values()]
        self.assertTrue(all(names))
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
