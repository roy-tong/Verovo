"""Tests for OpenAI, Anthropic, Langfuse and Bedrock telemetry-import sources."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HC))
sys.path.insert(0, str(HC.parent / "buyer-ledger"))

from verovo_healthcheck import mcp_server, telemetry_adapter  # noqa: E402


def _write_csv(path: Path, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


class VendorConnectorTests(unittest.TestCase):
    def test_parsers_registered_and_mcp_enum_in_sync(self):
        for name in ("openai", "anthropic", "langfuse", "bedrock"):
            self.assertIn(name, telemetry_adapter.PARSERS)
        tool = next(t for t in mcp_server.TOOLS if t["name"] == "verovo_telemetry_import")
        self.assertEqual(list(telemetry_adapter.PARSERS.keys()), tool["inputSchema"]["properties"]["source"]["enum"])

    def test_openai_usage_api_buckets_and_cost_decimal_exactness(self):
        usage_doc = {
            "object": "page",
            "data": [{
                "start_time": 1767225600, "end_time": 1767312000,  # exact 86400s -> day grain
                "results": [
                    {"model": "gpt-5.2", "input_tokens": 1200, "output_tokens": 80, "input_cached_tokens": 300, "project_id": "proj_1"},
                    {"model": "gpt-5.2-mini", "input_tokens": 400, "output_tokens": 40, "input_cached_tokens": 0, "project_id": "proj_1"},
                ],
            }],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "openai-usage.json"
            p.write_text(json.dumps(usage_doc), encoding="utf-8")
            batch = telemetry_adapter.load(p, "openai", strict=False)
            self.assertEqual(batch["count"], 2, batch["rejects"])
            self.assertEqual(batch["grains"], ["day"])
            self.assertEqual(batch["raw"], batch["accepted"] + batch["duplicates"] + batch["invalid"] + batch["unsupported"])
            first = batch["observations"][0]
            self.assertEqual(first["input_tokens"], 1200)
            self.assertEqual(first["output_tokens"], 80)
            self.assertIsNone(first["cost"])  # never guessed from model prices
            self.assertTrue(first["unknown_cost"])
            self.assertEqual(first["provenance"]["token_details"]["cached_input_tokens"], 300)
            self.assertIn("/data/0/results/0", first["provenance"]["location"]["pointer"])

        cost_doc = {
            "data": [{
                "start_time": 1767225600, "end_time": 1767312000,
                "results": [{"amount": {"value": "0.12345678", "currency": "usd"}, "line_item": "gpt-5.2 input"}],
            }],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "openai-cost.json"
            p.write_text(json.dumps(cost_doc), encoding="utf-8")
            batch = telemetry_adapter.load(p, "openai", strict=False)
            self.assertEqual(batch["count"], 1)
            obs = batch["observations"][0]
            self.assertEqual(obs["cost"], "0.12345678")
            self.assertEqual(obs["currency"], "USD")
            self.assertFalse(obs["unknown_cost"])

    def test_openai_csv_rejects_bad_tokens_and_dedupes_exact_duplicates(self):
        rows = [
            {"date": "2026-12-01", "model": "gpt-5.2", "input_tokens": "100", "output_tokens": "20", "project_id": "p1"},
            {"date": "2026-12-01", "model": "gpt-5.2", "input_tokens": "100", "output_tokens": "20", "project_id": "p1"},
            {"date": "2026-12-01", "model": "gpt-5.2", "input_tokens": "-5", "output_tokens": "20", "project_id": "p2"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "openai.csv"
            _write_csv(p, rows)
            batch = telemetry_adapter.load(p, "openai", strict=False)
            self.assertEqual(batch["raw"], 3)
            self.assertEqual(batch["accepted"], 1)
            self.assertEqual(batch["duplicates"], 1)
            self.assertEqual(batch["invalid"], 1)
            self.assertEqual(batch["raw"], batch["accepted"] + batch["duplicates"] + batch["invalid"] + batch["unsupported"])
            self.assertEqual([r["code"] for r in batch["rejects"]], ["exact_duplicate", "invalid_numeric"])
            self.assertEqual(batch["grains"], ["day"])

    def test_anthropic_usage_tokens_kept_separate_and_cost_cents_converted(self):
        doc = {
            "data": [
                {"starting_on": "2026-12-01", "ending_on": "2026-12-02", "results": [
                    {"model": "claude-sonnet-4-5", "uncached_input_tokens": 500, "cache_read_input_tokens": 2000,
                     "cache_creation_input_tokens": 50, "output_tokens": 120},
                ]},
            ],
        }
        cost_doc = {
            "data": [
                {"starting_on": "2026-12-01", "ending_on": "2026-12-02", "results": [
                    {"amount": "1234.56", "currency": "usd", "model": "claude-sonnet-4-5"},
                ]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "a-usage.json"
            p1.write_text(json.dumps(doc), encoding="utf-8")
            b1 = telemetry_adapter.load(p1, "anthropic", strict=False)
            self.assertEqual(b1["count"], 1)
            obs = b1["observations"][0]
            self.assertEqual(obs["input_tokens"], 500)
            self.assertEqual(obs["provenance"]["token_details"]["cache_read_input_tokens"], 2000)
            self.assertIsNone(obs["cost"])

            p2 = Path(tmp) / "a-cost.json"
            p2.write_text(json.dumps(cost_doc), encoding="utf-8")
            b2 = telemetry_adapter.load(p2, "anthropic", strict=False)
            self.assertEqual(b2["count"], 1)
            obs2 = b2["observations"][0]
            self.assertEqual(obs2["cost"], "12.3456")  # cents 1234.56 / 100 exact Decimal, never float
            self.assertEqual(obs2["currency"], "USD")

    def test_langfuse_generations_cost_and_non_generation_rows(self):
        doc = {"data": [
            {"id": "obs-1", "type": "GENERATION", "model": "gpt-5.2", "traceId": "trace-1",
             "startTime": "2026-12-01T10:00:00Z", "usage": {"input": 100, "output": 30},
             "calculatedTotalCost": 0.004321},
            {"id": "obs-2", "type": "GENERATION", "model": "gpt-5.2", "traceId": "trace-2",
             "startTime": "2026-12-01T11:00:00Z", "usage": {"input": 50, "output": 10}},
            {"id": "span-1", "type": "SPAN", "startTime": "2026-12-01T10:00:00Z"},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "lf.json"
            p.write_text(json.dumps(doc), encoding="utf-8")
            batch = telemetry_adapter.load(p, "langfuse", strict=False)
            self.assertEqual(batch["count"], 2)
            self.assertEqual(batch["raw"], 3)
            self.assertEqual(batch["accepted"], 2)
            self.assertEqual(batch["invalid"], 1)
            self.assertEqual(batch["grains"], ["request"])
            obs0 = batch["observations"][0]
            self.assertEqual(obs0["cost"], "0.004321")  # exact Decimal string, not float binary artifact
            self.assertIsNone(batch["observations"][1]["cost"])
            self.assertTrue(batch["observations"][1]["unknown_cost"])

    def test_bedrock_invocation_logs_no_pricing_and_mixed_grain_refused(self):
        lines = [
            {"timestamp": "2026-12-01T12:00:00Z", "requestId": "req-1", "modelId": "anthropic.claude-sonnet-4-5",
             "inputTokenCount": 321, "outputTokenCount": 45, "awsRegion": "us-east-1"},
            {"timestamp": "2026-12-01T12:00:01Z", "requestId": "req-2", "modelId": "anthropic.claude-sonnet-4-5",
             "inputTokenCount": 100, "outputTokenCount": 10},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bedrock.jsonl"
            p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
            batch = telemetry_adapter.load(p, "bedrock", strict=False)
            self.assertEqual(batch["count"], 2)
            self.assertEqual(batch["grains"], ["request"])
            self.assertTrue(all(o["cost"] is None for o in batch["observations"]))

            # Mixing a requestId row and a day row in one file must fail closed on grain mixing.
            mixed = lines + [{"date": "2026-12-02", "model": "m", "input_tokens": 10, "output_tokens": 5}]
            p2 = Path(tmp) / "bedrock-mixed.json"
            p2.write_text(json.dumps(mixed), encoding="utf-8")
            with self.assertRaises(ValueError):
                telemetry_adapter.load(p2, "bedrock", strict=False)

    def test_cli_telemetry_import_new_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "oai.jsonl"
            p.write_text(json.dumps({"date": "2026-12-01", "model": "gpt-5.2", "input_tokens": 11, "output_tokens": 4}) + "\n",
                         encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(HC / "verovo"), "telemetry-import", "--file", str(p), "--source", "openai", "--json"],
                cwd=tmp, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["count"], 1)
            self.assertEqual(payload["observations"][0]["input_tokens"], 11)


if __name__ == "__main__":
    unittest.main()
