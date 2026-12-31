"""Comprehensive tests for VER-01: OVO family task economics, telemetry adapter fixes,
verovo_telemetry wrapper, and MCP integration.
"""
from __future__ import annotations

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

from verovo_healthcheck import (
    family_economics,
    mcp_server,
    telemetry_adapter,
    verovo_telemetry,
)


def _cap_event(product="growovo", task_id="task-g1", run_id="run-g1",
               trace_id=None, event_id="ev-1", event_type="capability.completed",
               capability_id="GROW-C12", retry_count=0, status="completed"):
    return {
        "schema": "ovo.capability-usage/2",
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": "2026-12-14T10:00:00Z",
        "observed_at": "2026-12-14T10:00:01Z",
        "product": {"name": product, "version": "1.18.1"},
        "capability_id": capability_id,
        "scenario_id": "S-01",
        "identity": {
            "installation_ref": "ir_" + "a" * 32,
            "session_id": "ses-1",
            "invocation_id": "inv-1",
            "task_id": task_id,
            "run_id": run_id,
            "trace_id": trace_id or ("a" * 32),
            "span_id": "b" * 16,
            "parent_span_id": None,
        },
        "runtime": {"entrypoint": "mcp", "transport": "stdio", "host": "codex",
                    "host_version": "unknown", "os": "macOS", "architecture": "arm64"},
        "execution": {"status": status, "duration_ms": 120, "retry_count": retry_count,
                      "fallback_code": None, "error_code": None},
        "collection": {"source_instance_id": "si-1", "source_sequence": 1,
                       "sequence_epoch": "2026-12", "dropped_since_last_report": 0},
        "consent": {"grant_ref": "c-1", "scope": "usage", "policy_version": "1"},
    }


def _exec_usage(product="vidovo", task_id="task-v1", run_id="run-v1",
                usage_id="u-vid-1", capability_id="media.highlight-render",
                provider_ref="local-renderer", attempts=1, retries=0, failures=0,
                acceptance_state="accepted", wall_seconds=30.0,
                tokens_in=1200, tokens_out=300):
    return {
        "schema": "ovo.execution-usage/1",
        "usage_id": usage_id,
        "task_id": task_id,
        "run_id": run_id,
        "step_id": "step-1",
        "product": product,
        "occurred_at": "2026-12-14T10:05:00Z",
        "provider": {"provider_ref": provider_ref, "provider_version": "1.0",
                     "capability_id": capability_id},
        "resources": {"wall_seconds": wall_seconds, "tokens_in": tokens_in,
                      "tokens_out": tokens_out},
        "attempts": {"count": attempts, "retries": retries, "failures": failures},
        "outcome": {"status": "succeeded" if failures == 0 else "failed",
                    "acceptance_state": acceptance_state},
        "cost_refs": [],
        "evidence_refs": [],
    }


class TelemetryAdapterSingleObjectAndBridgeTests(unittest.TestCase):
    def test_single_json_object_files_load_cleanly_for_all_ovo_sources(self):
        samples = {
            "ovo-capability-usage": _cap_event(),
            "ovo-result-receipt": {
                "schema": "ovo.result-receipt/1", "receipt_id": "rcpt-1",
                "task_id": "task-g1", "run_id": "run-g1", "subject_id": "sub-1",
                "origin_product": "growovo", "origin_version": "1.18.1",
                "occurred_at": "2026-12-14T10:00:00Z", "observed_at": "2026-12-14T10:01:00Z",
                "assertion": "delivered", "qualification": "L2",
                "verification_state": "observed", "human_review": "approved",
            },
            "ovo-acceptance-record": {
                "schema": "ovo.acceptance-record/1", "acceptance_id": "acc-1",
                "contract_id": "ctr-1", "trace_id": "a" * 32, "deliverable_id": "del-1",
                "criterion": "quality", "verdict": "PASS", "checked_by": "qa",
                "checked_at": "2026-12-14T10:02:00Z",
            },
            "ovo-execution-usage": _exec_usage(),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for source, doc in samples.items():
                path = root / ("%s.json" % source)
                path.write_text(json.dumps(doc), encoding="utf-8")
                batch = telemetry_adapter.load(path, source)
                self.assertEqual(1, batch["count"], source)
                obs = batch["observations"][0]
                self.assertEqual(source, obs["source"])
                self.assertFalse(obs["provenance"]["financialized"])
                self.assertFalse(obs["provenance"]["buyer_acceptance_verified"])

    def test_ovo_execution_usage_preserves_quantities_attempts_and_non_financialized(self):
        rec = _exec_usage(attempts=4, retries=3, failures=2, acceptance_state="pending")
        obs = telemetry_adapter.from_ovo_execution_usage(rec)
        self.assertEqual("ovo-execution-usage", obs["source"])
        self.assertEqual("execution_usage", obs["grain"])
        self.assertEqual("u-vid-1", obs["source_record_id"])
        self.assertEqual("", obs["operation_id"])
        self.assertTrue(obs["unknown_cost"])
        self.assertIsNone(obs["cost"])
        self.assertFalse(obs["provenance"]["financialized"])
        self.assertFalse(obs["provenance"]["buyer_acceptance_verified"])
        self.assertEqual(3, obs["retry_count"])
        self.assertEqual({"count": 4, "retries": 3, "failures": 2}, obs["attempts"])
        self.assertEqual(1200, obs["input_tokens"])
        self.assertEqual(300, obs["output_tokens"])

        # Container {"records": [...]} also loads via telemetry_adapter.load
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage-container.json"
            path.write_text(json.dumps({"records": [rec]}), encoding="utf-8")
            batch = telemetry_adapter.load(path, "ovo-execution-usage")
        self.assertEqual(1, batch["count"])

        # Invalid execution-usage record rejected cleanly under strict=False
        bad_batch = telemetry_adapter.normalize(
            [{"schema": "ovo.execution-usage/1", "usage_id": "bad"}],
            "ovo-execution-usage", strict=False)
        self.assertEqual(0, bad_batch["accepted"])
        self.assertEqual(1, bad_batch["invalid"])


class VerovoTelemetryWrapperTests(unittest.TestCase):
    def test_wrapper_exposes_expected_surface_and_is_fail_soft(self):
        self.assertTrue(verovo_telemetry.version())
        self.assertTrue(verovo_telemetry.new_attempt_id().startswith("att_"))
        with verovo_telemetry.bind(task_id="t-1", run_id="r-1", capability_id="VER-C01"):
            with verovo_telemetry.attempt() as att_id:
                self.assertTrue(att_id is None or str(att_id).startswith("att_"))
            with verovo_telemetry.span("test.op", emit=False):
                pass
        res = verovo_telemetry.emit("capability.completed", status="completed")
        self.assertIsInstance(res, dict)
        flushed = verovo_telemetry.flush(timeout=0.05)
        self.assertIsInstance(flushed, dict)


class FamilyEconomicsAggregationTests(unittest.TestCase):
    def _build_all_five_products_records(self):
        return [
            # 1. Askovo: eval-run + task-result (human effort) + acceptance PASS + model cost
            {
                "schema": "ovo.eval-run/1", "product": {"name": "askovo"},
                "run_id": "run-ask-1", "experiment_id": "exp-1", "case_id": "task-ask-1",
                "run_status": "COMPLETED", "started_at": "2026-12-14T08:00:00Z",
                "metrics": {"total_cost": "1.20", "cost_currency": "USD",
                            "input_tokens": 5000, "output_tokens": 1200,
                            "human_minutes": 10,
                            "human_effort_minutes": {"supervision": 2, "confirmation": 3,
                                                     "rework": 1, "acceptance": 4}},
                "host": {"model": "claude-sonnet-4-5"},
            },
            {
                "schema": "ovo.acceptance-record/1", "acceptance_id": "acc-ask-1",
                "contract_id": "c-ask", "trace_id": "t" * 32, "deliverable_id": "d-ask",
                "criterion": "evidence", "verdict": "PASS", "checked_by": "qa",
                "checked_at": "2026-12-14T08:30:00Z",
            },
            _cap_event(product="askovo", task_id="task-ask-1", run_id="run-ask-1",
                       trace_id="t" * 32, event_id="ev-ask-1", capability_id="ASK-C01"),

            # 2. Growovo: capability-usage with retry + result-receipt approved + cost
            _cap_event(product="growovo", task_id="task-grow-1", run_id="run-grow-1",
                       trace_id="g" * 32, event_id="ev-grow-1", capability_id="GROW-C12",
                       retry_count=1),
            {
                "schema": "ovo.result-receipt/1", "receipt_id": "rcpt-grow-1",
                "task_id": "task-grow-1", "run_id": "run-grow-1", "subject_id": "lead-1",
                "origin_product": "growovo", "origin_version": "1.18.1",
                "occurred_at": "2026-12-14T09:00:00Z", "observed_at": "2026-12-14T09:05:00Z",
                "assertion": "meeting_booked", "qualification": "L2",
                "verification_state": "observed", "human_review": "approved",
            },
            {"request_id": "req-grow-1", "model": "gpt-5", "prompt_tokens": 2000,
             "completion_tokens": 500, "response_cost": "0.80", "currency": "USD"},
            # normalized telemetry obs explicitly bound to task-grow-1:
            telemetry_adapter._row("litellm", source_record_id="req-grow-bound",
                                   task_id="task-grow-1", run_id="run-grow-1",
                                   model="gpt-5", input_tokens=2000, output_tokens=500,
                                   cost="0.80", currency="USD", grain="request"),

            # 3. Verovo: task-result with human effort + execution-usage accepted + cost
            {
                "schema": "ovo.task-result/1", "product": "verovo", "task_id": "task-ver-1",
                "status": "completed",
                "human_effort_minutes": {"supervision": 1, "confirmation": 2,
                                         "rework": 0, "acceptance": 2},
            },
            _exec_usage(product="verovo", task_id="task-ver-1", run_id="run-ver-1",
                        usage_id="u-ver-1", capability_id="VER-CLOSE",
                        provider_ref="gpt-5-mini", attempts=1, retries=0, failures=0,
                        acceptance_state="accepted"),
            telemetry_adapter._row("litellm", source_record_id="req-ver-1",
                                   task_id="task-ver-1", model="gpt-5-mini",
                                   cost="0.40", currency="USD", grain="request"),

            # 4. Folovo: execution-usage accepted + cost
            _exec_usage(product="folovo", task_id="task-fol-1", run_id="run-fol-1",
                        usage_id="u-fol-1", capability_id="FOL-BRIEF",
                        provider_ref="gemini-2.5-pro", attempts=2, retries=1, failures=0,
                        acceptance_state="accepted"),
            telemetry_adapter._row("litellm", source_record_id="req-fol-1",
                                   task_id="task-fol-1", model="gemini-2.5-pro",
                                   cost="0.60", currency="USD", grain="request"),

            # 5. Vidovo: high-retry zero-acceptance loop + cost spike!
            _exec_usage(product="vidovo", task_id="task-vid-spike", run_id="run-vid-1",
                        usage_id="u-vid-spike", capability_id="media.highlight-render",
                        provider_ref="gpu-renderer", attempts=5, retries=4, failures=4,
                        acceptance_state="pending", wall_seconds=180.0),
            telemetry_adapter._row("litellm", source_record_id="req-vid-spike",
                                   task_id="task-vid-spike", model="vlm-heavy",
                                   cost="8.50", currency="USD", grain="request"),
        ]

    def test_all_five_products_aggregation_grain_separation_and_anomalies(self):
        records = self._build_all_five_products_records()
        verified = [
            {"product": "verovo", "amount_usd": "10.00", "currency": "USD",
             "invoice_ref": "inv-ver-2026-12", "financialized": True,
             "verification_status": "verified", "buyer_ledger_ref": "bl-ver-2026-12",
             "verified_by": "buyer-audit"},
            {"product": "askovo", "amount_usd": "5.00", "currency": "USD",
             "invoice_ref": "inv-ask-2026-12", "financialized": True,
             "verification_status": "verified", "buyer_ledger_ref": "bl-ask-2026-12",
             "verified_by": "buyer-audit"},
            # Non-financialized row MUST be ignored by verified_spend_usd
            {"product": "growovo", "amount_usd": "999.00", "currency": "USD",
             "invoice_ref": "fake", "financialized": False},
        ]
        report = family_economics.analyze_family_economics(
            records, verified_invoices=verified, cost_spike_usd=5.0)

        self.assertEqual("verovo.family-task-economics/1", report["schema"])
        self.assertFalse(report["grain_discipline"]["telemetry_financialized"])
        self.assertTrue(report["grain_discipline"]["verified_invoices_separate"])
        self.assertFalse(report["grain_discipline"]["buyer_acceptance_verified"])

        # All 5 products populated
        for prod in ("askovo", "growovo", "verovo", "folovo", "vidovo"):
            self.assertEqual(1, report["products"][prod]["total_tasks"], prod)
            self.assertFalse(report["products"][prod]["buyer_acceptance_verified"])

        # Acceptance counts (Askovo via trace_id link, Growovo via receipt, Verovo & Folovo via execution-usage; Vidovo pending)
        self.assertEqual(1, report["products"]["askovo"]["accepted_tasks"])
        self.assertEqual(1, report["products"]["growovo"]["accepted_tasks"])
        self.assertEqual(1, report["products"]["verovo"]["accepted_tasks"])
        self.assertEqual(1, report["products"]["folovo"]["accepted_tasks"])
        self.assertEqual(0, report["products"]["vidovo"]["accepted_tasks"])
        self.assertEqual(4, report["family"]["accepted_tasks"])
        self.assertEqual(0, report["family"]["buyer_verified_tasks"])

        # Strict spend separation
        self.assertAlmostEqual(1.20, report["products"]["askovo"]["estimated_spend_usd"])
        self.assertAlmostEqual(5.00, report["products"]["askovo"]["verified_spend_usd"])
        self.assertAlmostEqual(0.40, report["products"]["verovo"]["estimated_spend_usd"])
        self.assertAlmostEqual(10.00, report["products"]["verovo"]["verified_spend_usd"])
        self.assertAlmostEqual(0.00, report["products"]["growovo"]["verified_spend_usd"])
        self.assertAlmostEqual(15.00, report["family"]["verified_spend_usd"])
        # Total estimated: askovo 1.20 + growovo 0.80 + verovo 0.40 + folovo 0.60 + vidovo 8.50 + unattributed 0.80 = 12.30
        self.assertAlmostEqual(12.30, report["family"]["estimated_spend_usd"])

        # CPAO estimated: Askovo 1.20/1=1.20; Vidovo 0 accepted -> None
        self.assertAlmostEqual(1.20, report["products"]["askovo"]["cpao_estimated"])
        self.assertIsNone(report["products"]["vidovo"]["cpao_estimated"])
        self.assertAlmostEqual(12.30 / 4, report["family"]["cpao_estimated"], places=3)

        # Retry waste (5 attempts from execution-usage + 1 from litellm = 6 attempts, 4 retries) & human effort
        self.assertAlmostEqual(4 / 6, report["products"]["vidovo"]["retry_waste_ratio"], places=4)
        self.assertAlmostEqual(10.0, report["products"]["askovo"]["human_minutes_total"])
        self.assertAlmostEqual(5.0, report["products"]["verovo"]["human_minutes_total"])
        self.assertAlmostEqual(15.0, report["family"]["human_minutes_total"])
        self.assertTrue(len(report["family"]["tool_value_breakdown"]) >= 5)

        # Anomalies: cost_spike, high_retry_zero_acceptance_loop, unattributed_spend
        codes = {a["code"] for a in report["anomalies"]}
        self.assertIn("cost_spike", codes)
        self.assertIn("high_retry_zero_acceptance_loop", codes)
        self.assertIn("unattributed_spend", codes)

    def test_resovo_usage_is_attributed_to_the_sixth_product(self):
        record = _exec_usage(
            product="resovo", task_id="task-res-1", run_id="run-res-1",
            usage_id="u-res-1", capability_id="RES-ADVANCE", provider_ref="model-a",
        )
        report = family_economics.analyze_family_economics([record])
        self.assertEqual(1, report["products"]["resovo"]["total_tasks"])
        self.assertEqual(0, report["unattributed"]["total_tasks"])

    def test_fix01_cross_source_deduplication_and_summary_detail_suppression(self):
        # Same economic operation reported across 3 systems: execution-usage, telemetry, and task-result!
        op_id = "econ-op-call-001"
        exec_rec = _exec_usage(
            product="askovo", task_id="task-dedup-1", run_id="run-dedup-1",
            usage_id="u-dedup-1", attempts=2, retries=1, failures=0,
            tokens_in=1000, tokens_out=250, acceptance_state="accepted",
        )
        exec_rec["economic_operation_id"] = op_id
        exec_rec["cost_usd"] = "0.50"

        tel_rec = telemetry_adapter._row(
            "litellm", source_record_id="req-dedup-1",
            economic_operation_id=op_id, task_id="task-dedup-1", run_id="run-dedup-1",
            model="gpt-5", input_tokens=1000, output_tokens=250,
            cost="0.50", currency="USD", grain="request",
        )
        task_res = {
            "schema": "ovo.task-result/1", "product": "askovo", "task_id": "task-dedup-1",
            "status": "completed", "economic_operation_id": op_id,
            "cost_usd": "0.50",
            "human_effort_minutes": {"supervision": 1, "confirmation": 1, "rework": 0, "acceptance": 1},
        }
        # Plus a separate task-level summary without op_id on the same task_id carrying task cost $0.50
        task_summary_overlap = {
            "schema": "ovo.task-result/1", "product": "askovo", "task_id": "task-dedup-1",
            "status": "completed", "cost_usd": "0.50",
        }
        report = family_economics.analyze_family_economics(
            [exec_rec, tel_rec, task_res, task_summary_overlap]
        )
        # Cost MUST be $0.50 (NOT $1.50 or $2.00!)
        self.assertAlmostEqual(0.50, report["products"]["askovo"]["estimated_spend_usd"])
        self.assertAlmostEqual(0.50, report["family"]["estimated_spend_usd"])
        # Tokens & attempts & human minutes MUST NOT be double-counted
        self.assertEqual(1000, report["products"]["askovo"]["input_tokens"])
        self.assertEqual(250, report["products"]["askovo"]["output_tokens"])
        self.assertEqual(2, report["products"]["askovo"]["total_attempts"])
        self.assertEqual(1, report["products"]["askovo"]["total_retries"])
        self.assertAlmostEqual(3.0, report["products"]["askovo"]["human_minutes_total"])
        self.assertEqual(2, report["deduplication"]["duplicate_observations_merged"])
        self.assertEqual(1, report["deduplication"]["summary_detail_overlaps_suppressed"])

        # Conflicting cost on same economic_operation_id records attribution_conflict instead of summing
        conflict_tel = telemetry_adapter._row(
            "otel", source_record_id="span-conflict-1",
            economic_operation_id="econ-op-conflict", task_id="task-conf-1",
            cost="0.60", currency="USD", grain="span",
        )
        conflict_litellm = telemetry_adapter._row(
            "litellm", source_record_id="req-conflict-1",
            economic_operation_id="econ-op-conflict", task_id="task-conf-1",
            cost="0.45", currency="USD", grain="request",
        )
        rep_conf = family_economics.analyze_family_economics([conflict_tel, conflict_litellm])
        self.assertAlmostEqual(0.60, rep_conf["family"]["estimated_spend_usd"])
        self.assertTrue(
            any(c["code"] == "cost_revision_conflict" for c in rep_conf["deduplication"]["attribution_conflicts"])
        )

    def test_fix02_strict_five_bucket_financial_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Plain JSON with amount+currency and NO verification proof -> CLAIMED, NEVER verified!
            plain_json = root / "plain-invoice.json"
            plain_json.write_text(json.dumps({
                "product": "growovo", "amount": "120.00", "currency": "USD", "invoice_ref": "vendor-inv-1",
            }), encoding="utf-8")
            # 2. verovo.close-report/1 with invoice_total (claimed), verified_amount, disputed_amount, paid_amount
            close_report = root / "close-report.json"
            close_report.write_text(json.dumps({
                "schema": "verovo.close-report/1",
                "job_id": "close-2026-12",
                "scope": {"product": "verovo"},
                "verification_status": "reconciled",
                "payment_ref": "wire-20261215-01",
                "amounts": {
                    "currency": "USD",
                    "invoice_total": "100.00",
                    "verified_amount": "85.00",
                    "disputed_amount": "15.00",
                    "paid_amount": "80.00",
                },
            }), encoding="utf-8")

            loaded = family_economics.load_verified_invoices([plain_json, close_report])
            report = family_economics.analyze_family_economics([], verified_invoices=loaded)

            # Plain JSON goes strictly to claimed_spend_usd, NOT verified_spend_usd
            self.assertAlmostEqual(120.00, report["products"]["growovo"]["claimed_spend_usd"])
            self.assertAlmostEqual(0.00, report["products"]["growovo"]["verified_spend_usd"])

            # close-report/1 separates invoice_total (claimed=100), verified=85, disputed=15, paid=80
            v_prod = report["products"]["verovo"]
            self.assertAlmostEqual(100.00, v_prod["claimed_spend_usd"])
            self.assertAlmostEqual(85.00, v_prod["verified_spend_usd"])
            self.assertAlmostEqual(15.00, v_prod["disputed_spend_usd"])
            self.assertAlmostEqual(80.00, v_prod["paid_spend_usd"])

            fam = report["family"]
            self.assertAlmostEqual(220.00, fam["claimed_spend_usd"])
            self.assertAlmostEqual(85.00, fam["verified_spend_usd"])
            self.assertAlmostEqual(15.00, fam["disputed_spend_usd"])
            self.assertAlmostEqual(80.00, fam["paid_spend_usd"])

    def test_local_runtime_probe_and_standalone_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codex_file = root / "rollout-2026-12-14T10-00-00-11111111-1111-1111-1111-111111111111.jsonl"
            codex_file.write_text("\n".join([
                json.dumps({"timestamp": "2026-12-14T10:00:00Z", "type": "session_meta",
                            "payload": {"id": "ses-local-1", "cwd": "/tmp/demo", "model": "gpt-5"}}),
                json.dumps({"timestamp": "2026-12-14T10:00:01Z", "type": "event_msg",
                            "payload": {"type": "token_count", "info": {"total_token_usage": {
                                "input_tokens": 1000, "output_tokens": 250, "total_tokens": 1250}}}}),
            ]) + "\n", encoding="utf-8")

            probe = family_economics.probe_local_runtime(explicit_dir=str(root))
            self.assertFalse(probe["financialized"])
            self.assertEqual(1, probe["totals"]["files_parsed"])
            self.assertEqual(1000, probe["totals"]["input_tokens"])
            self.assertEqual(250, probe["totals"]["output_tokens"])
            # Must not leak raw paths
            self.assertNotIn(str(root), json.dumps(probe))

            # CLI run
            usage_path = root / "usage.json"
            usage_path.write_text(json.dumps(_exec_usage()), encoding="utf-8")
            out_path = root / "out.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = family_economics.main([
                    "--input", str(usage_path),
                    "--local-runtime", "--local-dir", str(root),
                    "--out", str(out_path),
                ])
            self.assertEqual(0, rc)
            cli_payload = json.loads(stdout.getvalue())
            self.assertEqual("verovo.family-task-economics/1", cli_payload["schema"])
            self.assertTrue(out_path.is_file())
            self.assertEqual(1, cli_payload["products"]["vidovo"]["accepted_tasks"])
            self.assertIsNone(cli_payload["products"]["vidovo"]["cpao_estimated"])


class McpServerVer01IntegrationTests(unittest.TestCase):
    def test_mcp_tool_budget_and_telemetry_sources_and_economics_actions(self):
        self.assertEqual(8, len(mcp_server.TOOLS))
        tel_tool = next(t for t in mcp_server.TOOLS if t["name"] == "verovo_telemetry_import")
        expected_sources = [
            "otel", "litellm", "ccusage", "ovo-eval", "ovo-task-result",
            "ovo-capability-usage", "ovo-result-receipt",
            "ovo-acceptance-record", "ovo-execution-usage",
            "openai", "anthropic", "langfuse", "bedrock",
        ]
        self.assertEqual(expected_sources, tel_tool["inputSchema"]["properties"]["source"]["enum"])

        ops_tool = next(t for t in mcp_server.TOOLS if t["name"] == "verovo_economics_ops")
        actions = ops_tool["inputSchema"]["properties"]["action"]["enum"]
        self.assertIn("family_economics", actions)
        self.assertIn("cycle_reuse", actions)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ufile = root / "exec.json"
            ufile.write_text(json.dumps(_exec_usage()), encoding="utf-8")
            res = mcp_server.call_tool("verovo_telemetry_import", {
                "file": str(ufile), "source": "ovo-execution-usage"})
            self.assertFalse(res.get("isError", False))
            imported = json.loads(res["content"][0]["text"])
            self.assertEqual(1, imported["count"])

            fam_res = mcp_server.call_tool("verovo_economics_ops", {
                "action": "family_economics", "files": [str(ufile)]})
            self.assertFalse(fam_res.get("isError", False))
            fam_doc = json.loads(fam_res["content"][0]["text"])
            self.assertEqual("verovo.family-task-economics/1", fam_doc["schema"])

            pre_res = mcp_server.call_tool("verovo_economics_ops", {
                "action": "cycle_reuse", "subaction": "presets"})
            self.assertFalse(pre_res.get("isError", False))
            pre_doc = json.loads(pre_res["content"][0]["text"])
            self.assertIn("openrouter/usage_csv", pre_doc)
            self.assertIn("vertex_gcp/billing_csv", pre_doc)
            self.assertIn("local_runtime/codex_claude", pre_doc)


if __name__ == "__main__":
    unittest.main()
