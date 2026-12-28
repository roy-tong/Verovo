from __future__ import annotations

import unittest

from buyer_ledger.period_recalculation import recalculate_period


def line(contribution=5200, order_id="O1"):
    return {
        "order_id": order_id,
        "gross_paid_minor": 10000,
        "refunded_minor": 2000 if contribution == 3200 else 0,
        "chargeback_minor": 0,
        "net_cash_minor": 8000 if contribution == 3200 else 10000,
        "cogs_minor": 4000,
        "shipping_cost_minor": 500,
        "gateway_fee_minor": 300,
        "contribution_minor": contribution,
        "included_in_verified_profit": True,
        "included_in_new_customer_profit": True,
        "is_first_order": True,
        "verified_new_customer": contribution > 0,
        "merchant_id": "A",
        "storefront_platform": "shopify",
        "maturity_state": "MATURED",
        "issue_codes": [],
    }


def media(contribution=5200, ledger_id="ldg-2"):
    revision = 1 if ledger_id == "ldg-1" else 2
    return {
        "schema": "adovo.media-spend/1",
        "period_id": "plan-1",
        "account_id": "account-1",
        "minor_unit": 2,
        "ledger_revision": revision,
        "supersedes_ledger_id": "ldg-1" if revision == 2 else None,
        "cohort_state": "MATURED",
        "ledger_id": ledger_id,
        "currency": "USD",
        "verified_gross_profit_minor": contribution,
        "verified_new_customer_profit_minor": contribution,
        "pending_customer_contribution_minor": 0,
        "verified_new_customers": 1,
        "order_lines": [line(contribution)],
    }


class PeriodRecalculationTest(unittest.TestCase):
    def test_buyer_replays_late_refund_and_separates_acceptance(self):
        result = recalculate_period(media(3200), previous_document=media(5200, "ldg-1"), buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("PASS", result["verdict"])
        self.assertEqual(3200, result["financial_recalculation"]["computed_gross_profit_minor"])
        self.assertEqual(-2000, result["profit_delta_minor"])
        self.assertTrue(result["requires_resettlement"])
        self.assertTrue(result["recommendation_withdrawal_required"])
        self.assertEqual("PASS", result["delivery_acceptance"]["verdict"])
        self.assertFalse(result["external_action_executed"])

    def test_supplier_total_error_and_buyer_rejection_stay_separate(self):
        tampered = media(3200)
        tampered["verified_gross_profit_minor"] = 10400
        result = recalculate_period(tampered, buyer_acceptance={"O1": "REJECTED"})
        self.assertEqual("FAIL", result["financial_recalculation"]["verdict"])
        self.assertEqual("FAIL", result["delivery_acceptance"]["verdict"])
        self.assertEqual(-7200, result["financial_recalculation"]["difference_minor"])

    def test_immature_accepted_order_is_not_settled(self):
        current = media()
        current["cohort_state"] = "MATURING"
        current["order_lines"][0]["maturity_state"] = "MATURING"
        result = recalculate_period(current, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("PASS", result["financial_recalculation"]["verdict"])
        self.assertEqual("UNPROVABLE", result["settlement_eligibility"]["verdict"])
        self.assertEqual("UNPROVABLE", result["verdict"])
        self.assertIsNone(result["delivery_acceptance"]["accepted_contribution_minor"])
        self.assertTrue(result["recommendation_withdrawal_required"])

    def test_deleted_order_has_conserved_difference(self):
        current = media()
        previous = media(ledger_id="ldg-1")
        removed = line(order_id="O2")
        previous["order_lines"].append(removed)
        previous["verified_gross_profit_minor"] = 10400
        previous["verified_new_customer_profit_minor"] = 10400
        previous["verified_new_customers"] = 2
        result = recalculate_period(current, previous_document=previous, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual(-5200, result["profit_delta_minor"])
        self.assertEqual(["removed"], [item["change_kind"] for item in result["order_changes"]])
        self.assertEqual(-5200, result["order_changes"][0]["delta_contribution_minor"])

    def test_incomparable_currency_and_rejected_buyer_do_not_pass(self):
        previous = media(ledger_id="ldg-1")
        previous["currency"] = "EUR"
        result = recalculate_period(media(3200), previous_document=previous, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("UNPROVABLE", result["comparability"]["verdict"])
        self.assertIsNone(result["profit_delta_minor"])
        self.assertEqual([], result["order_changes"])
        rejected = recalculate_period(media(), buyer_acceptance={"O1": "REJECTED"})
        self.assertEqual("FAIL", rejected["verdict"])
        self.assertTrue(rejected["recommendation_withdrawal_required"])

    def test_duplicate_and_missing_acceptance_fail_closed(self):
        duplicate = media()
        duplicate["order_lines"].append(line())
        result = recalculate_period(duplicate)
        self.assertEqual("FAIL", result["financial_recalculation"]["verdict"])
        self.assertEqual("UNPROVABLE", result["delivery_acceptance"]["verdict"])
        self.assertEqual("FAIL", result["verdict"])

    def test_order_facts_override_supplier_qualification_flags(self):
        tampered = media()
        tampered["order_lines"][0]["is_first_order"] = False
        result = recalculate_period(tampered, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("FAIL", result["verdict"])
        self.assertIn("order_qualification_mismatch", {item["code"] for item in result["financial_recalculation"]["errors"]})
        self.assertIsNone(result["delivery_acceptance"]["accepted_contribution_minor"])
        self.assertTrue(result["recommendation_withdrawal_required"])

    def test_arithmetic_failure_never_emits_settlement_amount(self):
        tampered = media()
        tampered["verified_gross_profit_minor"] += 100
        result = recalculate_period(tampered, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("FAIL", result["verdict"])
        self.assertIsNone(result["delivery_acceptance"]["accepted_contribution_minor"])
        self.assertFalse(result["delivery_acceptance"]["settlement_ready"])

    def test_missing_previous_lines_is_recoverable_and_incomparable(self):
        previous = media(ledger_id="ldg-1")
        del previous["order_lines"]
        result = recalculate_period(media(), previous_document=previous, buyer_acceptance={"O1": "ACCEPTED"})
        self.assertEqual("UNPROVABLE", result["verdict"])
        self.assertIsNone(result["profit_delta_minor"])
        self.assertEqual([], result["order_changes"])
        self.assertIsNone(result["delivery_acceptance"]["accepted_contribution_minor"])

    def test_buyer_receipt_scope_mismatch_cannot_accept(self):
        result = recalculate_period(media(), buyer_acceptance={"O1": {"status": "ACCEPTED", "ledger_id": "ldg-other", "ledger_revision": 2}})
        self.assertEqual("UNPROVABLE", result["delivery_acceptance"]["verdict"])
        self.assertEqual(["ledger_id_mismatch"], result["delivery_acceptance"]["rows"][0]["binding_errors"])
        self.assertIsNone(result["delivery_acceptance"]["accepted_contribution_minor"])

    def test_many_distinct_orders_recalculate_consistently(self):
        current = media()
        current["order_lines"] = [dict(line(), order_id="O%d" % index, order_key="A\x1fshopify\x1fO%d" % index) for index in range(4000)]
        current["verified_gross_profit_minor"] = 4000 * 5200
        current["verified_new_customer_profit_minor"] = 4000 * 5200
        current["verified_new_customers"] = 4000
        result = recalculate_period(current, buyer_acceptance={"O%d" % index: "ACCEPTED" for index in range(4000)})
        self.assertEqual("PASS", result["verdict"])
        self.assertEqual(4000 * 5200, result["delivery_acceptance"]["accepted_contribution_minor"])


if __name__ == "__main__":
    unittest.main()
