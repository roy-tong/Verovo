import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from verovo_healthcheck import cli, mcp_server


def run_cli(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(args)
    return code, out.getvalue(), err.getvalue()


class ProjectionCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_evidence_review_cli(self):
        case = self.root / "evidence.json"
        case.write_text(json.dumps({
            "schema": "verovo.evidence-review/1", "case_id": "GS-02", "currency": "USD",
            "available_evidence": ["invoice", "contract", "events"],
            "contract": {"unit_price": "0.90", "evidence_ref": "contract#/price"},
            "invoice": {"amount": "0.90", "evidence_ref": "invoice#/total"},
            "attempts": [{"attempt_id": "a%d" % n, "operation_id": "op%d" % (n // 4)}
                         for n in range(4)],
        }), encoding="utf-8")
        report = self.root / "evidence.md"
        code, out, err = run_cli(["evidence-review", "--case", str(case), "--json",
                                  "--markdown", str(report)])
        self.assertEqual(0, code, err)
        payload = json.loads(out)
        self.assertEqual("MATCH", payload["difference"]["conclusion"])
        self.assertIn("Payable range", report.read_text())

    def test_review_queue_cli(self):
        requests = self.root / "requests.jsonl"
        rows = [
            {"task_id": "t1", "run_id": "r1", "tool": "A", "request_index": 1},
            {"task_id": "t1", "run_id": "r2", "tool": "A", "request_index": 1},
            {"task_id": "t1", "run_id": "r2", "tool": "B", "request_index": 2, "final_batch": True},
        ]
        requests.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        code, out, err = run_cli(["review-queue", "--file", str(requests),
                                  "--bootstrap", "100", "--json"])
        self.assertEqual(0, code, err)
        payload = json.loads(out)
        self.assertEqual(1, payload["primary_comparison"]["counts"]["necessarily_changed"])

    def test_control_coverage_cli(self):
        case = self.root / "control.json"
        case.write_text(json.dumps({
            "schema": "verovo.control-coverage/1",
            "paths": [{"path_id": "p1", "coverage": "controlled"}],
            "control_receipt": {"status": "PASS", "readback": {"status": "stopped", "source_ref": "r1"}},
            "subsequent_spend": {"amount": "0.00", "currency": "USD", "complete": True, "source_ref": "m1"},
        }), encoding="utf-8")
        code, out, err = run_cli(["control-coverage", "--case", str(case), "--json"])
        self.assertEqual(0, code, err)
        self.assertEqual("PASS", json.loads(out)["status"])

    def test_experiment_pairs_cli(self):
        case = self.root / "pairs.json"
        case.write_text(json.dumps({
            "schema": "verovo.paired-experiment/1", "experiment_id": "E4",
            "allocation": "randomized", "currency": "USD", "quality_floor": "0.5",
            "pairs": [{"task_id": "t%d" % n, "control_success": True,
                       "treatment_success": False, "control_cost": "1", "treatment_cost": "1",
                       "control_quality": "0.9", "treatment_quality": "0.9"}
                      for n in range(30)],
        }), encoding="utf-8")
        code, out, err = run_cli(["experiment-pairs", "--case", str(case),
                                  "--iterations", "200", "--json"])
        self.assertEqual(0, code, err)
        self.assertIn(json.loads(out)["status"], ("control_better", "inconclusive"))

    def test_decision_utility_cli(self):
        case = self.root / "decision.json"
        case.write_text(json.dumps({
            "schema": "verovo.decision-utility/1", "currency": "USD",
            "prior_choice": "S1", "actual_choice": "S2",
            "strategies": {
                "S1": [{"task_id": "t1", "success": True, "cost": "2"}],
                "S2": [{"task_id": "t1", "success": True, "cost": "1"}],
            },
        }), encoding="utf-8")
        code, out, err = run_cli(["decision-utility", "--case", str(case), "--json"])
        self.assertEqual(0, code, err)
        self.assertEqual("S2", json.loads(out)["recommended"])


class ProjectionMcpTests(unittest.TestCase):
    def test_manifest_exposes_projection_actions(self):
        tool = next(row for row in mcp_server.TOOLS if row["name"] == "verovo_economics_ops")
        actions = tool["inputSchema"]["properties"]["action"]["enum"]
        for action in ("evidence_review", "review_queue", "control_coverage",
                       "experiment_pairs", "decision_utility"):
            self.assertIn(action, actions)
        self.assertIn("case", tool["inputSchema"]["properties"])

    def test_mcp_review_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "requests.jsonl"
            path.write_text(json.dumps({
                "task_id": "t1", "run_id": "r1", "tool": "A", "request_index": 1,
            }) + "\n", encoding="utf-8")
            result = mcp_server.call_tool("verovo_economics_ops", {
                "action": "review_queue", "file": str(path)})
        self.assertFalse(result.get("isError"), result)
        self.assertEqual("verovo.tool-review-queue/1",
                         json.loads(result["content"][0]["text"])["schema"])


if __name__ == "__main__":
    unittest.main()
