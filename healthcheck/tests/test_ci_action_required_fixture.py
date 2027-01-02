"""Tests for external CI false-pass fixture rksharma-ci-action-required-001."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

from _support import REPO_ROOT

FIXTURE_DIR = (Path(REPO_ROOT) / "conformance" / "external"
               / "rksharma-ci-action-required-001")


def _load_verifier():
    spec = importlib.util.spec_from_file_location(
        "ci_fixture_verify", FIXTURE_DIR / "verify_ci.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCIActionRequiredFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = _load_verifier()

    def test_cli_verifier_matches_expected(self):
        proc = subprocess.run(
            [sys.executable, str(FIXTURE_DIR / "verify_ci.py"), "--check"],
            capture_output=True, text=True, cwd="/")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        doc = json.loads(proc.stdout)
        self.assertTrue(doc["all_match_expected"])
        by_id = {r["record_id"]: r for r in doc["results"]}
        self.assertEqual(by_id["action_required_empty_jobs"]["verdict"], "UNPROVABLE")
        self.assertEqual(by_id["action_required_empty_jobs"]["test_execution"], "unverified")
        self.assertIn("no_test_jobs_executed", by_id["action_required_empty_jobs"]["reasons"])
        self.assertIn("conclusion_action_required", by_id["action_required_empty_jobs"]["reasons"])
        control = by_id["control_completed_success_one_passing_test_job"]
        self.assertEqual((control["verdict"], control["test_execution"]), ("PASS", "verified"))

    def test_two_record_core_and_naive_completed_guard(self):
        doc = json.loads((FIXTURE_DIR / "records.json").read_text(encoding="utf-8"))
        core = {r["id"]: r for r in doc["records"]}
        bad = core["action_required_empty_jobs"]
        good = core["control_completed_success_one_passing_test_job"]
        # Naive agent check reading only top-level status reports both as done.
        self.assertEqual(bad["status"], good["status"])
        self.assertNotEqual(self.verifier.verify_record(bad)["verdict"], "PASS")
        self.assertEqual(self.verifier.verify_record(good)["verdict"], "PASS")

    def test_zero_completed_test_jobs_never_pass(self):
        base = {"id": "edge", "status_lookup": "ok", "status": "completed",
                "conclusion": "success", "jobs": []}
        for conclusion in ("success", "action_required", "neutral", "skipped",
                           "failure", None):
            for jobs in ([], [{"id": 1, "status": "queued", "conclusion": None,
                               "is_test_job": True}],
                         [{"id": 2, "status": "completed", "conclusion": "success",
                           "is_test_job": False}]):
                rec = dict(base, conclusion=conclusion, jobs=jobs)
                out = self.verifier.verify_record(rec)
                with self.subTest(conclusion=conclusion, jobs=jobs):
                    self.assertEqual(out["verdict"], "UNPROVABLE")
                    self.assertEqual(out["test_execution"], "unverified")
                    self.assertIn("no_test_jobs_executed", out["reasons"])
                    self.assertNotEqual(out["verdict"], "FAIL")

    def test_missing_or_partial_evidence_stays_unprovable(self):
        good_job = {"id": 1, "status": "completed", "conclusion": "success",
                    "is_test_job": True}
        base = {"id": "guard", "status_lookup": "ok", "status": "completed",
                "conclusion": "success", "jobs": [good_job]}

        lookup_err = dict(base, status_lookup="http_403")
        self.assertEqual(self.verifier.verify_record(lookup_err)["verdict"], "UNPROVABLE")

        running = dict(base, status="in_progress", conclusion=None)
        self.assertEqual(self.verifier.verify_record(running)["verdict"], "UNPROVABLE")

        paginated = dict(base, jobs_total_count=5)
        out = self.verifier.verify_record(paginated)
        self.assertEqual(out["verdict"], "UNPROVABLE")
        self.assertIn("job_list_incomplete", out["reasons"])

        missing_jobs = {k: v for k, v in base.items() if k != "jobs"}
        out = self.verifier.verify_record(missing_jobs)
        self.assertEqual(out["verdict"], "UNPROVABLE")
        self.assertIn("jobs_list_missing", out["reasons"])

        two_jobs_one_unfinished = dict(
            base, jobs=[good_job, {"id": 2, "status": "queued", "conclusion": None,
                                   "is_test_job": True}])
        out = self.verifier.verify_record(two_jobs_one_unfinished)
        self.assertEqual(out["verdict"], "UNPROVABLE")
        self.assertNotEqual(out["verdict"], "PASS")

        broken_copy = copy.deepcopy(base)
        broken_copy["jobs"][0]["conclusion"] = "cancelled"
        self.assertEqual(self.verifier.verify_record(broken_copy)["verdict"], "UNPROVABLE")

    def test_manifest_hashes_and_credit(self):
        manifest = json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["contributor_credit"], "@rksharma-owg")
        self.assertTrue(manifest["synthetic"])
        for entry in manifest["files"]:
            data = (FIXTURE_DIR / entry["file"]).read_bytes()
            self.assertEqual(len(data), entry["bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
        readme = (FIXTURE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("@rksharma-owg", readme)
        self.assertIn("https://github.com/modelcontextprotocol/mcpb/actions/runs/52185015517", readme)


if __name__ == "__main__":
    unittest.main()
