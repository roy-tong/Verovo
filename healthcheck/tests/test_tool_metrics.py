import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import tool_metrics


def request(task, run, tool, index, *, final=False, operation=None, success=True, model=""):
    return {
        "task_id": task,
        "run_id": run,
        "tool": tool,
        "request_index": index,
        "final_batch": final,
        "response_error": False,
        "operation_id": operation or "",
        "success": success,
        "model": model,
        "cost": "1",
    }


class ToolMetricsTests(unittest.TestCase):
    def write(self, rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "requests.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        return str(path)

    def test_primary_reversal_tie_and_same(self):
        rows = [
            # task 1: participation picks A, final picks B -> necessarily changed
            request("t1", "r1", "A", 1, operation="a1"),
            request("t1", "r2", "A", 1, operation="a2"),
            request("t1", "r2", "B", 2, final=True, operation="b1"),
            # task 2: same top set under both metrics
            request("t2", "r1", "A", 1, final=True, operation="a3"),
            request("t2", "r2", "A", 1, final=True, operation="a4"),
            # task 3: participation tie, final picks B -> depends on tie handling
            request("t3", "r1", "A", 1, operation="a5"),
            request("t3", "r1", "B", 2, final=True, operation="b2"),
        ]
        payload = tool_metrics.analyze(tool_metrics.load_requests(self.write(rows)), bootstrap=100)
        primary = payload["primary_comparison"]
        self.assertEqual(primary["counts"]["necessarily_changed"], 1)
        self.assertEqual(primary["counts"]["same"], 1)
        self.assertEqual(primary["counts"]["depends_on_tie"], 1)
        self.assertEqual(primary["necessarily_changed_rate"], 1 / 3)
        self.assertEqual(primary["tie_dependent_upper"], 2 / 3)
        self.assertEqual(primary["changed_tasks"][0]["task_id"], "t1")
        self.assertIsNotNone(primary["bootstrap_95"])

    def test_by_model_is_reported_separately(self):
        rows = [
            request("t1", "r1", "A", 1, operation="a1", model="m1"),
            request("t1", "r2", "A", 1, operation="a2", model="m1"),
            request("t1", "r2", "B", 2, final=True, operation="b1", model="m1"),
            request("t2", "r1", "A", 1, final=True, operation="a3", model="m2"),
        ]
        payload = tool_metrics.analyze(tool_metrics.load_requests(self.write(rows)), bootstrap=100)
        self.assertEqual(payload["by_model"]["m1"]["necessarily_changed"], 1)
        self.assertEqual(payload["by_model"]["m1"]["rate"], 1.0)
        self.assertEqual(payload["by_model"]["m2"]["queues"], 1)

    def test_duplicate_request_identity_rejected(self):
        row = request("t1", "r1", "A", 1, operation="a1")
        with self.assertRaisesRegex(tool_metrics.ToolMetricsError, "duplicate request identity"):
            tool_metrics.load_requests(self.write([row, dict(row)]))

    def test_missing_required_field_rejected(self):
        row = request("t1", "r1", "A", 1)
        row["task_id"] = ""
        with self.assertRaisesRegex(tool_metrics.ToolMetricsError, "task_id"):
            tool_metrics.load_requests(self.write([row]))

    def test_render_and_boundary(self):
        rows = [request("t1", "r1", "A", 1, operation="a1")]
        payload = tool_metrics.analyze(tool_metrics.load_requests(self.write(rows)), bootstrap=100)
        text = tool_metrics.render(payload)
        self.assertIn("Tool review queue", text)
        self.assertIn("changed review order", payload["boundary"])


if __name__ == "__main__":
    unittest.main()
