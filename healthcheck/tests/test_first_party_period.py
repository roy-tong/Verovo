import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import cli, execution_usage, family_economics


def first_party_case():
    return {
        "schema": "verovo.first-party-period/1",
        "case_id": "synthetic-first-party-growth-2026-12",
        "relationship": "first_party_operated",
        "synthetic": True,
        "currency": "USD",
        "period": {"start": "2026-12-01", "end": "2026-12-31"},
        "askovo_research": [
            {
                "collection_id": "collect-1",
                "task_id": "research-1",
                "run_id": "research-run-1",
                "source_id": "serper",
                "cost_minor": 100,
                "currency": "USD",
                "accepted_evidence_node_ids": ["pain:inventory-stockout"],
            },
            {
                "collection_id": "collect-2",
                "task_id": "research-1",
                "run_id": "research-run-2",
                "source_id": "serper",
                "cost_minor": 200,
                "currency": "USD",
                "accepted_evidence_node_ids": ["pain:tracking-water"],
            },
        ],
        "folovo_citations": [
            {
                "citation_id": "cite-1",
                "task_id": "content-1",
                "artifact_id": "article-1",
                "evidence_node_id": "pain:inventory-stockout",
                "cited_in_output": True,
            },
            {
                "citation_id": "cite-2",
                "task_id": "content-1",
                "artifact_id": "article-1",
                "evidence_node_id": "external:market-size",
                "cited_in_output": True,
            },
        ],
        "adovo": {
            "execution_usage": {
                "schema": "ovo.execution-usage/1",
                "usage_id": "usage-adovo-1",
                "task_id": "paid-1",
                "run_id": "paid-run-1",
                "step_id": "experiment-cycle",
                "product": "adovo",
                "occurred_at": "2026-12-15T10:00:00Z",
                "provider": {"provider_ref": "adovo-pace", "capability_id": "paid_reconciliation"},
                "resources": {"wall_seconds": 12, "tokens_in": 100, "tokens_out": 20},
                "attempts": {"count": 2, "retries": 1, "failures": 0},
                "outcome": {"status": "ok", "acceptance_state": "accepted"},
                "retrieved_candidate_ids": ["serper", "exa"],
                "presented_candidate_ids": ["serper", "exa"],
                "presentation_order": {"serper": 1, "exa": 2},
                "selection_source": "router",
                "selected_candidate_id": "serper",
                "merged_context_retained": {"serper": True, "exa": False},
                "cited_in_output": {"serper": True},
                "hit_candidate_ids": ["serper"],
            },
            "media_spend": {
                "schema": "adovo.media-spend/1",
                "spend_export_id": "spend-1",
                "task_id": "paid-1",
                "run_id": "paid-run-1",
                "ledger_id": "ledger-1",
                "mandate_id": "mandate-1",
                "currency": "USD",
                "total_media_spend_minor": 10000,
                "verified_new_customers": 2,
                "verified_gross_profit_minor": 3000,
                "cohort_state": "MATURED",
                "created_at": "2026-12-15T11:00:00Z",
            },
        },
    }


class FirstPartyPeriodTest(unittest.TestCase):
    def test_cross_product_economics_and_candidate_survival(self):
        result = family_economics.analyze_first_party_period(first_party_case())
        self.assertEqual(result["relationship"], "first_party_operated")
        self.assertFalse(result["independent_audit"])
        self.assertEqual(result["askovo_research"]["cost_minor"], 300)
        self.assertEqual(result["askovo_research"]["effective_evidence_nodes"], 2)
        self.assertEqual(result["askovo_research"]["cost_per_effective_evidence_minor"], 150)
        self.assertEqual(result["folovo_content"]["cited_in_output"], 2)
        self.assertEqual(result["folovo_content"]["upstream_research_citations"], 1)
        self.assertEqual(result["adovo_outcome"]["media_spend_minor"], 10000)
        self.assertEqual(result["adovo_outcome"]["first_party_tier3_gross_profit_minor"], 3000)
        self.assertEqual(result["adovo_outcome"]["nc_cac_minor"], 5000)
        self.assertEqual(result["adovo_outcome"]["poas"], 0.3)
        self.assertEqual(result["execution_economics"]["products"]["adovo"]["total_tasks"], 1)
        economics = result["task_economics"]
        self.assertEqual(economics["totals"]["fully_loaded_cost"], "103.00")
        self.assertIsNone(economics["totals"]["cost_per_verified_success"])
        funnel = economics["candidate_funnel"]
        self.assertEqual(funnel["first_page_hits"], 1)
        self.assertEqual(funnel["retained_top5_hits"], 1)
        self.assertEqual(funnel["slot_1_selection_rate"]["display"], "1/1")

    def test_zero_denominators_stay_cannot_estimate(self):
        case = first_party_case()
        case["askovo_research"][0]["accepted_evidence_node_ids"] = []
        case["askovo_research"][1]["accepted_evidence_node_ids"] = []
        case["adovo"]["media_spend"]["verified_new_customers"] = 0
        result = family_economics.analyze_first_party_period(case)
        self.assertIsNone(result["askovo_research"]["cost_per_effective_evidence_minor"])
        self.assertEqual(result["askovo_research"]["status"], "cannot_estimate")
        self.assertIsNone(result["adovo_outcome"]["nc_cac_minor"])
        codes = {item["code"] for item in result["open_items"]}
        self.assertIn("askovo_effective_evidence_denominator_zero", codes)
        self.assertIn("adovo_new_customer_denominator_zero", codes)

    def test_unknown_research_cost_stays_open_instead_of_zero(self):
        case = first_party_case()
        case["askovo_research"][0]["cost_minor"] = None
        result = family_economics.analyze_first_party_period(case)
        self.assertEqual(result["askovo_research"]["cost_status"], "partial")
        self.assertEqual(result["askovo_research"]["unobserved_cost_collections"], 1)
        self.assertIsNone(result["askovo_research"]["cost_per_effective_evidence_minor"])
        self.assertIn("askovo_cost_unobserved", {row["code"] for row in result["open_items"]})
        self.assertIsNone(result["task_economics"]["totals"]["fully_loaded_cost"])

    def test_missing_adovo_period_stays_explicitly_unobserved(self):
        case = first_party_case()
        del case["adovo"]["media_spend"]
        result = family_economics.analyze_first_party_period(case)
        codes = {row["code"] for row in result["open_items"]}
        self.assertIn("adovo_media_spend_unobserved", codes)
        self.assertIn("adovo_tier3_outcome_unobserved", codes)

    def test_execution_bridge_keeps_decisions_on_merge(self):
        case = first_party_case()
        base = {
            "case_id": "bridge",
            "currency": "USD",
            "period": case["period"],
            "tasks": [{"task_id": "paid-1"}],
        }
        merged = execution_usage.merge_case(base, [case["adovo"]["execution_usage"]])
        self.assertEqual(len(merged["decision_opportunities"]), 1)
        self.assertEqual(merged["decision_opportunities"][0]["presentation_order"]["serper"], 1)

    def test_cli_proof_bundle_passes_shared_offline_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            case_path.write_text(json.dumps(first_party_case()), encoding="utf-8")
            report_path = root / "report.json"
            proof_dir = root / "proof"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main([
                    "family-period", "--case", str(case_path), "--json", str(report_path),
                    "--proof-out", str(proof_dir), "--by", "synthetic-reviewer",
                    "--classification", "synthetic",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["proof"]["relationship"], "first_party_operated")
            proof = json.loads((proof_dir / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["relationship"], "first_party_operated")
            self.assertFalse(proof["independent_audit"])
            checks = json.loads((proof_dir / "checks.json").read_text(encoding="utf-8"))["checks"]
            independent = next(row for row in checks if row["check_id"] == "independent-review:first-party")
            self.assertEqual(independent["status"], "UNCHECKED")
            self.assertEqual(proof["replay"]["status"], "AVAILABLE")
            from verovo_healthcheck import proof_export
            replay = proof_export.replay_first_party_proof(proof_dir)
            self.assertEqual(replay["status"], "PASS")
            self.assertTrue(replay["output_match"])
            replay_argv = cli.main(["proof", "replay", str(proof_dir)])
            self.assertEqual(replay_argv, 0)
            input_path = proof_dir / "inputs" / "first-party-period.json"
            input_path.write_text(input_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            expired = proof_export.replay_first_party_proof(proof_dir)
            self.assertEqual(expired["status"], "EXPIRED")

            ovo_lab_candidates = [
                Path(os.environ[var]) for var in ("OVO_LAB_HOME", "OVO_ACCEPTANCE_HOME")
                if os.environ.get(var)
            ]
            ovo_lab_candidates.extend(parent / "ovo-lab" for parent in list(Path(_support.REPO_ROOT).parents)[:3])
            ovo_lab = next((p for p in ovo_lab_candidates if (p / "ovo_acceptance").is_dir()), None)
            env = dict(os.environ)
            if ovo_lab is not None:
                env["PYTHONPATH"] = str(ovo_lab) + os.pathsep + env.get("PYTHONPATH", "")
            probe = subprocess.run([
                sys.executable, "-c", "import ovo_acceptance",
            ], capture_output=True, text=True, env=env, timeout=30)
            if probe.returncode != 0:
                self.skipTest("ovo_acceptance not available in standalone Verovo checkout")
            completed = subprocess.run([
                sys.executable, "-m", "ovo_acceptance", "bundle",
                str(proof_dir / "bundle.json"), "--json",
            ], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            verdict = json.loads(completed.stdout)
            self.assertIn(verdict.get("status", verdict.get("verdict")), ("PASS", "valid", "VALID", "OK"))


if __name__ == "__main__":
    unittest.main()
