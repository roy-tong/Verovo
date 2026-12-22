"""Structural architecture invariants for Verovo buyer-ledger.

Prevents regressions of silently swallowed allocation policy strategies,
split provider preset catalogs, and bare Banker's-rounding `.quantize()` calls.
"""
from __future__ import annotations

import ast
import copy
import unittest
from pathlib import Path

from buyer_ledger import allocation_policy, cycle_reuse, presets


def _approved_policy(**overrides):
    policy = {
        "schema": allocation_policy.SCHEMA,
        "policy_id": "pol-inv-001",
        "policy_version": "1",
        "scope": "invariant test",
        "window": {"from": "2026-12-01", "to": "2027-01-01"},
        "timezone": "UTC",
        "resolution": "cost_center_month",
        "driver_metric": "requests",
        "driver_source": "usage-replay:ur-1",
        "driver_unit": "request",
        "idle_handling": "hold_unallocated",
        "shared_cost_handling": "proportional",
        "overhead_handling": "exclude",
        "rounding": {"quantum": "0.01", "mode": "down"},
        "negative_amount_handling": "hold_unallocated",
        "exclusion_rule": {"categories": ["tax"]},
        "residual_rule": "rounding_to_unallocated",
        "source_hashes": ["sha256:" + "a" * 64],
        "rule_map_hash": "sha256:" + "b" * 64,
    }
    policy.update(overrides)
    return allocation_policy.approve_policy(
        policy,
        approved_by="finance-lead",
        approved_at="2026-12-01T00:00:00Z",
        approval_ref="APR-001",
    )


class BuyerLedgerArchitectureInvariantsTest(unittest.TestCase):
    def test_allocation_policy_idle_and_overhead_strategies_are_behaviorally_active(self):
        driver = {
            "metric_code": "requests",
            "unit": "request",
            "values": [
                {"cost_center": "eng", "value": "60"},
                {"cost_center": "ops", "value": "40"},
            ],
        }
        charges = {
            "currency": "USD",
            "charges": [
                {"charge_id": "c-use", "amount": "100.00", "category": "usage"},
                {"charge_id": "c-idle", "amount": "40.00", "category": "idle"},
                {"charge_id": "c-ovh", "amount": "60.00", "category": "overhead"},
            ],
        }

        res_hold_excl = allocation_policy.allocate(
            _approved_policy(idle_handling="hold_unallocated", overhead_handling="exclude"),
            charges=charges, driver=driver,
        )
        res_alloc_all = allocation_policy.allocate(
            _approved_policy(idle_handling="allocate", overhead_handling="allocate"),
            charges=charges, driver=driver,
        )

        # Conservation holds in both regimes.
        self.assertTrue(res_hold_excl["identity"]["holds"])
        self.assertTrue(res_alloc_all["identity"]["holds"])
        self.assertEqual("OK", res_hold_excl["status"])
        self.assertEqual("OK", res_alloc_all["status"])

        # Behavioral sensitivity: toggling idle_handling & overhead_handling MUST change results.
        self.assertEqual("100.0000", res_hold_excl["totals"]["allocated"])
        self.assertEqual("40.0000", res_hold_excl["totals"]["unallocated"])
        self.assertEqual("60.0000", res_hold_excl["totals"]["non_allocatable"])
        self.assertTrue(any(i["reason"] == "IDLE_HELD_UNALLOCATED" for i in res_hold_excl["unallocated_items"]))
        self.assertTrue(any(i["reason"] == "OVERHEAD_EXCLUDED" for i in res_hold_excl["non_allocatable_items"]))

        self.assertEqual("200.0000", res_alloc_all["totals"]["allocated"])
        self.assertEqual("0.0000", res_alloc_all["totals"]["unallocated"])
        self.assertEqual("0.0000", res_alloc_all["totals"]["non_allocatable"])

    def test_provider_presets_single_source_of_truth(self):
        self.assertEqual(set(presets.PRESETS), set(cycle_reuse.extended_presets()))
        self.assertTrue(
            {"openai/usage_csv", "anthropic/usage_csv", "openrouter/usage_csv",
             "vertex_gcp/billing_csv", "local_runtime/codex_claude"} <= set(presets.PRESETS)
        )

    def test_no_bare_quantize_without_explicit_rounding_in_buyer_ledger(self):
        root = Path(presets.__file__).resolve().parent
        violations = []
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "quantize"):
                    has_rounding = len(node.args) >= 2 or any(kw.arg == "rounding" for kw in node.keywords)
                    if not has_rounding:
                        violations.append(f"{path.name}:{node.lineno}")
        self.assertEqual([], violations, f"Bare .quantize() without explicit rounding: {violations}")


if __name__ == "__main__":
    unittest.main()
