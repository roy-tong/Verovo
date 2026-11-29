import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import evidence_review


def base_case(attempts):
    return {
        "schema": "verovo.evidence-review/1",
        "case_id": "GS-02",
        "currency": "USD",
        "available_evidence": ["invoice", "contract", "events"],
        "contract": {
            "unit_price": "0.90",
            "billing_basis": "resolved_operation",
            "evidence_ref": "contract:GS-02#/unit_price",
        },
        "invoice": {"amount": "360.00", "evidence_ref": "invoice:GS-02#/total"},
        "attempts": attempts,
    }


class EvidenceReviewTests(unittest.TestCase):
    def test_400_operations_match_360(self):
        attempts = [{"attempt_id": "a%d" % n, "operation_id": "op%d" % n}
                    for n in range(400)]
        payload = evidence_review.evaluate(base_case(attempts))
        self.assertEqual(payload["operations"]["range"], [400, 400])
        self.assertEqual(payload["payable"]["min"], "360.00")
        self.assertEqual(payload["payable"]["max"], "360.00")
        self.assertEqual(payload["difference"]["conclusion"], "MATCH")

    def test_100_operations_across_400_attempts_overcharge_270(self):
        attempts = [
            {"attempt_id": "a%d" % n, "operation_id": "op%d" % (n // 4)}
            for n in range(400)
        ]
        payload = evidence_review.evaluate(base_case(attempts))
        self.assertEqual(payload["operations"]["range"], [100, 100])
        self.assertEqual(payload["payable"]["min"], "90.00")
        self.assertEqual(payload["difference"]["min"], "270.00")
        self.assertEqual(payload["difference"]["max"], "270.00")
        self.assertEqual(payload["difference"]["conclusion"], "OVERCHARGE")

    def test_missing_events_widens_range_without_claiming_overcharge(self):
        case = base_case([{"attempt_id": "a%d" % n} for n in range(400)])
        case["available_evidence"] = ["invoice", "contract"]
        payload = evidence_review.evaluate(case)
        self.assertEqual(payload["operations"]["range"], [1, 400])
        self.assertEqual(payload["payable"]["min"], "0.90")
        self.assertEqual(payload["payable"]["max"], "360.00")
        self.assertEqual(payload["difference"]["conclusion"], "INDETERMINATE")
        self.assertEqual(payload["evidence_tiers"]["E2_events"], "missing")
        self.assertEqual(payload["evidence_requests"][0]["code"], "OPERATION_EVIDENCE_REQUIRED")
        self.assertEqual(len(payload["evidence_requests"][0]["attempt_ids"]), 400)

    def test_business_receipt_can_bind_operations(self):
        case = base_case([
            {"attempt_id": "a1", "business_receipt_ref": "ticket:1"},
            {"attempt_id": "a2", "business_receipt_ref": "ticket:1"},
        ])
        payload = evidence_review.evaluate(case)
        self.assertEqual(payload["operations"]["range"], [1, 1])
        self.assertEqual(payload["payable"]["min"], "0.90")

    def test_missing_contract_is_insufficient_not_zero(self):
        case = base_case([{"attempt_id": "a1", "operation_id": "op1"}])
        case["contract"] = {}
        payload = evidence_review.evaluate(case)
        self.assertEqual(payload["difference"]["conclusion"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(payload["payable"]["min"])
        self.assertEqual(payload["evidence_requests"][0]["code"], "CONTRACT_PRICE_REQUIRED")

    def test_duplicate_attempt_rejected(self):
        case = base_case([
            {"attempt_id": "a1", "operation_id": "op1"},
            {"attempt_id": "a1", "operation_id": "op2"},
        ])
        with self.assertRaisesRegex(evidence_review.EvidenceReviewError, "duplicate attempt_id"):
            evidence_review.evaluate(case)

    def test_invalid_schema_and_currency_rejected(self):
        case = base_case([])
        case["schema"] = "other"
        with self.assertRaises(evidence_review.EvidenceReviewError):
            evidence_review.evaluate(case)
        case = base_case([])
        case["currency"] = "US"
        with self.assertRaises(evidence_review.EvidenceReviewError):
            evidence_review.evaluate(case)

    def test_file_loader_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            path.write_text(json.dumps(base_case([
                {"attempt_id": "a1", "operation_id": "op1"}])))
            payload = evidence_review.evaluate(evidence_review.load_case(path))
        text = evidence_review.render(payload)
        self.assertIn("Payable range", text)
        self.assertIn("Evidence tiers", text)
        self.assertIn("buyer still decides", payload["boundary"])


if __name__ == "__main__":
    unittest.main()
