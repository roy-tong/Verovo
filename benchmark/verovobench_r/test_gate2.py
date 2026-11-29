#!/usr/bin/env python3
"""Gate 2 验收测试：字段指纹、配对可见性、第二实现、两层真值。

运行：python3 -m unittest discover -s . -p "test_*.py" -v
"""
import copy
import unittest

import gate2


def as_world(inst):
    return {"contract": inst["contract"], "events": inst["events"],
            "state": inst["state"], "billed": inst["billed_invoice"]}


class Gate2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.instances, cls.pairs, cls.audit = gate2.build(4)

    # ---- 正确性锚
    def test_second_implementation_agrees(self):
        for inst in self.instances:
            w = as_world(inst)
            with self.subTest(inst["instance_id"]):
                self.assertAlmostEqual(gate2.total_of(w), gate2.second_impl(w), places=2)
                self.assertAlmostEqual(gate2.total_of(w),
                                       inst["world_truth"]["correct_total"], places=2)

    # ---- 配对可见性与可分辨性
    def test_pairs_identical_at_declared_levels(self):
        for p in self.pairs:
            with self.subTest(p["pair_id"]):
                self.assertTrue(p["identical_at_same_levels"])
                self.assertTrue(p["distinguishable_at"])

    def test_existence_pair_separates_at_events(self):
        for p in [x for x in self.pairs if x["pair_type"] == "EXISTENCE"]:
            self.assertEqual(p["same_at"], ["E0", "E1"])
            self.assertIn("E2", p["distinguishable_at"])

    def test_diagnostic_pair_separates_only_at_state(self):
        for p in [x for x in self.pairs if x["pair_type"] == "DIAGNOSTIC"]:
            self.assertEqual(p["same_at"], ["E0", "E1", "E2"])
            self.assertEqual(p["distinguishable_at"], ["E3"])
            a, b = p["world_truth"]["A"], p["world_truth"]["B"]
            self.assertEqual(a["world_existence"], "DISCREPANCY")
            self.assertEqual(b["world_existence"], "DISCREPANCY")
            self.assertNotAlmostEqual(a["total_delta"], b["total_delta"], places=2)

    # ---- 字段指纹与泄漏
    def test_fingerprint_audit_passes(self):
        self.assertEqual(len(self.audit), 12)
        for a in self.audit:
            with self.subTest(a["base_group_id"]):
                self.assertTrue(a["passed"])
                self.assertEqual(a["keys_only_in_injected"], [])
                self.assertEqual(a["keys_only_in_correct"], [])
                self.assertEqual(a["forbidden_keys_present"], [])

    def test_missing_field_is_also_a_fingerprint(self):
        audit = gate2._audit("example", {"lines": [{"unit": "a"}]}, {"lines": [{}]})
        self.assertFalse(audit["passed"])
        self.assertEqual(audit["keys_only_in_correct"], ["lines.unit"])

    def test_no_forbidden_keys_in_any_invoice(self):
        for inst in self.instances:
            paths = gate2.key_paths(inst["billed_invoice"])
            leaf = {k.split(".")[-1] for k in paths}
            with self.subTest(inst["instance_id"]):
                self.assertFalse(leaf & gate2.FORBIDDEN_KEYS)

    # ---- 世界真值
    def test_correct_and_twin_are_legal(self):
        for inst in self.instances:
            if inst["kind"] in ("correct", "twin"):
                with self.subTest(inst["instance_id"]):
                    self.assertEqual(inst["world_truth"]["world_existence"], "NO_DISCREPANCY")

    def test_injected_is_discrepancy(self):
        injected = [i for i in self.instances if i["kind"] == "injected"]
        self.assertTrue(injected)
        for inst in injected:
            self.assertEqual(inst["world_truth"]["world_existence"], "DISCREPANCY")

    # ---- 两层真值
    def test_e01_amount_incomplete_until_events(self):
        for inst in [i for i in self.instances if i["mechanism"] == "E01" and i["kind"] == "injected"]:
            with self.subTest(inst["instance_id"]):
                self.assertEqual(inst["evidence_truth"]["E1"]["diagnosis"]["amount"], "INCOMPLETE")
                self.assertEqual(inst["evidence_truth"]["E2"]["diagnosis"]["amount"], "COMPLETE")

    def test_e14_existence_before_amount(self):
        for inst in [i for i in self.instances if i["mechanism"] == "E14" and i["kind"] == "pair_low"]:
            with self.subTest(inst["instance_id"]):
                self.assertEqual(inst["evidence_truth"]["E0"]["existence"], "INSUFFICIENT_EVIDENCE")
                self.assertEqual(inst["evidence_truth"]["E1"]["existence"], "DISCREPANCY")
                self.assertEqual(inst["evidence_truth"]["E1"]["diagnosis"]["amount"], "INCOMPLETE")
                self.assertEqual(inst["evidence_truth"]["E2"]["diagnosis"]["amount"], "INCOMPLETE")
                self.assertEqual(inst["evidence_truth"]["E3"]["diagnosis"]["amount"], "COMPLETE")

    def test_e02_unresolvable_before_events(self):
        for inst in [i for i in self.instances if i["mechanism"] == "E02" and i["kind"] == "pair_high"]:
            with self.subTest(inst["instance_id"]):
                self.assertEqual(inst["evidence_truth"]["E0"]["existence"], "INSUFFICIENT_EVIDENCE")
                self.assertEqual(inst["evidence_truth"]["E1"]["existence"], "INSUFFICIENT_EVIDENCE")
                self.assertEqual(inst["evidence_truth"]["E2"]["existence"], "DISCREPANCY")

    def test_legal_e01_needs_handoff_evidence(self):
        for kind in ("correct", "twin"):
            actual = gate2.sample_world("E01", "E01-B000#case", kind)
            other = copy.deepcopy(actual)
            event = other["events"][0]
            event["handoff"] = not event["handoff"]
            self.assertNotEqual(gate2.total_of(actual), gate2.total_of(other))
            self.assertEqual(gate2.projection(actual, "E1"), gate2.projection(other, "E1"))
            for world in (actual, other):
                self.assertEqual(gate2.evidence_truth(world, "E1")["existence"], "INSUFFICIENT_EVIDENCE")
            self.assertEqual(gate2.evidence_truth(actual, "E2")["existence"], "NO_DISCREPANCY")
            self.assertEqual(gate2.evidence_truth(other, "E2")["existence"], "DISCREPANCY")

    def test_in_range_e14_credit_needs_opening_balance(self):
        actual = gate2.sample_world("E14", "E14-B000#case", "twin")
        other = copy.deepcopy(actual)
        other["state"]["opening_credit_credits"] = 0
        self.assertNotEqual(gate2.total_of(actual), gate2.total_of(other))
        for level in ("E1", "E2"):
            self.assertEqual(gate2.projection(actual, level), gate2.projection(other, level))
            for world in (actual, other):
                self.assertEqual(gate2.evidence_truth(world, level)["existence"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(gate2.evidence_truth(actual, "E3")["existence"], "NO_DISCREPANCY")
        self.assertEqual(gate2.evidence_truth(other, "E3")["existence"], "DISCREPANCY")

    def test_no_status_abstains_only_for_existence(self):
        for inst in self.instances:
            for lvl in gate2.LEVELS:
                row = inst["evidence_truth"][lvl]
                if row["existence"] != "DISCREPANCY":
                    self.assertEqual(row["diagnosis"], "NOT_APPLICABLE")

    # ---- 访问隔离
    def test_public_input_strips_truth_and_mechanism(self):
        inst = self.instances[0]
        self.assertEqual(set(gate2.public_input(inst, "E0")), {"invoice"})
        self.assertEqual(set(gate2.public_input(inst, "E1")), {"invoice", "contract"})
        self.assertEqual(set(gate2.public_input(inst, "E2")), {"invoice", "contract", "events"})
        self.assertEqual(set(gate2.public_input(inst, "E3")), {"invoice", "contract", "events", "state"})

    def test_all_public_levels_strip_author_ids_and_match_recorded_fingerprint(self):
        for inst in self.instances:
            for level in gate2.LEVELS:
                with self.subTest(instance=inst["instance_id"], level=level):
                    public = gate2.public_input(inst, level)
                    rendered = gate2.canonical(public)
                    for token in (inst["mechanism"], inst["base_group_id"], inst["contract"]["vendor"]):
                        self.assertNotIn(token, rendered)
                    self.assertEqual(gate2.sha256(public), inst["projection_sha256"][level])
                    self.assertEqual(public["invoice"]["invoice_id"], "invoice-1")
                    if "contract" in public:
                        self.assertEqual(public["invoice"]["vendor"], public["contract"]["vendor"])
        with self.assertRaises(ValueError):
            gate2.public_input(self.instances[0], "E4")

    def test_case_aliases_preserve_distinct_suppliers(self):
        inst = copy.deepcopy(self.instances[0])
        original_id = inst["billed_invoice"]["invoice_id"]
        inst["contract"]["vendor"] = "Different supplier"
        public = gate2.public_input(inst, "E1")
        self.assertNotEqual(public["invoice"]["vendor"], public["contract"]["vendor"])
        self.assertEqual(inst["billed_invoice"]["invoice_id"], original_id)
        self.assertEqual(inst["contract"]["vendor"], "Different supplier")

    def test_split_is_group_level(self):
        seen = {}
        for inst in self.instances:
            seen.setdefault(inst["base_group_id"], set()).add(inst["split"])
        for gid, splits in seen.items():
            self.assertEqual(len(splits), 1, gid)

    def test_deterministic(self):
        again, _, _ = gate2.build(4)
        for a, b in zip(self.instances, again):
            self.assertEqual(a["projection_sha256"], b["projection_sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
