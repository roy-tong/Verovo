import contextlib
import io
import json
import tempfile
import sys
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import cli, incrementality


def content_case():
    return {
        "schema": "verovo.content-audit-input/1",
        "audit_id": "synthetic-content-census",
        "documents": [
            {"document_id": "a1", "content_fingerprint": "fp-a1", "same_origin_cluster": "cluster-a", "originality": "original", "in_window": True, "inclusion_weight": 0.9},
            {"document_id": "a2", "content_fingerprint": "fp-a2", "same_origin_cluster": "cluster-a", "originality": "licensed", "in_window": True, "inclusion_weight": 0.8},
            {"document_id": "b1", "content_fingerprint": "fp-b1", "same_origin_cluster": "cluster-b", "originality": "suspected_geo", "in_window": True, "inclusion_weight": 0.9},
            {"document_id": "c1", "content_fingerprint": "fp-c1", "same_origin_cluster": "cluster-c", "originality": "suspected_geo", "in_window": True, "inclusion_weight": 0.7},
        ],
        "sampling": {
            "seed": 1,
            "default_probability": 1.0,
            "stratum_probabilities": {"high_weight": 0.5, "suspected_geo": 1.0},
        },
        "tasks": [
            {
                "task_id": "t1", "document_ids": ["a1", "b1"],
                "baseline": {"quality_score": 0.8, "verified_success": True},
                "removal_results": {
                    "cluster-a": {"quality_score": 0.6, "verified_success": False},
                    "cluster-b": {"quality_score": 0.8, "verified_success": True},
                },
            },
            {
                "task_id": "t2", "document_ids": ["a2", "c1"],
                "baseline": {"quality_score": 0.7, "verified_success": True},
                "removal_results": {
                    "cluster-a": {"quality_score": 0.5, "verified_success": True},
                    "cluster-c": {"quality_score": 0.9, "verified_success": False},
                },
            },
        ],
    }


class ContentAuditTest(unittest.TestCase):
    def test_full_census_stratified_inverse_probability_and_fraud_review(self):
        result = incrementality.content_audit(content_case())
        self.assertEqual(len(result["census"]), 4)
        self.assertEqual(len(result["clusters"]), 3)
        self.assertTrue(all(row["selected"] for row in result["clusters"]))
        high = next(row for row in result["value_audit"]["by_stratum"] if row["stratum"] == "high_weight")
        self.assertAlmostEqual(high["estimated_total_decision_quality_gain"], 0.4)
        self.assertEqual(high["estimator"], "horvitz_thompson_inverse_probability")
        geo = next(row for row in result["value_audit"]["by_stratum"] if row["stratum"] == "suspected_geo")
        self.assertAlmostEqual(geo["estimated_total_decision_quality_gain"], -0.2)
        self.assertEqual(len(result["fraud_geo_audit"]), 2)
        classifications = {row["classification"] for row in result["fraud_geo_audit"]}
        self.assertEqual(classifications, {"high_window_zero_gain", "negative_misleading"})
        self.assertTrue(result["exploratory_holdout_required"])
        self.assertNotIn("raw_text", json.dumps(result))

    def test_missing_rerun_is_unchecked_not_zero_gain(self):
        case = content_case()
        del case["tasks"][0]["removal_results"]["cluster-b"]
        result = incrementality.content_audit(case)
        cluster_b = next(row for row in result["clusters"] if row["cluster_id"] == "cluster-b")
        self.assertEqual(cluster_b["status"], "UNCHECKED")
        self.assertEqual(result["value_audit"]["status"], "partial")
        self.assertNotIn("cluster-b", {row["cluster_id"] for row in result["fraud_geo_audit"]})

    def test_cli_emits_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            markdown_path = root / "audit.md"
            case_path.write_text(json.dumps(content_case()), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main(["content-audit", "--case", str(case_path), "--json", "--markdown", str(markdown_path)])
            self.assertEqual(rc, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["schema"], "verovo.content-audit/1")
            self.assertIn("Content source audit", markdown_path.read_text(encoding="utf-8"))

    def test_local_removal_jobs_execute_only_sampled_clusters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_script = root / "remove.py"
            good_script.write_text(
                "import json, os\nprint(json.dumps({'quality_score': 0.6, 'verified_success': False, 'removed': os.environ['VEROVO_REMOVED_DOCUMENT_IDS']}))\n",
                encoding="utf-8")
            fail_script = root / "fail.py"
            fail_script.write_text("import sys\nsys.exit(9)\n", encoding="utf-8")
            case = content_case()
            case["authorization"] = {"local_only": True, "authorized_by": "local-test"}
            case["documents"][2]["originality"] = "original"
            case["documents"][2]["inclusion_weight"] = 0.4
            case["sampling"]["stratum_probabilities"] = {
                "high_weight": 1.0, "suspected_geo": 1.0, "standard": 0.0,
            }
            case["tasks"][0]["removal_jobs"] = {
                "cluster-a": [sys.executable, str(good_script)],
                "cluster-b": [sys.executable, str(fail_script)],
            }
            case["tasks"][1]["removal_jobs"] = {
                "cluster-a": [sys.executable, str(good_script)],
                "cluster-c": [sys.executable, str(fail_script)],
            }
            case_path = root / "case.json"
            case_path.write_text(json.dumps(case), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main(["content-audit", "--case", str(case_path), "--run-removals", "--json"])
            self.assertEqual(rc, 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["executed_removal_jobs"], 3)
            self.assertIn("executed_local_removal_jobs", result["counterfactual_source"])
            by_id = {row["cluster_id"]: row for row in result["clusters"]}
            self.assertEqual(by_id["cluster-a"]["status"], "measured")
            self.assertEqual(len(by_id["cluster-a"]["execution_receipts"]), 2)
            self.assertTrue(all(row["status"] == "completed" for row in by_id["cluster-a"]["execution_receipts"]))
            self.assertEqual(by_id["cluster-b"]["status"], "not_sampled")
            self.assertEqual(by_id["cluster-c"]["status"], "UNCHECKED")
            failed_receipt = by_id["cluster-c"]["execution_receipts"][0]
            self.assertEqual(failed_receipt["exit_code"], 9)

    def test_removal_jobs_require_authorization_and_runner(self):
        case = content_case()
        case["tasks"][0]["removal_jobs"] = {"cluster-a": [sys.executable, "-c", "print('{}')"]}
        with self.assertRaisesRegex(incrementality.IncrementalityError, "authorization"):
            incrementality.content_audit(case, process_runner=lambda **_kwargs: {})
        case["authorization"] = {"local_only": True, "authorized_by": "test"}
        with self.assertRaisesRegex(incrementality.IncrementalityError, "process_runner"):
            incrementality.content_audit(case)


if __name__ == "__main__":
    unittest.main()
