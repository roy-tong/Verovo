from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import ovo_telemetry_adapter as adapter
from verovo_healthcheck import telemetry_adapter


def event(**overrides):
    base = {
        "schema": "ovo.capability-usage/2",
        "event_id": "11111111-1111-4111-8111-111111111111",
        "event_type": "capability.completed",
        "occurred_at": "2026-12-09T00:00:00Z",
        "observed_at": "2026-12-09T00:00:01Z",
        "product": {"name": "growovo", "version": "1.13.0"},
        "capability_id": "GROW-C12",
        "scenario_id": "G-S07",
        "identity": {
            "installation_ref": "ir_" + "a" * 32,
            "session_id": "ses_x",
            "invocation_id": "inv_x",
            "task_id": "task-1",
            "run_id": "run-1",
            "trace_id": "b" * 32,
            "span_id": "c" * 16,
            "parent_span_id": None,
        },
        "runtime": {
            "entrypoint": "mcp", "transport": "stdio", "host": "codex",
            "host_version": "unknown", "host_identity_source": "mcp_client_info",
            "host_identity_strength": "declared", "os": "macOS", "architecture": "arm64",
        },
        "execution": {
            "status": "completed", "duration_ms": 10, "retry_count": 0,
            "fallback_code": None, "error_code": None, "error_fingerprint": None,
            "product_status": "committed",
        },
        "collection": {
            "source_instance_id": "si_x", "source_sequence": 1,
            "sequence_epoch": "2026-12", "dropped_since_last_report": 0,
        },
        "consent": {"grant_ref": "consent_x", "scope": "usage", "policy_version": "1"},
        "details": {"channel": "x"},
    }
    base.update(overrides)
    return base


class OvoTelemetryAdapterTests(unittest.TestCase):
    def test_attempt_is_not_an_operation(self):
        ev = event()
        observed = adapter.from_capability_usage(ev)
        self.assertEqual("attempt_completed", observed["candidate_kind"])
        self.assertTrue(observed["provenance"]["attempt_bound"])
        self.assertFalse(observed["provenance"]["operation_bound"])
        self.assertEqual("", observed["operation_id"])
        self.assertEqual("", observed["economic_operation_id"])
        self.assertEqual(ev["event_id"], observed["source_record_id"])
        self.assertEqual(ev["identity"]["trace_id"], observed["trace_id"])
        self.assertEqual(ev["identity"]["span_id"], observed["span_id"])
        self.assertEqual(ev["identity"]["task_id"], observed["task_id"])
        self.assertEqual(ev["identity"]["run_id"], observed["run_id"])
        self.assertTrue(observed["attempt_id"])
        self.assertEqual("candidate", observed["identity_status"])
        self.assertEqual("source_candidate", observed["identity_kind"])

    def test_unknown_cost_stays_unknown(self):
        observed = adapter.from_capability_usage(event())
        self.assertIsNone(observed["cost"])
        self.assertTrue(observed["unknown_cost"])
        self.assertFalse(observed["provenance"]["financialized"])

    def test_delivery_is_not_buyer_acceptance(self):
        observed = adapter.from_capability_usage(event(
            event_type="delivery.accepted",
            consent={"grant_ref": "consent_x", "scope": "outcomes", "policy_version": "1"}))
        self.assertEqual("outcome_candidate", observed["candidate_kind"])
        self.assertFalse(observed["provenance"]["buyer_acceptance_verified"])
        self.assertTrue(observed["provenance"]["provider_side_evidence"])

    def test_result_receipt_preserves_qualification(self):
        observed = adapter.from_result_receipt({
            "schema": "ovo.result-receipt/1", "receipt_id": "receipt-1",
            "task_id": "task-1", "run_id": "run-1", "subject_id": "subject-1",
            "origin_product": "growovo", "origin_version": "1.13.0",
            "occurred_at": "2026-12-09T00:00:00Z", "observed_at": "2026-12-09T00:00:01Z",
            "assertion": "engagement_observed", "qualification": "L2",
            "verification_state": "observed", "human_review": "pending",
        })
        self.assertEqual("L2", observed["provenance"]["qualification"])
        self.assertNotEqual("verified_business_outcome",
                            observed["provenance"]["verification_state"])
        self.assertTrue(observed["provenance"]["subject_pseudonymized"])
        self.assertNotIn("subject-1", observed["external_ids"]["subject_ref"])
        self.assertTrue(observed["external_ids"]["subject_ref"].startswith("subject_"))

    def test_declared_attempts_pair_verbatim_and_stay_distinct(self):
        first = event(event_type="capability.invoked", identity=dict(
            event()["identity"], attempt_id="att_" + "a" * 24, span_id="a" * 16))
        second = event(event_type="capability.completed", identity=dict(
            event()["identity"], attempt_id="att_" + "a" * 24, span_id="b" * 16))
        third = event(event_type="capability.completed", identity=dict(
            event()["identity"], attempt_id="att_" + "c" * 24, span_id="c" * 16))
        observed = [adapter.from_capability_usage(row)
                    for row in (first, second, third)]
        self.assertEqual("declared", observed[0]["provenance"]["attempt_source"])
        self.assertEqual(observed[0]["provenance"]["attempt_id"],
                         observed[1]["provenance"]["attempt_id"])
        self.assertNotEqual(observed[1]["provenance"]["attempt_id"],
                            observed[2]["provenance"]["attempt_id"])
        self.assertTrue(all(row["provenance"]["attempt_bound"] for row in observed))

    def test_acceptance_verdict_is_evidence_not_verified_value(self):
        observed = adapter.from_acceptance_record({
            "schema": "ovo.acceptance-record/1", "acceptance_id": "a-1",
            "contract_id": "c-1", "trace_id": "b" * 32, "deliverable_id": "d-1",
            "criterion": "coverage", "verdict": "PASS", "checked_by": "reviewer",
            "checked_at": "2026-12-09T00:00:00Z",
        })
        self.assertEqual("outcome_evidence", observed["candidate_kind"])
        self.assertEqual("PASS", observed["provenance"]["verdict"])
        self.assertFalse(observed["provenance"]["buyer_acceptance_verified"])

    def test_batch_keeps_event_grain(self):
        batch = adapter.to_batch([adapter.from_capability_usage(event())],
                                 source="ovo-capability-usage")
        self.assertEqual("verovo.telemetry-batch/1", batch["schema"])
        self.assertEqual(1, batch["count"])
        self.assertEqual(["event"], batch["grains"])

    def test_telemetry_import_reads_event_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            path.write_text(json.dumps(event()) + "\n", encoding="utf-8")
            batch = telemetry_adapter.load(path, "ovo-capability-usage", strict=False)
        self.assertEqual(1, batch["count"])
        self.assertTrue(batch["source_version"].startswith("ovo-capability-usage"))
        self.assertEqual("event", batch["observations"][0]["grain"])


if __name__ == "__main__":
    unittest.main()
