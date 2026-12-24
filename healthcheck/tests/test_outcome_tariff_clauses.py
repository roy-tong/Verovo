import unittest

from verovo_healthcheck.vendors import (
    AGREES,
    BILLED_BUT_NOT_BILLABLE,
    CANNOT_SETTLE,
    recount,
)


def recount_handoff(handoff_type, vendor_id="intercom"):
    record = {
        "conversation_id": "C-1",
        "human_agent_participated": "yes",
        "handoff_type": handoff_type,
        "issue_addressed": "yes",
        "customer_recontacted_within_window": "no",
        "vendor_billed": "yes",
    }
    export = {"records": [record], "columns_missing": []}
    return recount(export, vendor_id)


class OutcomeTariffClauseTest(unittest.TestCase):
    def test_procedure_handoff_is_billable(self):
        result = recount_handoff("procedure_handoff")
        self.assertEqual(result["counts"][AGREES], 1)
        self.assertEqual(result["counts"][BILLED_BUT_NOT_BILLABLE], 0)
        self.assertEqual(result["evidence_requests"], [])

    def test_default_escalation_is_not_billable(self):
        result = recount_handoff("default_escalation")
        self.assertEqual(result["counts"][BILLED_BUT_NOT_BILLABLE], 1)
        self.assertEqual(result["variance"], 0.99)

    def test_missing_handoff_type_requires_supplement_evidence(self):
        result = recount_handoff(None)
        self.assertEqual(result["counts"][CANNOT_SETTLE], 1)
        self.assertEqual(result["counts"][BILLED_BUT_NOT_BILLABLE], 0)
        verdict = result["verdicts"][0]
        self.assertIs(verdict["review_required"], True)
        self.assertEqual(verdict["supplement_evidence"], ["handoff_type"])
        self.assertEqual(result["evidence_requests"], [{
            "line": 2,
            "conversation_id": "C-1",
            "supplement_evidence": ["handoff_type"],
        }])

    def test_undisclosed_handoff_type_also_requires_review(self):
        result = recount_handoff("contract_not_disclosed")
        self.assertEqual(result["counts"][CANNOT_SETTLE], 1)
        self.assertEqual(result["verdicts"][0]["supplement_evidence"], ["handoff_type"])

    def test_other_vendor_rules_remain_unchanged(self):
        result = recount_handoff(None, vendor_id="hubspot")
        self.assertEqual(result["counts"][BILLED_BUT_NOT_BILLABLE], 1)


if __name__ == "__main__":
    unittest.main()
