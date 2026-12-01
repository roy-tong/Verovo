#!/usr/bin/env python3
"""O-04: external telemetry is a candidate observation, never a verified bill."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HEALTHCHECK_ROOT = Path(__file__).resolve().parents[1]
if str(HEALTHCHECK_ROOT) not in sys.path:
    sys.path.insert(0, str(HEALTHCHECK_ROOT))

from verovo_healthcheck import cli, telemetry_adapter


class TelemetryAdapterTest(unittest.TestCase):
    def test_otel_genai_span_carries_tokens_and_cost(self):
        row = telemetry_adapter.from_otel_span({
            "span_id": "s1",
            "attributes": {
                "gen_ai.request.model": "gpt-5",
                "gen_ai.usage.input_tokens": 100,
                "gen_ai.usage.output_tokens": 20,
                "verovo.cost": "0.42",
                "verovo.currency": "usd",
            },
        })
        self.assertEqual("otel", row["source"])
        self.assertEqual("gpt-5", row["model"])
        self.assertEqual(100, row["input_tokens"])
        self.assertEqual(20, row["output_tokens"])
        self.assertEqual("0.42", row["cost"])
        self.assertEqual("USD", row["currency"])
        self.assertFalse(row["unknown_cost"])

    def test_litellm_and_ccusage_rows_normalize_to_the_same_contract(self):
        litellm = telemetry_adapter.from_litellm({
            "request_id": "r1", "model": "claude", "prompt_tokens": 30,
            "completion_tokens": 10, "response_cost": 0.12,
        })
        self.assertEqual("litellm", litellm["source"])
        self.assertEqual(30, litellm["input_tokens"])
        self.assertEqual("0.12", litellm["cost"])
        ccusage = telemetry_adapter.from_ccusage({
            "session": "s1", "model": "gpt-5", "input_tokens": 200,
            "output_tokens": 50, "total_cost": 1.5, "date": "2026-12-01",
        })
        self.assertEqual("ccusage", ccusage["source"])
        self.assertEqual(200, ccusage["input_tokens"])
        self.assertEqual("1.5", ccusage["cost"])

    def test_missing_cost_stays_unknown_not_zero(self):
        row = telemetry_adapter.from_litellm({
            "request_id": "r2", "model": "claude", "prompt_tokens": 5,
            "completion_tokens": 1,
        })
        self.assertIsNone(row["cost"])
        self.assertTrue(row["unknown_cost"])
        self.assertIn("不替代买方审计", row["boundary"])

    def test_zero_cost_is_observed_zero_not_unknown(self):
        row = telemetry_adapter.from_litellm({
            "request_id": "zero", "response_cost": 0, "prompt_tokens": 0,
            "completion_tokens": 0,
        })
        self.assertEqual("0", row["cost"])
        self.assertFalse(row["unknown_cost"])
        self.assertEqual(0, row["input_tokens"])

    def test_invalid_numeric_values_are_rejected_not_truncated(self):
        for value in ("NaN", "Infinity", -1, "-0.1"):
            with self.subTest(cost=value), self.assertRaises(ValueError):
                telemetry_adapter.from_litellm({"request_id": "x", "response_cost": value})
        for value in (-1, 1.5, "2.5"):
            with self.subTest(tokens=value), self.assertRaises(ValueError):
                telemetry_adapter.from_litellm({"request_id": "x", "prompt_tokens": value})

    def test_observation_and_ingestion_times_are_separate(self):
        row = telemetry_adapter.from_litellm({"request_id": "x"})
        self.assertEqual("", row["observed_at"])
        self.assertTrue(row["ingested_at"])
        self.assertNotEqual(row["observed_at"], row["ingested_at"])

    def test_otel_span_id_is_not_replaced_by_trace_id(self):
        row = telemetry_adapter.from_otel_span({"trace_id": "trace-1", "attributes": {}})
        self.assertEqual("", row["operation_id"])
        self.assertEqual("trace-1", row["external_ids"]["trace_id"])
        self.assertEqual("span", row["grain"])

    def test_real_otel_resource_spans_json_file_is_loaded(self):
        document = {"resourceSpans": [{"scopeSpans": [{"spans": [{
            "spanId": "span-1", "traceId": "trace-1", "startTimeUnixNano": "1767225600000000000",
            "attributes": [
                {"key": "gen_ai.request.model", "value": {"stringValue": "gpt"}},
                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": 12}},
                {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 3}},
                {"key": "verovo.cost", "value": {"stringValue": "0"}},
                {"key": "verovo.currency", "value": {"stringValue": "USD"}},
            ],
        }]}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "otel.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            batch = telemetry_adapter.load(path, "otel")
        self.assertEqual(1, batch["count"])
        row = batch["observations"][0]
        self.assertEqual("span-1", row["operation_id"])
        self.assertEqual(12, row["input_tokens"])
        self.assertEqual("0", row["cost"])
        self.assertEqual("2026-01-01T00:00:00+00:00", row["observed_at"])
        self.assertEqual("otel-resource-spans", batch["source_version"])
        self.assertTrue(batch["source_sha256"].startswith("sha256:"))

    def test_real_litellm_jsonl_and_ccusage_daily_json_are_loaded_at_their_own_grain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            litellm = root / "litellm.jsonl"
            litellm.write_text(json.dumps({
                "request_id": "req-1", "model": "claude", "startTime": "2026-12-01T01:00:00Z",
                "usage": {"prompt_tokens": 10, "completion_tokens": 2}, "response_cost": 0,
            }) + "\n", encoding="utf-8")
            llm = telemetry_adapter.load(litellm, "litellm")
            ccusage = root / "ccusage.json"
            ccusage.write_text(json.dumps({"daily": [{
                "date": "2026-12-01", "inputTokens": 100, "outputTokens": 20,
                "costUSD": 1.25, "models": ["claude"],
            }]}), encoding="utf-8")
            cc = telemetry_adapter.load(ccusage, "ccusage")
        self.assertEqual("request", llm["observations"][0]["grain"])
        self.assertEqual(10, llm["observations"][0]["input_tokens"])
        self.assertEqual("day", cc["observations"][0]["grain"])
        self.assertEqual("USD", cc["observations"][0]["currency"])
        self.assertEqual("1.25", cc["observations"][0]["cost"])

    def test_mixed_grains_and_duplicate_identities_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "grain"):
            telemetry_adapter.normalize([
                {"session": "s1", "date": "2026-12-01"},
                {"id": "event-1", "timestamp": "2026-12-01T00:00:00Z"},
            ], "ccusage")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            telemetry_adapter.normalize([
                {"request_id": "r1", "model": "m"}, {"request_id": "r1", "model": "m"},
            ], "litellm")

    def test_cli_imports_a_real_telemetry_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rows.jsonl"
            path.write_text('{"request_id":"r1","response_cost":0}\n', encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = cli.main(["telemetry-import", "--file", str(path),
                                 "--source", "litellm", "--json"])
        self.assertEqual(0, code)
        self.assertEqual(1, json.loads(output.getvalue())["count"])

    def test_normalize_rejects_unknown_source_and_keeps_batch_boundary(self):
        with self.assertRaises(ValueError):
            telemetry_adapter.normalize([], "mystery")
        batch = telemetry_adapter.normalize(
            [{"request_id": "r1", "model": "m", "response_cost": 1}], "litellm")
        self.assertEqual("verovo.telemetry-batch/1", batch["schema"])
        self.assertEqual(1, batch["count"])


if __name__ == "__main__":
    unittest.main()
