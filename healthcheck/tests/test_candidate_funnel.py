import csv
import hashlib
import json
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import task_economics, telemetry_adapter, tool_metrics

FIXTURE_DIR = Path(_support.PKG_DIR) / "fixtures" / "fiqa-frozen-144"


def load_real_fiqa():
    records = [json.loads(line) for line in (FIXTURE_DIR / "fiqa-all-decisions.jsonl").read_text(encoding="utf-8").splitlines()]
    relevant = {}
    with (FIXTURE_DIR / "fiqa-qrels-all.tsv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            relevant.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    manifest = json.loads((FIXTURE_DIR / "fiqa-source-manifest.json").read_text(encoding="utf-8"))
    return records, relevant, manifest


class CandidateFunnelTest(unittest.TestCase):
    def test_real_fiqa_source_hashes_and_manifest(self):
        records, _relevant, manifest = load_real_fiqa()
        self.assertEqual(len(records), 144)
        self.assertEqual(manifest["source_files"]["replication_sha256"],
                         "383f8574b2c7ee361cfcf641ffb3136ba13d3d36330216b996da3eb60165516f")
        self.assertEqual(manifest["source_files"]["qrels_sha256"],
                         "32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02")
        for filename, expected in manifest["fixture_sha256"].items():
            actual = hashlib.sha256((FIXTURE_DIR / filename).read_bytes()).hexdigest()
            self.assertEqual(actual, expected)

    def test_real_fiqa_144_task_projection_through_economics(self):
        records, relevant, manifest = load_real_fiqa()
        converted = tool_metrics.convert_fiqa_records(records, relevant, arm="ALL")
        result = task_economics.evaluate({
            "schema_version": "1.0",
            "case_id": "fiqa-replication-all-arm-144",
            "currency": "USD",
            "period": {"start": "2026-12-01", "end": "2026-12-31"},
            "tasks": [{"task_id": row["task_id"], "type": "fiqa_retrieval"} for row in converted["decisions"]],
            "decision_opportunities": converted["decisions"],
            "slot_decision_opportunities": converted["slot_decisions"],
        })
        funnel = result["candidate_funnel"]
        self.assertEqual(funnel["task_count"], 144)
        self.assertEqual(funnel["first_page_hits"], 42)
        self.assertEqual(funnel["all_candidates_hits"], 49)
        self.assertEqual(funnel["retained_top5_hits"], 41)
        self.assertEqual(funnel["added_hits"], 4)
        self.assertEqual(funnel["merge_displaced_hits"], 5)
        self.assertEqual(funnel["slot_1_selection_rate"]["display"], "141/144")
        self.assertEqual(funnel["metric_status"]["slot_1_selection_rate"], "OBSERVED")
        self.assertEqual(result["coverage"]["slot_decision_opportunities"], 144)
        direct = tool_metrics.fiqa_funnel(records, relevant, provenance=manifest["source_files"])
        self.assertEqual(direct["first_page_hits"], manifest["expected"]["first_page_hits"])
        self.assertEqual(direct["all_candidates_hits"], manifest["expected"]["all_candidates_hits"])
        self.assertEqual(direct["retained_top5_hits"], manifest["expected"]["retained_top5_hits"])

    def test_explicit_false_is_not_unobservable(self):
        funnel = tool_metrics.candidate_funnel([{
            "task_id": "t1",
            "retrieved_candidate_ids": ["a"],
            "presented_candidate_ids": ["a"],
            "presentation_order": {"a": 1},
            "hit_candidate_ids": ["a"],
            "merged_context_retained": {"a": False},
        }])
        self.assertEqual(funnel["first_page_hits"], 1)
        self.assertEqual(funnel["retained_top5_hits"], 0)
        self.assertEqual(funnel["merge_displaced_hits"], 1)
        self.assertEqual(funnel["metric_status"]["retained_top5_hits"], "OBSERVED")

    def test_missing_candidate_surface_is_unobservable(self):
        case = {
            "case_id": "ordinary-claude-log",
            "currency": "USD",
            "period": {"start": "2026-12-01", "end": "2026-12-31"},
            "tasks": [{"task_id": "t1"}],
        }
        funnel = task_economics.evaluate(case)["candidate_funnel"]
        self.assertIsNone(funnel["first_page_hits"])
        self.assertEqual(funnel["metric_status"]["first_page_hits"], "UNOBSERVABLE")
        self.assertEqual(funnel["slot_1_selection_rate"]["status"], "UNOBSERVABLE")

    def test_order_is_not_inferred_from_candidate_array_position(self):
        funnel = tool_metrics.candidate_funnel([{
            "task_id": "t1",
            "retrieved_candidate_ids": ["a"],
            "presented_candidate_ids": ["a"],
            "hit_candidate_ids": ["a"],
        }])
        self.assertIsNone(funnel["first_page_hits"])
        self.assertEqual(funnel["metric_status"]["first_page_hits"], "UNOBSERVABLE")

    def test_telemetry_preserves_candidate_observations(self):
        row = telemetry_adapter.from_litellm({
            "request_id": "r1",
            "task_id": "t1",
            "retrieved_candidate_ids": ["a", "b"],
            "presented_candidate_ids": '["a", "b"]',
            "presentation_order": '{"a": 2, "b": 1}',
            "selection_source": "router",
            "selected_candidate_id": "a",
            "merged_context_retained": {"a": 0.5, "b": False},
            "cited_in_output": {"a": True},
        })
        self.assertEqual(row["presentation_order"], {"a": 2, "b": 1})
        self.assertEqual(row["merged_context_retained"], {"a": 0.5, "b": False})
        ordinary = telemetry_adapter.from_ccusage({"session": "s1"})
        self.assertIsNone(ordinary["retrieved_candidate_ids"])
        self.assertIsNone(ordinary["merged_context_retained"])

    def test_otel_uses_verovo_candidate_attributes(self):
        row = telemetry_adapter.from_otel_span({
            "span_id": "s1",
            "attributes": {
                "verovo.retrieved_candidate_ids": '["a"]',
                "verovo.presentation_order": 1,
                "verovo.selected_candidate_id": "a",
                "verovo.selection_source": "agent",
                "verovo.merged_context_retained": True,
            },
        })
        self.assertEqual(row["presentation_order"], 1)
        self.assertIs(row["merged_context_retained"], True)


if __name__ == "__main__":
    unittest.main()
