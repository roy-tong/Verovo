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
    def test_ovo_sources_import_all_products_without_self_certifying_outcomes(self):
        products = ("askovo", "growovo", "folovo", "verovo", "vidovo")
        runs = [
            {"schema": "ovo.eval-run/1", "product": {"name": product}, "run_id": "RUN-1",
             "experiment_id": "EXP-1", "case_id": "case-1", "run_status": "COMPLETED",
             "started_at": "2026-12-08T09:00:00+08:00", "user_acceptance": "ACCEPTED",
             "metrics": {"total_cost": 0, "human_minutes": 2}}
            for product in products
        ]
        observations = telemetry_adapter.normalize(runs, "ovo-eval")["observations"]
        self.assertEqual(5, len({row["source_record_id"] for row in observations}))
        self.assertTrue(all(row["operation_id"] == "" for row in observations))
        self.assertTrue(all(row["economic_operation_id"] == "" for row in observations))
        self.assertTrue(all(row["unknown_cost"] for row in observations))
        self.assertTrue(all(row["human_minutes"] == "2" for row in observations))
        self.assertTrue(all(not row["provenance"]["buyer_acceptance_verified"] for row in observations))
        tasks = [{"schema": "ovo.task-result/1", "product": product, "task_id": "task",
                  "status": "completed"} for product in products]
        report = telemetry_adapter.normalize(tasks + tasks[:1], "ovo-task-result", strict=False)
        self.assertEqual(5, report["count"])
        self.assertEqual(1, report["duplicates"])
        self.assertTrue(all(row["unknown_cost"] for row in report["observations"]))
        task = dict(tasks[0], human_effort_minutes={
            "supervision": 2, "confirmation": 3, "rework": 0, "acceptance": 5})
        observed = telemetry_adapter.from_ovo_task_result(task)
        self.assertEqual({"supervision": "2", "confirmation": "3",
                          "rework": "0", "acceptance": "5"},
                         observed["human_effort_minutes"])
        with self.assertRaisesRegex(ValueError, "four OVO human time phases"):
            telemetry_adapter.from_ovo_task_result(
                dict(tasks[0], human_effort_minutes={"supervision": 2}))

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
        self.assertEqual("span-1", row["source_record_id"])
        self.assertEqual("span-1", row["span_id"])
        self.assertEqual("", row["operation_id"])
        self.assertEqual("", row["economic_operation_id"])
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
        self.assertEqual(1, batch["raw"])
        self.assertEqual(1, batch["accepted"])
        self.assertEqual(0, batch["duplicates"])
        self.assertEqual(0, batch["invalid"])
        self.assertEqual(0, batch["unsupported"])

    def test_reconciliation_accounts_for_every_mixed_row_with_locations(self):
        rows = [
            {"request_id": "r1", "model": "m", "response_cost": "1.00"},
            {"request_id": "r1", "model": "m", "response_cost": "1.00"},
            {"request_id": "r1", "model": "m", "response_cost": "2.00"},
            {"request_id": "bad-number", "response_cost": "NaN"},
            "not-an-object",
        ]
        locations = [{"line": index + 1} for index in range(len(rows))]
        batch = telemetry_adapter.normalize(
            rows, "litellm", locations=locations, strict=False)
        self.assertEqual(5, batch["raw"])
        self.assertEqual(1, batch["accepted"])
        self.assertEqual(1, batch["count"])
        self.assertEqual(1, len(batch["observations"]))
        self.assertEqual(1, batch["duplicates"])
        self.assertEqual(2, batch["invalid"])
        self.assertEqual(1, batch["unsupported"])
        self.assertEqual(batch["raw"], batch["accepted"] + batch["duplicates"]
                         + batch["invalid"] + batch["unsupported"])
        self.assertEqual(4, len(batch["rejects"]))
        by_code = {row["code"]: row for row in batch["rejects"]}
        self.assertEqual({"line": 2}, by_code["exact_duplicate"]["location"])
        self.assertEqual({"line": 3}, by_code["identity_conflict"]["location"])
        self.assertEqual({"line": 4}, by_code["invalid_numeric"]["location"])
        self.assertEqual({"line": 5}, by_code["unsupported_record"]["location"])
        self.assertEqual("duplicate", by_code["exact_duplicate"]["category"])
        self.assertEqual("invalid", by_code["identity_conflict"]["category"])
        self.assertEqual("unsupported", by_code["unsupported_record"]["category"])

    def test_strict_library_still_rejects_duplicates_conflicts_and_non_objects(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            telemetry_adapter.normalize([
                {"request_id": "r1", "response_cost": 1},
                {"request_id": "r1", "response_cost": 1},
            ], "litellm")
        with self.assertRaisesRegex(ValueError, "identity conflict"):
            telemetry_adapter.normalize([
                {"request_id": "r1", "response_cost": 1},
                {"request_id": "r1", "response_cost": 2},
            ], "litellm")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            telemetry_adapter.normalize(["not-an-object"], "litellm")

    def test_cli_returns_partial_acceptance_and_complete_jsonl_reconciliation(self):
        rows = [
            {"request_id": "r1", "response_cost": 0},
            {"request_id": "r1", "response_cost": 0},
            {"request_id": "r1", "response_cost": 3},
            {"request_id": "bad", "prompt_tokens": 1.5},
            ["not", "an", "object"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mixed.jsonl"
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = cli.main(["telemetry-import", "--file", str(path),
                                 "--source", "litellm", "--json"])
        self.assertEqual(0, code)
        payload = json.loads(output.getvalue())
        self.assertEqual((5, 1, 1, 2, 1), tuple(payload[key] for key in (
            "raw", "accepted", "duplicates", "invalid", "unsupported")))
        self.assertEqual([2, 3, 4, 5], [row["location"]["line"] for row in payload["rejects"]])

    def test_csv_and_nested_otel_rejects_have_source_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / "rows.csv"
            csv_path.write_text("request_id,response_cost\nok,1\nbad,NaN\n", encoding="utf-8")
            csv_batch = telemetry_adapter.load(csv_path, "litellm", strict=False)
            otel_path = root / "otel.json"
            otel_path.write_text(json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [{
                "spanId": "span-bad",
                "attributes": [{"key": "verovo.cost", "value": {"stringValue": "NaN"}}],
            }]}]}]}), encoding="utf-8")
            otel_batch = telemetry_adapter.load(otel_path, "otel", strict=False)
        self.assertEqual({"row": 3}, csv_batch["rejects"][0]["location"])
        self.assertEqual("/resourceSpans/0/scopeSpans/0/spans/0",
                         otel_batch["rejects"][0]["location"]["pointer"])
        self.assertEqual(1, otel_batch["invalid"])

    def test_cli_can_project_explicit_identity_mappings(self):
        mappings = {
            "requests": [{"id": "request-1", "source": "litellm", "request_id": "r1",
                          "attempt_id": "a1"}],
            "attempts": [{"attempt_id": "a1", "operation_id": "op1"}],
            "operations": [{"operation_id": "op1", "task_id": "task-1"}],
            "tasks": [{"task_id": "task-1"}],
            "period": {"start": "2026-12-01", "end": "2026-12-02"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "rows.jsonl"
            path.write_text('{"request_id":"r1","response_cost":1,"currency":"USD"}\n',
                            encoding="utf-8")
            mapping_path = root / "mappings.json"
            mapping_path.write_text(json.dumps(mappings), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = cli.main(["telemetry-import", "--file", str(path), "--source", "litellm",
                                 "--mappings", str(mapping_path), "--json"])
        self.assertEqual(0, code)
        payload = json.loads(output.getvalue())
        self.assertEqual(1, payload["batch"]["accepted"])
        self.assertEqual("associated", payload["associations"][0]["status"])
        self.assertEqual("1.00", payload["economics"][0]["result"]["totals"]["fully_loaded_cost"])

    def test_reconciliation_still_fails_closed_for_mixed_grain_and_unreadable_files(self):
        with self.assertRaisesRegex(ValueError, "grain"):
            telemetry_adapter.normalize([
                {"session": "s1", "date": "2026-12-01"},
                {"id": "event-1", "timestamp": "2026-12-01T00:00:00Z"},
            ], "ccusage", strict=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.jsonl"
            path.write_text('{"request_id":"ok"}\nnot-json\n', encoding="utf-8")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = cli.main(["telemetry-import", "--file", str(path),
                                 "--source", "litellm", "--json"])
        self.assertEqual(2, code)
        self.assertIn("error:", errors.getvalue())

    def test_truthy_scalar_otel_attributes_are_controlled_batch_errors(self):
        document = {"resourceSpans": [{"scopeSpans": [{"spans": [{
            "spanId": "span-1", "attributes": 1,
        }]}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "otel.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "attributes"):
                telemetry_adapter.load(path, "otel", strict=False)
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = cli.main(["telemetry-import", "--file", str(path),
                                 "--source", "otel", "--json"])
        self.assertEqual(2, code)
        self.assertIn("attributes", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())


class TelemetryGrainIdentityTest(unittest.TestCase):
    def test_span_request_and_day_are_candidates_not_economic_operations(self):
        span = telemetry_adapter.from_otel_span({
            "spanId": "span-1", "traceId": "trace-1",
            "attributes": [{"key": "gen_ai.request.model", "value": {"stringValue": "gpt"}}],
        })
        self.assertEqual("span-1", span["source_record_id"])
        self.assertEqual("span-1", span["span_id"])
        self.assertEqual("trace-1", span["trace_id"])
        self.assertEqual("", span["operation_id"])
        self.assertEqual("", span["economic_operation_id"])
        self.assertEqual("source_candidate", span["identity_kind"])
        self.assertEqual("candidate", span["identity_status"])

        request = telemetry_adapter.from_litellm({"request_id": "req-1"})
        self.assertEqual("req-1", request["source_record_id"])
        self.assertEqual("req-1", request["request_id"])
        self.assertEqual("", request["operation_id"])
        self.assertEqual("", request["economic_operation_id"])
        self.assertEqual("source_candidate", request["identity_kind"])

    def test_ccusage_day_identity_includes_account_and_model(self):
        row = telemetry_adapter.from_ccusage({
            "date": "2026-12-01", "account": "buyer@example.com",
            "model": "gpt-5", "inputTokens": 1, "outputTokens": 1,
        })
        self.assertIn("buyer@example.com", row["source_record_id"])
        self.assertIn("gpt-5", row["source_record_id"])
        self.assertIn("2026-12-01", row["source_record_id"])
        self.assertEqual("", row["operation_id"])
        self.assertEqual("", row["economic_operation_id"])
        self.assertEqual("source_candidate", row["identity_kind"])

    def test_ccusage_day_identity_slots_prevent_positional_collision(self):
        missing_account = telemetry_adapter.from_ccusage({
            "date": "2026-12-01", "model": "x", "inputTokens": 1, "outputTokens": 1,
        })
        missing_model = telemetry_adapter.from_ccusage({
            "date": "2026-12-01", "account": "x", "inputTokens": 1, "outputTokens": 1,
        })
        self.assertNotEqual(missing_account["source_record_id"], missing_model["source_record_id"])
        self.assertEqual("ccusage:-:x:2026-12-01", missing_account["source_record_id"])
        self.assertEqual("ccusage:x:-:2026-12-01", missing_model["source_record_id"])

    def test_dedup_uses_source_record_id_not_operation_id(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "req-dup", "model": "gpt-5", "prompt_tokens": 10},
            {"request_id": "req-dup", "model": "gpt-5", "prompt_tokens": 10},
            {"request_id": "req-dup", "model": "gpt-5", "prompt_tokens": 99},
        ], "litellm", strict=False)
        self.assertEqual(1, batch["accepted"])
        self.assertEqual(1, batch["duplicates"])
        self.assertEqual(1, batch["invalid"])
        self.assertEqual("", batch["observations"][0]["operation_id"])

    def test_economic_operation_must_be_explicit(self):
        row = telemetry_adapter._row(
            "manual", source_record_id="raw-1", economic_operation_id="op-1")
        self.assertEqual("op-1", row["economic_operation_id"])
        self.assertEqual("op-1", row["operation_id"])
        self.assertEqual("identified", row["identity_status"])
        self.assertEqual("economic_operation", row["identity_kind"])


if __name__ == "__main__":
    unittest.main()
