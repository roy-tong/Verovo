import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import decision_utility


def row(task, success, cost, rework="0", latency="1", overrun="0"):
    return {
        "task_id": task,
        "success": success,
        "cost": cost,
        "rework_minutes": rework,
        "latency_seconds": latency,
        "budget_overrun": overrun,
    }


def case():
    return {
        "schema": "verovo.decision-utility/1",
        "currency": "USD",
        "baseline_strategy": "S1",
        "prior_choice": "S1",
        "actual_choice": "S2",
        "strategies": {
            "S1": [row("t1", True, "1.00"), row("t2", False, "1.00")],
            "S2": [row("t1", True, "1.00"), row("t2", True, "1.00")],
            "S3": [row("t1", True, "3.00"), row("t2", True, "3.00")],
        },
    }


class DecisionUtilityTests(unittest.TestCase):
    def test_dominant_strategy_is_recommended(self):
        payload = decision_utility.evaluate(case())
        self.assertEqual(payload["status"], "determined")
        self.assertEqual(payload["recommended"], "S2")
        self.assertEqual(payload["strategies"]["S2"]["cost_per_verified_success"], "1.00")
        self.assertTrue(payload["decision"]["decision_changed"])

    def test_tradeoff_has_no_single_winner(self):
        document = case()
        document["strategies"] = {
            "S1": [row("t1", True, "1.00"), row("t2", True, "1.00")],
            "S2": [row("t1", True, "2.00"), row("t2", True, "2.00")],
        }
        payload = decision_utility.evaluate(document)
        self.assertEqual(payload["recommended"], "S1")

    def test_no_accepted_task_keeps_cost_per_success_unknown(self):
        document = case()
        document["strategies"] = {
            "S1": [row("t1", False, "1.00")],
            "S2": [row("t1", False, "0.50")],
        }
        payload = decision_utility.evaluate(document)
        self.assertIsNone(payload["strategies"]["S1"]["cost_per_verified_success"])

    def test_task_sets_must_match(self):
        document = case()
        document["strategies"]["S2"] = [row("other", True, "1.00")]
        with self.assertRaisesRegex(decision_utility.DecisionUtilityError, "same task_ids"):
            decision_utility.evaluate(document)

    def test_duplicate_task_rejected(self):
        document = case()
        document["strategies"]["S1"] = [row("t1", True, "1.00"), row("t1", True, "1.00")]
        with self.assertRaisesRegex(decision_utility.DecisionUtilityError, "duplicate task_id"):
            decision_utility.evaluate(document)

    def test_missing_actual_choice_keeps_decision_unknown(self):
        document = case()
        document.pop("actual_choice")
        payload = decision_utility.evaluate(document)
        self.assertIsNone(payload["decision"]["decision_changed"])

    def test_loader_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decision.json"
            path.write_text(json.dumps(case()))
            payload = decision_utility.evaluate(decision_utility.load_case(path))
        text = decision_utility.render(payload)
        self.assertIn("Decision utility", text)
        self.assertIn("Pareto frontier", text)


if __name__ == "__main__":
    unittest.main()
