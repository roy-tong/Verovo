"""Tests for proposed PACT two-lane joint-review sample pact-two-lane-001."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _support import REPO_ROOT

ROOT = Path(REPO_ROOT)
FIXTURE_DIR = ROOT / "conformance" / "proposals" / "pact-two-lane-001"
sys.path.insert(0, str(ROOT / "healthcheck"))
from verovo_healthcheck import vendors  # noqa: E402


def _load_script():
    spec = importlib.util.spec_from_file_location("pact_run_review", FIXTURE_DIR / "run_review.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPACTTwoLaneProposal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_script()

    def test_cli_runs_from_any_cwd_and_check_passes(self):
        for args in (["--format", "markdown"], ["--check"]):
            proc = subprocess.run(
                [sys.executable, str(FIXTURE_DIR / "run_review.py")] + args,
                capture_output=True, text=True, cwd=tempfile.gettempdir())
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if args == ["--format", "markdown"]:
                self.assertIn("proposed_for_joint_review", proc.stdout)
                self.assertIn("1.98", proc.stdout)
            else:
                self.assertEqual(json.loads(proc.stdout), {"check": "expected_output_match", "ok": True})

        proc = subprocess.run(
            [sys.executable, str(FIXTURE_DIR / "run_review.py")],
            capture_output=True, text=True, cwd=tempfile.gettempdir())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        frozen = json.loads((FIXTURE_DIR / "expected_output.json").read_text(encoding="utf-8"))
        self.assertEqual(report, frozen)
        self.assertEqual(report["status"], "proposed_for_joint_review")
        self.assertIn("Not an agreed PACT/Verovo standard", report["notice"])
        self.assertIn("Balanov", report["notice"])

    def test_case_b_three_figures_preserved_and_match_verovo_recount(self):
        report = json.loads(subprocess.run(
            [sys.executable, str(FIXTURE_DIR / "run_review.py")],
            capture_output=True, text=True, check=True).stdout)
        cb = report["case_b_billing"]
        self.assertEqual(cb["gross_overcharge"], "1.98")
        self.assertEqual(cb["undercharge_offset"], "0.99")
        self.assertEqual(cb["net_claim"], "0.99")
        self.assertEqual(cb["preserved_figures"],
                         {"overcharge": "1.98", "undercharge": "0.99", "net_claim": "0.99"})
        self.assertTrue(cb["expected_totals_match"])

        export = vendors.load_export(str(ROOT / "examples/showcase" / "case-b-both-directions-intercom.csv"))
        recount = vendors.recount(export, "intercom")
        self.assertAlmostEqual(recount["overcharge_amount"], 1.98, places=9)
        self.assertAlmostEqual(recount["undercharge_amount"], 0.99, places=9)
        self.assertAlmostEqual(recount["variance"], 0.99, places=9)

    def test_authorization_never_nets_undercharge_or_components_into_pass(self):
        sample = json.loads((FIXTURE_DIR / "sample.json").read_text(encoding="utf-8"))
        report = self.mod.build_report(sample)
        by_id = {s["id"]: s for s in report["scenarios"]}

        under = by_id["undercharge_099_pure_amount_mismatch"]
        self.assertEqual(under["pact"]["codes"], ["amount_mismatch"])
        self.assertEqual(under["authorization_match"]["verdict"], "FAIL")
        self.assertEqual(under["authorization_match"]["settled_minus_quote"], "-0.99")
        self.assertEqual(under["authorization_match"]["gross_undercharge"], "0.99")
        # Billing net claim on pure under-settlement is zero for buyer (never negative payout).
        self.assertEqual(under["billing_claim"]["net_claim"], "0.00")

        offset = by_id["offsetting_components_settled_equal_quote"]
        self.assertTrue(offset["authorization_match"]["total_settled_equals_quote"])
        self.assertEqual(offset["authorization_match"]["gross_overcharge"], "1.98")
        self.assertEqual(offset["authorization_match"]["gross_undercharge"], "1.98")
        self.assertEqual(offset["authorization_match"]["verdict"], "FAIL")

        ctrl = by_id["exact_match_control"]
        self.assertEqual(ctrl["authorization_match"]["verdict"], "PASS")
        self.assertEqual(ctrl["billing_claim"]["verdict"], "PASS")

    def test_missing_consent_and_digest_mismatch_and_proposal_boundaries(self):
        sample = json.loads((FIXTURE_DIR / "sample.json").read_text(encoding="utf-8"))
        report = self.mod.build_report(sample)
        by_id = {s["id"]: s for s in report["scenarios"]}

        mc = by_id["missing_consent_amounts_equal"]
        self.assertEqual(mc["authorization_match"]["verdict"], "UNPROVABLE")
        self.assertIn("buyer_consent", mc["authorization_match"]["missing_evidence"])
        # Amount lane stays independently verifiable even when consent is absent.
        self.assertEqual(mc["billing_claim"]["verdict"], "PASS")
        self.assertEqual(mc["billing_claim"]["settled_amount"], "100.00")

        dm = by_id["tampered_receipt_digest_and_amount_mismatch"]
        self.assertEqual(dm["authorization_match"]["verdict"], "UNPROVABLE")
        self.assertEqual(dm["billing_claim"]["verdict"], "UNPROVABLE")
        self.assertIsNone(dm["billing_claim"]["net_claim"])
        self.assertEqual(dm["pact"]["codes"], ["digest_mismatch", "amount_mismatch"])

        dm_psp = by_id["tampered_receipt_with_independent_psp_record"]
        self.assertEqual(dm_psp["authorization_match"]["verdict"], "UNPROVABLE")
        self.assertEqual(dm_psp["billing_claim"]["verdict"], "PASS")

        exp_open = by_id["offer_expired_at_verification_committed_before_expiry"]
        self.assertEqual(exp_open["authorization_match"]["verdict"], "UNPROVABLE")
        exp_fail = by_id["offer_expired_committed_after_expiry"]
        self.assertEqual(exp_fail["authorization_match"]["verdict"], "FAIL")
        self.assertEqual(exp_fail["authorization_match"]["review_status"], "proposed_for_joint_review")

        pol = by_id["policy_max_amount_exceeded_exact_amount_match"]
        self.assertEqual(pol["authorization_match"]["verdict"], "PASS")
        self.assertEqual(pol["policy_limit"]["verdict"], "FAIL")
        self.assertEqual(pol["policy_limit"]["review_status"], "proposed_for_joint_review")

        self.assertEqual({m["pact_reason_code"] for m in report["reason_code_mapping"]},
                         {"missing_consent", "digest_mismatch", "offer_expired",
                          "policy_max_amount", "amount_mismatch"})
        for row in report["reason_code_mapping"]:
            self.assertEqual(row["review_status"], "proposed_for_joint_review")

    def test_step_digest_helper_matches_canonical_pact_form(self):
        # Published offer body from Balanov/pact vectors/valid.json (public canonical vector).
        published_offer = {
            "kind": "offer",
            "merchant": "https://shop.example",
            "currency": "EUR",
            "items": [
                {"sku": "KB-87", "qty": 1, "unit_price": 129, "name": "Keyboard 87"},
                {"sku": "CABLE-2M", "qty": 2, "unit_price": 8.5, "name": "Cable 2m"},
            ],
            "expires_at": None,
            "idempotency_key": None,
            "created_at": "2026-01-01T00:00:00Z",
        }
        self.assertEqual(
            self.mod.step_digest(published_offer),
            "sha256:2fd49d37249d21be7bbe53623d48ebcc7c6a98565cd9dc7e58497ebd207d8057",
        )


if __name__ == "__main__":
    unittest.main()
