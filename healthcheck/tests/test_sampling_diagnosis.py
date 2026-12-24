import unittest

import _support

from verovo_healthcheck import decision_utility, experiment_runner, report_html, tool_value
from test_route_bench import route_case


def decisions():
    rows = []
    for index in range(20):
        rows.append({
            "task_id": "task-%02d" % index,
            "decision_id": "decision-%02d" % index,
            "presented_candidate_ids": ["a", "b"],
            "retrieved_candidate_ids": ["a", "b"],
            "presentation_order": {"a": 1, "b": 2},
            "option_identifiers": {"a": "option_1", "b": "option_2"},
            "selected_candidate_id": "a",
            "selection_source": "agent",
            "hit_candidate_ids": ["a"],
            "permutation_observation": {
                "selected_candidate_id": "a",
                "presentation_order": {"a": 2, "b": 1},
            },
        })
    return rows


class SlotPermutationTest(unittest.TestCase):
    def test_fifteen_percent_rotation_and_position_bias(self):
        plan = experiment_runner.plan_slot_permutations(decisions(), sample_rate=0.15, seed=7)
        self.assertEqual(plan["sample_count"], 3)
        for row in plan["interventions"]:
            self.assertEqual(row["presented_candidate_ids"], ["b", "a"])
            self.assertEqual(row["presentation_order"], {"a": 2, "b": 1})
            self.assertEqual(row["option_identifiers"], {"a": "option_2", "b": "option_1"})
        result = decision_utility.sampling_diagnosis(decisions(), slot_sample_rate=0.15, seed=7)
        protocol = result["protocol_observation"]
        self.assertEqual(protocol["status"], "OBSERVED")
        self.assertEqual(protocol["baseline_slot_1_selection_rate"], 1.0)
        self.assertEqual(protocol["permuted_slot_1_selection_rate"], 0.0)
        self.assertEqual(protocol["position_bias_coefficient"], 1.0)
        self.assertEqual(protocol["same_candidate_retention_rate"], 1.0)
        self.assertEqual(result["post_hoc_exploration"]["additional_api_cost"], 0)
        self.assertTrue(result["exploratory_holdout_required"])

    def test_sample_rate_is_bounded(self):
        with self.assertRaisesRegex(ValueError, "between 0.15 and 0.20"):
            experiment_runner.plan_slot_permutations(decisions(), sample_rate=0.5)


class MergeQuotaAblationTest(unittest.TestCase):
    def test_fixed_return_replay_separates_quality_and_merge_loss(self):
        rows = [
            {
                "task_id": "merge-loss",
                "returned_candidates": [{"candidate_id": "noise"}, {"candidate_id": "gold"}],
                "hit_candidate_ids": ["gold"],
            },
            {
                "task_id": "quality-loss",
                "returned_candidates": [{"candidate_id": "noise"}],
                "hit_candidate_ids": ["gold"],
            },
            {
                "task_id": "dedup-loss",
                "returned_candidates": [
                    {"candidate_id": "first", "content_fingerprint": "same"},
                    {"candidate_id": "gold", "content_fingerprint": "same"},
                ],
                "hit_candidate_ids": ["gold"],
            },
            {
                "task_id": "unlabelled",
                "returned_candidates": [{"candidate_id": "noise"}],
            },
        ]
        result = decision_utility.sampling_diagnosis(
            decisions() + rows, merge_quotas=(1, 2), dedup_strategies=("candidate_id", "content_fingerprint"))
        self.assertEqual(result["post_hoc_exploration"]["external_api_calls"], 0)
        scenarios = result["post_hoc_exploration"]["scenarios"]
        candidate_one = next(row for row in scenarios if row["dedup_strategy"] == "candidate_id" and row["quota"] == 1)
        self.assertEqual(candidate_one["quality_or_retrieval_failure_tasks"], 1)
        self.assertEqual(candidate_one["unlabelled_tasks"], 1)
        self.assertGreaterEqual(candidate_one["merge_truncation_tasks"], 2)
        candidate_two = next(row for row in scenarios if row["dedup_strategy"] == "candidate_id" and row["quota"] == 2)
        content_two = next(row for row in scenarios if row["dedup_strategy"] == "content_fingerprint" and row["quota"] == 2)
        self.assertGreater(candidate_two["retained_hit_tasks"], content_two["retained_hit_tasks"])

    def test_route_bench_marks_post_hoc_html(self):
        case = route_case()
        case["sampling"] = {"slot_sample_rate": 0.15, "merge_quotas": [1], "seed": 7}
        result = tool_value.route_bench(case, iterations=100)
        diagnosis = result["sampling_diagnosis"]
        self.assertEqual(diagnosis["protocol_observation"]["status"], "UNOBSERVABLE")
        self.assertTrue(diagnosis["post_hoc_exploration"]["exploratory_holdout_required"])
        html = report_html.route_bench_html(result)
        self.assertIn("exploratory_holdout_required=true", html)
        self.assertIn("additional API cost=0", html)


if __name__ == "__main__":
    unittest.main()
