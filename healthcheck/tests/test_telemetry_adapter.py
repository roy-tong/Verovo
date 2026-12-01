#!/usr/bin/env python3
"""O-04: external telemetry is a candidate observation, never a verified bill."""
import sys
import unittest
from pathlib import Path

HEALTHCHECK_ROOT = Path(__file__).resolve().parents[1]
if str(HEALTHCHECK_ROOT) not in sys.path:
    sys.path.insert(0, str(HEALTHCHECK_ROOT))

from verovo_healthcheck import telemetry_adapter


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

    def test_normalize_rejects_unknown_source_and_keeps_batch_boundary(self):
        with self.assertRaises(ValueError):
            telemetry_adapter.normalize([], "mystery")
        batch = telemetry_adapter.normalize(
            [{"request_id": "r1", "model": "m", "response_cost": 1}], "litellm")
        self.assertEqual("verovo.telemetry-batch/1", batch["schema"])
        self.assertEqual(1, batch["count"])


if __name__ == "__main__":
    unittest.main()
