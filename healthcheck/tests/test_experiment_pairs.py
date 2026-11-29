import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import experiment_pairs


def pair(index, control, treatment, *, quality=0.9, proxy="", experiment=""):
    return {
        "task_id": "t%03d" % index,
        "control_success": control,
        "treatment_success": treatment,
        "control_cost": "1.00",
        "treatment_cost": "1.20",
        "control_quality": quality,
        "treatment_quality": quality,
        "proxy_decision": proxy,
        "experiment_decision": experiment,
    }


def case(pairs, **extra):
    document = {
        "schema": "verovo.paired-experiment/1",
        "experiment_id": "E4",
        "preregistration_ref": "lock:E4",
        "allocation": "randomized",
        "currency": "USD",
        "quality_floor": "0.80",
        "pairs": pairs,
    }
    document.update(extra)
    return document


class PairedExperimentTests(unittest.TestCase):
    def test_control_better_with_exact_test(self):
        pairs = [pair(n, True, False) for n in range(40)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=500)
        self.assertEqual(payload["status"], "control_better")
        self.assertEqual(payload["success"]["discordant_control_only"], 40)
        self.assertEqual(payload["success"]["discordant_treatment_only"], 0)
        self.assertLess(payload["success"]["mcnemar_exact_two_sided_p"], 0.001)
        self.assertLess(payload["success"]["bootstrap_95"][1], 0)
        self.assertEqual(payload["causality"], "paired_randomized")

    def test_treatment_better(self):
        pairs = [pair(n, False, True) for n in range(40)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=500)
        self.assertEqual(payload["status"], "treatment_better")
        self.assertGreater(payload["success"]["bootstrap_95"][0], 0)

    def test_same_outcomes_are_inconclusive(self):
        pairs = [pair(n, True, True) for n in range(40)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=500)
        self.assertEqual(payload["status"], "inconclusive")
        self.assertEqual(payload["success"]["difference"], 0)

    def test_small_sample_is_insufficient(self):
        pairs = [pair(n, True, False) for n in range(10)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=200)
        self.assertEqual(payload["status"], "insufficient_evidence")

    def test_quality_breach(self):
        pairs = [pair(n, False, True, quality=0.5 if n % 2 else 0.9)
                 for n in range(40)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=200)
        self.assertTrue(payload["quality"]["breach"])
        self.assertEqual(payload["status"], "quality_breach")

    def test_proxy_disagreement_and_cannot_estimate(self):
        pairs = [pair(n, True, True, proxy="control", experiment="treatment")
                 for n in range(30)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=200)
        self.assertEqual(payload["proxy_comparison"]["decision_disagreement_rate"], 1.0)
        pairs = [pair(n, True, True) for n in range(30)]
        payload = experiment_pairs.evaluate(case(pairs), iterations=200)
        self.assertEqual(payload["proxy_comparison"]["status"], "cannot_estimate")
        self.assertIsNone(payload["proxy_comparison"]["decision_disagreement_rate"])

    def test_duplicate_and_invalid_input_rejected(self):
        with self.assertRaisesRegex(experiment_pairs.PairedExperimentError, "duplicate task_id"):
            experiment_pairs.evaluate(case([pair(1, True, False), pair(1, True, False)]))
        bad = pair(1, True, False)
        bad["control_success"] = "maybe"
        with self.assertRaises(experiment_pairs.PairedExperimentError):
            experiment_pairs.evaluate(case([bad]))

    def test_loader_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "experiment.json"
            path.write_text(json.dumps(case([pair(n, True, False) for n in range(30)])))
            payload = experiment_pairs.evaluate(experiment_pairs.load_case(path), iterations=200)
        self.assertIn("Paired tool experiment", experiment_pairs.render(payload))


if __name__ == "__main__":
    unittest.main()
