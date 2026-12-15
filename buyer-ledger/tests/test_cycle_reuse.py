"""Comprehensive tests for VER-02: Cycle 1 -> Close -> Carry Forward -> Cycle 2 ->
Period Compare, expired rate-window & hash-drift invalidation, and extended presets.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HEALTHCHECK_ROOT = REPO_ROOT / "healthcheck"
if str(HEALTHCHECK_ROOT) not in sys.path:
    sys.path.insert(0, str(HEALTHCHECK_ROOT))

from buyer_ledger import (
    close_report,
    close_revision,
    cycle_reuse,
    ingest,
    parsing,
)
from buyer_ledger.close import confirm_mapping, init_case, ingest as close_ingest
from buyer_ledger.store import LedgerStore

BILLS_HEADER = (
    "Charge Reference,Total Amount,Currency,Quantity,Unit Price,Rate Plan,Task,"
    "Service Date,Adjustment Type,Adjustment State\n"
)


def _rules(*, unit_price="0.020", valid_from="2026-10-01", valid_to="2026-12-31", version="2026-Q4"):
    return {
        "schema_version": "1.0",
        "rules": [
            {"rule_id": "intake-bills", "kind": "intake", "format": "bills-csv",
             "version": "1", "confirmed_by": "Finance",
             "confirmed_at": "2026-10-01T00:00:00Z", "source_ref": "rules#intake-bills"},
            {"rule_id": "intake-usage", "kind": "intake", "format": "usage-jsonl",
             "version": "1", "confirmed_by": "Finance",
             "confirmed_at": "2026-10-01T00:00:00Z", "source_ref": "rules#intake-usage"},
            {"rule_id": "api-request", "kind": "pricing", "method": "per_unit",
             "unit_price": unit_price, "currency": "USD", "unit": "request",
             "version": version, "valid_from": valid_from, "valid_to": valid_to,
             "confirmed_by": "Procurement", "confirmed_at": "2026-10-01T00:00:00Z",
             "source_ref": "rules#api-request"},
        ],
    }


def _make_job(job_id, period_from, period_to, *, currency="USD", rule_map="contract-rules.json"):
    return {
        "schema": "verovo.period-job/1",
        "job_id": job_id,
        "buyer": "buyer-1",
        "vendor": "vendor-1",
        "account": "acct-1",
        "buyer_signers": ["buyer-1", "controller"],
        "period": {"from": period_from, "to": period_to, "to_exclusive": True, "timezone": "UTC"},
        "currency": currency,
        "sources": [
            {"role": "bills", "path": "bill-export.csv", "control_domain": "vendor"},
            {"role": "usage", "path": "usage-export.jsonl", "control_domain": "buyer"},
        ],
        "rule_map": rule_map,
        "task_economics_requested": False,
        "approved_by": None,
    }


class CycleReuseEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def _run_closed_cycle(self, name, *, job_id, start, end, bills_rows, usage_rows,
                          rules, currency="USD", sign=True, allocation_policy=None):
        bundle = self.root / ("bundle-" + name)
        bundle.mkdir(parents=True, exist_ok=True)
        case_dir = self.root / ("case-" + name)
        (bundle / "period-job.json").write_text(
            json.dumps(_make_job(job_id, start, end, currency=currency), indent=2) + "\n",
            encoding="utf-8")
        (bundle / "bill-export.csv").write_text(BILLS_HEADER + bills_rows, encoding="utf-8")
        (bundle / "usage-export.jsonl").write_text(usage_rows, encoding="utf-8")
        (bundle / "contract-rules.json").write_text(
            json.dumps(rules, indent=2) + "\n", encoding="utf-8")
        init_case(case_dir, job_path=bundle / "period-job.json")
        close_ingest(case_dir, bundle=bundle)
        confirm_mapping(case_dir, reviewer="controller")
        close_report.calculate(case_dir)
        close_report.build_report(case_dir)
        close_report.record_review(case_dir, reviewer="controller", approved_scope="full_period")
        if sign:
            close_revision.signoff(case_dir, revision_id="r1", reviewer="controller",
                                   approved_scope="full_period", note="Cycle signed")
        if allocation_policy is not None:
            (case_dir / "allocation-policy.json").write_text(
                json.dumps(allocation_policy, indent=2) + "\n", encoding="utf-8")
        return bundle, case_dir

    def test_full_cycle1_close_carry_forward_cycle2_and_period_compare(self):
        rules_q4 = _rules(unit_price="0.020", valid_from="2026-10-01", valid_to="2026-12-31")
        alloc_policy = {
            "schema": "verovo.allocation-policy/1",
            "policy_id": "alloc-q4", "policy_version": "1.0", "state": "approved",
            "window": {"from": "2026-10-01", "to": "2027-01-01", "to_exclusive": True},
        }
        # Cycle 1 (Oct): 1000 requests @ $0.02 = $20.00, clean match
        _, case1 = self._run_closed_cycle(
            "oct", job_id="close-2026-10", start="2026-10-01", end="2026-11-01",
            bills_rows="ch-1,20.00,USD,1000,0.020,api-request,task-1,2026-10-15,,\n",
            usage_rows='{"record id":"u1","run":"r1","charge reference":"ch-1","total cost":"20.00","currency":"USD","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=rules_q4, allocation_policy=alloc_policy,
        )

        # Carry forward Cycle 1 -> Cycle 2 (Nov)
        case2 = self.root / "case-nov"
        manifest = cycle_reuse.carry_forward_period(
            case1, "close-2026-11", case2,
            effective_start="2026-11-01", effective_end="2026-12-01",
        )
        self.assertEqual("verovo.cycle-reuse/1", manifest["schema"])
        self.assertEqual("reused_valid", manifest["reuse_status"])
        self.assertEqual([], manifest["reconfirmation_reasons"])
        self.assertEqual([], manifest["invalidated_items"])
        self.assertTrue(manifest["period_job_written"])
        self.assertTrue(manifest["prior_provenance"]["prior_job_sha256"].startswith("sha256:"))
        self.assertTrue(manifest["prior_provenance"]["prior_mapping_confirmed_sha256"].startswith("sha256:"))
        self.assertTrue(manifest["prior_provenance"]["prior_report_sha256"].startswith("sha256:"))
        self.assertTrue(manifest["prior_provenance"]["prior_signoff_sha256"].startswith("sha256:"))
        self.assertEqual("alloc-q4", manifest["allocation_policy"]["policy_id"])
        self.assertTrue((case2 / "period-job.json").is_file())
        self.assertTrue((case2 / "cycle-reuse-manifest.json").is_file())

        # Now actually execute Cycle 2 using the carried-forward period-job.json!
        # Nov has higher spend ($35.00 vs $20.00) and a disputed price discrepancy ($35 billed vs $30 usage)
        bundle2 = self.root / "bundle-nov"
        bundle2.mkdir()
        (bundle2 / "bill-export.csv").write_text(
            BILLS_HEADER + "ch-2,35.00,USD,1500,0.023333,api-request,task-2,2026-11-12,,\n",
            encoding="utf-8")
        (bundle2 / "usage-export.jsonl").write_text(
            '{"record id":"u2","run":"r2","charge reference":"ch-2","total cost":"30.00","currency":"USD","quantity":"1500","unit":"request","rate plan":"api-request","financialized":true}\n',
            encoding="utf-8")
        (bundle2 / "contract-rules.json").write_text(
            json.dumps(rules_q4, indent=2) + "\n", encoding="utf-8")
        close_ingest(case2, bundle=bundle2)
        confirm_mapping(case2, reviewer="controller")
        close_report.calculate(case2)
        close_report.build_report(case2)

        # Period-over-Period comparison directly on buyer-ledger PeriodCases
        cmp = cycle_reuse.compare_period_cases(case1, case2)
        self.assertEqual("verovo.period-case-compare/1", cmp["schema"])
        self.assertTrue(cmp["spend"]["currency_compatible"])
        self.assertEqual("20.00", cmp["spend"]["fields"]["invoice_total"]["prior"])
        self.assertEqual("35.00", cmp["spend"]["fields"]["invoice_total"]["current"])
        self.assertEqual("15.00", cmp["spend"]["fields"]["invoice_total"]["delta"])
        self.assertEqual(75.0, cmp["spend"]["fields"]["invoice_total"]["pct_change"])
        self.assertEqual(0, cmp["disputed_items"]["prior_count"])
        self.assertGreater(cmp["disputed_items"]["current_count"], 0)
        self.assertGreater(len(cmp["disputed_items"]["new_items"]), 0)
        self.assertFalse(cmp["drift"]["mapping_changed"])
        self.assertFalse(cmp["drift"]["rule_map_hash_changed"])
        self.assertIn("request", cmp["unit_cost_deltas"]["by_unit"])
        self.assertEqual("0.020000", cmp["unit_cost_deltas"]["by_unit"]["request"]["prior_unit_cost"])

    def test_expired_rate_window_and_changed_hash_and_force_reconfirm_invalidation(self):
        # Cycle 1 rules ONLY valid for October (2026-10-01..2026-10-31)
        oct_only_rules = _rules(unit_price="0.020", valid_from="2026-10-01", valid_to="2026-10-31", version="2026-10")
        bundle1, case1 = self._run_closed_cycle(
            "oct-exp", job_id="close-2026-10-exp", start="2026-10-01", end="2026-11-01",
            bills_rows="ch-1,20.00,USD,1000,0.020,api-request,task-1,2026-10-15,,\n",
            usage_rows='{"record id":"u1","run":"r1","charge reference":"ch-1","total cost":"20.00","currency":"USD","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=oct_only_rules,
        )

        # Carrying forward into November MUST detect expired pricing rule and require reconfirmation
        case_nov_exp = self.root / "case-nov-exp"
        manifest_exp = cycle_reuse.carry_forward_period(
            case1, "close-2026-11-exp", case_nov_exp,
            effective_start="2026-11-01", effective_end="2026-12-01",
        )
        self.assertEqual("requires_reconfirmation", manifest_exp["reuse_status"])
        self.assertTrue(manifest_exp["rate_card"]["window_expired"])
        self.assertEqual(1, len(manifest_exp["rate_card"]["expired_rules"]))
        self.assertTrue(manifest_exp["inherited_mapping"]["requires_fresh_human_confirmation"])
        self.assertIn("expired_pricing_rule", {i["kind"] for i in manifest_exp["invalidated_items"]})

        # Updated rate card with valid November dates STILL triggers requires_reconfirmation because SHA-256 changed!
        new_rules_path = self.root / "updated-rules.json"
        new_rules_path.write_text(json.dumps(
            _rules(unit_price="0.025", valid_from="2026-10-01", valid_to="2026-12-31", version="2026-11"),
            indent=2) + "\n", encoding="utf-8")
        case_nov_hash = self.root / "case-nov-hash"
        manifest_hash = cycle_reuse.carry_forward_period(
            case1, "close-2026-11-hash", case_nov_hash,
            effective_start="2026-11-01", effective_end="2026-12-01",
            new_rule_map_path=new_rules_path,
        )
        self.assertEqual("requires_reconfirmation", manifest_hash["reuse_status"])
        self.assertTrue(manifest_hash["rate_card"]["hash_changed"])
        self.assertFalse(manifest_hash["rate_card"]["window_expired"])
        self.assertIn("rate_card_hash_changed", {i["kind"] for i in manifest_hash["invalidated_items"]})

        # force_reconfirm=True always forces reconfirmation even when rule window is valid
        q4_rules = _rules(unit_price="0.020", valid_from="2026-10-01", valid_to="2026-12-31")
        _, case_q4 = self._run_closed_cycle(
            "oct-q4", job_id="close-2026-10-q4", start="2026-10-01", end="2026-11-01",
            bills_rows="ch-1,20.00,USD,1000,0.020,api-request,task-1,2026-10-15,,\n",
            usage_rows='{"record id":"u1","run":"r1","charge reference":"ch-1","total cost":"20.00","currency":"USD","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=q4_rules,
        )
        forced = cycle_reuse.carry_forward_period(
            case_q4, "close-2026-11-forced", self.root / "case-nov-forced",
            effective_start="2026-11-01", effective_end="2026-12-01",
            force_reconfirm=True,
        )
        self.assertEqual("requires_reconfirmation", forced["reuse_status"])
        self.assertTrue(forced["force_reconfirm"])

    def test_blocked_missing_prior_and_expired_allocation_policy(self):
        blocked = cycle_reuse.carry_forward_period(
            self.root / "does-not-exist", "close-2026-11", self.root / "case-blocked",
            effective_start="2026-11-01", effective_end="2026-12-01",
        )
        self.assertEqual("blocked_missing_prior", blocked["reuse_status"])
        self.assertFalse(blocked["period_job_written"])
        self.assertTrue((self.root / "case-blocked" / "cycle-reuse-manifest.json").is_file())
        self.assertFalse((self.root / "case-blocked" / "period-job.json").is_file())

        # Expired allocation policy window triggers reconfirmation
        q4_rules = _rules(valid_from="2026-10-01", valid_to="2026-12-31")
        expired_policy = {
            "schema": "verovo.allocation-policy/1",
            "policy_id": "alloc-oct-only", "policy_version": "1.0", "state": "approved",
            "window": {"from": "2026-10-01", "to": "2026-11-01", "to_exclusive": True},
        }
        _, case1 = self._run_closed_cycle(
            "oct-alloc", job_id="close-2026-10-alloc", start="2026-10-01", end="2026-11-01",
            bills_rows="ch-1,20.00,USD,1000,0.020,api-request,task-1,2026-10-15,,\n",
            usage_rows='{"record id":"u1","run":"r1","charge reference":"ch-1","total cost":"20.00","currency":"USD","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=q4_rules, allocation_policy=expired_policy,
        )
        res = cycle_reuse.carry_forward_period(
            case1, "close-2026-11-alloc", self.root / "case-nov-alloc",
            effective_start="2026-11-01", effective_end="2026-12-01",
        )
        self.assertEqual("requires_reconfirmation", res["reuse_status"])
        self.assertTrue(res["allocation_policy"]["window_expired"])
        self.assertIn("expired_allocation_policy", {i["kind"] for i in res["invalidated_items"]})

    def test_compare_refuses_cross_currency_delta_and_cli_subcommands_work(self):
        rules_usd = _rules(valid_from="2026-10-01", valid_to="2026-12-31")
        rules_eur = _rules(valid_from="2026-10-01", valid_to="2026-12-31")
        rules_eur["rules"][2]["currency"] = "EUR"
        _, case_usd = self._run_closed_cycle(
            "usd", job_id="close-usd", start="2026-10-01", end="2026-11-01",
            bills_rows="ch-1,20.00,USD,1000,0.020,api-request,task-1,2026-10-15,,\n",
            usage_rows='{"record id":"u1","run":"r1","charge reference":"ch-1","total cost":"20.00","currency":"USD","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=rules_usd, currency="USD",
        )
        _, case_eur = self._run_closed_cycle(
            "eur", job_id="close-eur", start="2026-11-01", end="2026-12-01",
            bills_rows="ch-2,20.00,EUR,1000,0.020,api-request,task-2,2026-11-15,,\n",
            usage_rows='{"record id":"u2","run":"r2","charge reference":"ch-2","total cost":"20.00","currency":"EUR","quantity":"1000","unit":"request","rate plan":"api-request","financialized":true}\n',
            rules=rules_eur, currency="EUR",
        )
        cmp = cycle_reuse.compare_period_cases(case_usd, case_eur)
        self.assertFalse(cmp["spend"]["currency_compatible"])
        self.assertIsNone(cmp["spend"]["fields"]["invoice_total"]["delta"])

        # CLI compare + carry-forward + presets
        out_cf = self.root / "cli-nov"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cycle_reuse.main([
                "carry-forward", "--prior", str(case_usd), "--period-id", "close-2026-11-cli",
                "--out", str(out_cf), "--start", "2026-11-01", "--end", "2026-12-01",
            ])
        self.assertEqual(0, rc)
        self.assertEqual("reused_valid", json.loads(buf.getvalue())["reuse_status"])

        buf_cmp = io.StringIO()
        with contextlib.redirect_stdout(buf_cmp):
            rc_cmp = cycle_reuse.main(["compare", "--prior", str(case_usd), "--current", str(case_eur)])
        self.assertEqual(0, rc_cmp)
        self.assertEqual("verovo.period-case-compare/1", json.loads(buf_cmp.getvalue())["schema"])

        buf_pre = io.StringIO()
        with contextlib.redirect_stdout(buf_pre):
            rc_pre = cycle_reuse.main(["presets"])
        self.assertEqual(0, rc_pre)
        pre_json = json.loads(buf_pre.getvalue())
        self.assertEqual(5, pre_json["count"])
        self.assertEqual(0, pre_json["live_bill_validated"])


class ExtendedPresetsTests(unittest.TestCase):
    def test_all_five_presets_validate_and_replay_with_honesty_metadata(self):
        catalog = cycle_reuse.extended_presets()
        self.assertEqual(
            {"openai/usage_csv", "anthropic/usage_csv", "openrouter/usage_csv",
             "vertex_gcp/billing_csv", "local_runtime/codex_claude"},
            set(catalog),
        )
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "ledger.db")
            store = LedgerStore(db_path)
            self.addCleanup(store.close)
            for name, preset in catalog.items():
                with self.subTest(preset=name):
                    self.assertEqual(0, preset["live_bill_validated"])
                    header = preset["fixture"].splitlines()[0].split(",")
                    self.assertEqual([], parsing.validate_spec(preset["spec"], header=header))
                    fp = cycle_reuse.apply_extended_preset(store, name)
                    self.assertEqual(preset["fingerprint"], fp)
                    csv_path = Path(tmp) / preset["file_name"]
                    csv_path.write_text(preset["fixture"], encoding="utf-8")
                    res = ingest.import_file(
                        store, str(csv_path), provider=preset["provider"],
                        tier=preset["tier"], doc_type=preset["doc_type"], period="2026-11")
                    self.assertEqual("replay", res["spec_source"])
                    if preset["tier"] == "platform_usage":
                        self.assertEqual(2, res["usage_events"])
                    else:
                        self.assertEqual(2, res["charge_lines"])


if __name__ == "__main__":
    unittest.main()
