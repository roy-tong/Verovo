#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from verovo_healthcheck import labor_cost, task_economics
from test_task_economics import base_case


def card():
    return {
        "schema": "verovo.labor-rate-card/1", "currency": "USD",
        "effective_date": "2026-10-01",
        "roles": {
            "engineer": {
                "hourly_rate": "100", "overhead_rate": "0.2",
                "effective_date": "2026-10-01", "source": "finance:rate-card-v1",
                "allocation_rule": "direct",
            }
        },
    }


def effort(minutes=60):
    return {"supervision": 10, "confirmation": 10, "rework": 10,
            "acceptance": 30}


class LaborCostTest(unittest.TestCase):
    def test_prices_effort_with_overhead_and_fully_loaded_cost(self):
        priced = labor_cost.price_effort(effort(), "engineer", card(), "2026-10-15")
        self.assertEqual("PRICED", priced["status"])
        self.assertEqual("120.00", priced["labor_cost"])
        loaded = labor_cost.fully_loaded_cost("80", effort(), "engineer", card(), "2026-10-15")
        self.assertEqual("200.00", loaded["fully_loaded_cost"])

    def test_missing_role_or_early_rate_stays_unknown(self):
        missing = labor_cost.price_effort(effort(), "designer", card(), "2026-10-15")
        self.assertEqual("UNKNOWN", missing["status"])
        self.assertIsNone(missing["labor_cost"])
        early = labor_cost.price_effort(effort(), "engineer", card(), "2026-09-30")
        self.assertEqual("UNKNOWN", early["status"])
        self.assertIn("not effective", early["reason"])

    def test_task_economics_consumes_human_effort_when_a_rate_card_exists(self):
        case = base_case()
        case["tasks"][0]["human_effort_minutes"] = effort()
        case["tasks"][0]["labor_role"] = "engineer"
        case["tasks"][0]["observed_at"] = "2026-10-15"
        case["labor_rate_card"] = card()
        result = task_economics.evaluate(case)
        self.assertEqual("priced", result["labor"]["status"])
        self.assertEqual("120.00", result["totals"]["human_labor_cost"])
        self.assertEqual("120.00", result["labor"]["tasks"][0]["labor_cost"])

    def test_task_economics_keeps_labor_unknown_without_a_rate_card(self):
        case = base_case()
        case["tasks"][0]["human_effort_minutes"] = effort()
        case["tasks"][0]["labor_role"] = "engineer"
        result = task_economics.evaluate(case)
        self.assertEqual("unknown", result["labor"]["status"])
        self.assertIsNone(result["totals"]["human_labor_cost"])
        self.assertTrue(result["labor"]["unknown"])


if __name__ == "__main__":
    unittest.main()
