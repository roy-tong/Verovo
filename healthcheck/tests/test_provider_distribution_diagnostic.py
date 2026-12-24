import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import cli, provider_contract


def diagnostic_case():
    rows = []
    for index, provider_selected in enumerate((True, True, False, False), start=1):
        provider = "tool-p"
        selected = provider if provider_selected else "tool-other"
        rows.append({
            "task_id": "private-task-%d" % index,
            "query": "confidential buyer query %d" % index,
            "retrieved_candidate_ids": [provider, "tool-other"] if index <= 3 else ["tool-other"],
            "presented_candidate_ids": [provider, "tool-other"],
            "presentation_order": {provider: 1, "tool-other": 2},
            "selected_candidate_id": selected,
            "executed_candidate_ids": [selected],
            "merged_context_retained": {provider: index == 1},
            "cited_in_output": {provider: index == 1},
            "verified_success": index == 1,
        })
    return {
        "schema": "verovo.provider-diagnostic-input/1",
        "buyer_authorization": {"redaction": "hash_only", "commercial_separation": True},
        "decision_opportunities": rows,
    }


class ProviderDistributionDiagnosticTest(unittest.TestCase):
    def test_five_stage_blinded_projection(self):
        result = provider_contract.build_distribution_diagnostic(
            diagnostic_case(), "tool-p", authorized_by="buyer-owner")
        self.assertEqual([row["tasks"] for row in result["stages"]], [3, 2, 2, 1, 1])
        self.assertEqual(result["comparable_tasks"], 4)
        self.assertFalse(result["commercial_separation"]["paid_placement"])
        self.assertFalse(result["commercial_separation"]["payment_can_change_natural_order"])
        rendered = json.dumps(result)
        self.assertNotIn("private-task", rendered)
        self.assertNotIn("confidential buyer query", rendered)
        self.assertTrue(result["retest_recommendations"])

    def test_missing_stage_evidence_is_not_a_loss(self):
        case = diagnostic_case()
        case["decision_opportunities"][0]["merged_context_retained"] = {}
        result = provider_contract.build_distribution_diagnostic(case, "tool-p", authorized_by="buyer")
        merged = next(row for row in result["stages"] if row["stage"] == "merged_context")
        self.assertIsNone(merged["loss_from_previous_stage"])
        self.assertEqual(merged["unobservable_tasks"], 1)

    def test_cli_exports_json_and_html_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            json_path = root / "diagnostic.json"
            html_path = root / "diagnostic.html"
            case_path.write_text(json.dumps(diagnostic_case()), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main([
                    "provider", "diagnostic", "--case", str(case_path), "--provider", "tool-p",
                    "--authorized-by", "buyer-owner", "--json", str(json_path), "--html", str(html_path),
                ])
            self.assertEqual(rc, 0)
            for path in (json_path, html_path):
                content = path.read_text(encoding="utf-8")
                self.assertIn("tool-p", content)
                self.assertNotIn("private-task", content)
                self.assertNotIn("confidential buyer query", content)
            with contextlib.redirect_stdout(io.StringIO()):
                second = cli.main([
                    "provider", "diagnostic", "--case", str(case_path), "--provider", "tool-p",
                    "--authorized-by", "buyer-owner", "--json", str(json_path), "--html", str(html_path),
                ])
            self.assertEqual(second, 2)


if __name__ == "__main__":
    unittest.main()
