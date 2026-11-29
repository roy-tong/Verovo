import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import control_coverage


def case(paths, *, receipt=True, amount="0.00", complete=True):
    document = {
        "schema": "verovo.control-coverage/1",
        "scope": {"account": "acct-1"},
        "paths": paths,
        "subsequent_spend": {
            "amount": amount,
            "currency": "USD",
            "complete": complete,
            "source_ref": "monitor:2026-11",
        },
    }
    if receipt:
        document["control_receipt"] = {
            "status": "PASS",
            "readback": {"status": "stopped", "source_ref": "runtime:stop:1"},
            "warning_delay_seconds": 12,
        }
    return document


class ControlCoverageTests(unittest.TestCase):
    def test_complete_controlled_path_passes(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled", "evidence_ref": "e1"},
            {"path_id": "p2", "coverage": "controlled", "evidence_ref": "e2"},
        ]))
        self.assertEqual(payload["status"], "PASS")
        self.assertEqual(payload["coverage"]["controlled_share"], 1.0)
        self.assertIsNone(payload["actual_avoided_spend"])

    def test_uncontrolled_path_fails(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled"},
            {"path_id": "p2", "coverage": "uncontrolled"},
        ]))
        self.assertEqual(payload["status"], "FAIL")
        self.assertIn("CONTROL_PATH_UNCONTROLLED", payload["reason_codes"])
        self.assertEqual(len(payload["coverage"]["gaps"]), 1)

    def test_bypass_fails_even_if_marked_controlled(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled", "bypass": True},
        ]))
        self.assertEqual(payload["status"], "FAIL")

    def test_unknown_path_is_unprovable(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled"},
            {"path_id": "p2", "coverage": "unknown"},
        ]))
        self.assertEqual(payload["status"], "UNPROVABLE")
        self.assertIn("CONTROL_PATH_UNKNOWN", payload["reason_codes"])

    def test_missing_receipt_is_unprovable(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled"}], receipt=False))
        self.assertEqual(payload["status"], "UNPROVABLE")
        self.assertIn("CONTROL_RECEIPT_MISSING", payload["reason_codes"])

    def test_incomplete_subsequent_spend_is_unprovable(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled"}], complete=False))
        self.assertEqual(payload["status"], "UNPROVABLE")
        self.assertIn("SUBSEQUENT_SPEND_COVERAGE_INCOMPLETE", payload["reason_codes"])

    def test_positive_post_stop_spend_fails(self):
        payload = control_coverage.evaluate(case([
            {"path_id": "p1", "coverage": "controlled"}], amount="2.50"))
        self.assertEqual(payload["status"], "FAIL")
        self.assertIn("POST_STOP_SPEND_DETECTED", payload["reason_codes"])

    def test_duplicate_and_invalid_paths_rejected(self):
        with self.assertRaisesRegex(control_coverage.ControlCoverageError, "duplicate path_id"):
            control_coverage.evaluate(case([
                {"path_id": "p1", "coverage": "controlled"},
                {"path_id": "p1", "coverage": "controlled"},
            ]))
        with self.assertRaisesRegex(control_coverage.ControlCoverageError, "coverage"):
            control_coverage.evaluate(case([{"path_id": "p1", "coverage": "partial"}]))

    def test_loader_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "control.json"
            path.write_text(json.dumps(case([
                {"path_id": "p1", "coverage": "controlled"}])))
            payload = control_coverage.evaluate(control_coverage.load_case(path))
        self.assertIn("Control coverage", control_coverage.render(payload))


if __name__ == "__main__":
    unittest.main()
