import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import cli, tool_value


def route_case(successes=True):
    tasks = []
    providers = [
        ("tavily", "basic", None),
        ("exa", "lite", None),
        ("perplexity", "fast", None),
        ("firecrawl", "scrape_basic", None),
        ("jina", "reader", "0.002"),
        ("serper", "search", None),
    ]
    for index in range(40):
        attempts = []
        for provider, tier, actual in providers:
            verified = bool(successes and index % 2 == 0)
            row = {
                "attempt_id": "task-%02d-%s" % (index, provider),
                "provider": provider,
                "tier": tier,
                "success": True,
                "verified_success": verified,
                "merged_context_retained": index % 4 != 0,
                "retrieved_candidate_ids": ["gold"],
                "presented_candidate_ids": ["gold"],
                "presentation_order": {"gold": 1},
                "selected_candidate_id": "gold",
                "selection_source": "router",
                "cited_in_output": True,
                "hit_candidate_ids": ["gold"],
            }
            if actual is not None:
                row["actual_cost"] = actual
            if verified:
                row["success_evidence_ref"] = "acceptance:%02d" % index
            attempts.append(row)
        tasks.append({"task_id": "task-%02d" % index, "attempts": attempts})
    return {
        "schema": "verovo.route-bench/1",
        "experiment_id": "synthetic-multistep-retrieval-40",
        "synthetic": True,
        "currency": "USD",
        "task_type": "multistep_retrieval",
        "comparable_group": "frozen-local-v1",
        "acceptance_rubric_ref": "rubric:verified-answer-v1",
        "baseline": {"provider": "exa", "tier": "lite"},
        "tasks": tasks,
    }


class TariffTest(unittest.TestCase):
    def setUp(self):
        self.registry = tool_value.load_tariffs()

    def price(self, provider, tier, **row):
        row.setdefault("success", True)
        return tool_value.price_attempt(row, self.registry["providers"][provider], tier)

    def test_credit_tiers(self):
        self.assertEqual(self.price("tavily", "basic")[0], tool_value.Decimal("0.008"))
        self.assertEqual(self.price("tavily", "advanced")[0], tool_value.Decimal("0.016"))
        self.assertEqual(self.price("serper", "search")[0], tool_value.Decimal("0.001"))

    def test_exa_result_and_summary_multipliers(self):
        cost, status = self.price("exa", "auto", result_count=12, summary_pages=2)
        self.assertEqual(cost, tool_value.Decimal("0.011"))
        self.assertEqual(status, "published_tariff")

    def test_failure_policies(self):
        self.assertEqual(self.price("perplexity", "fast", success=False)[0], 0)
        self.assertEqual(self.price("firecrawl", "scrape_basic", success=False, http_status=403)[0], 0)
        self.assertEqual(self.price("firecrawl", "scrape_basic", success=False, http_status=500)[0], tool_value.Decimal("0.005"))
        self.assertEqual(self.price("tavily", "basic", success=False), (None, "review_required"))

    def test_jina_output_token_tariffs_and_actual_cost_fallback(self):
        self.assertEqual(self.price("jina", "reader"), (None, "review_required"))
        self.assertEqual(self.price("jina", "reader", actual_cost="0.002")[0], tool_value.Decimal("0.002"))
        self.assertEqual(self.price("jina", "reader_standard", output_tokens=10000)[0], tool_value.Decimal("0.0005"))
        self.assertEqual(self.price("jina", "reader_premium", output_tokens=10000)[0], tool_value.Decimal("0.00045"))
        self.assertEqual(self.price("jina", "search_standard", output_tokens=1)[0], tool_value.Decimal("0.0005"))
        self.assertEqual(self.price("jina", "reader_standard", success=False)[0], 0)

    def test_sonar_direct_token_cache_and_tool_meters(self):
        cost, status = self.price(
            "perplexity", "sonar_direct", input_tokens=2000, cached_input_tokens=500,
            output_tokens=500, web_search_calls=2)
        self.assertEqual(cost, tool_value.Decimal("0.006656"))
        self.assertIn("corroborated", status)
        self.assertEqual(self.price("perplexity", "sonar_direct", input_tokens=100)[0:2], (None, "review_required"))
        self.assertEqual(self.price("perplexity", "sonar_legacy_chat_completions")[1], "review_required")
        self.assertEqual(
            self.price("perplexity", "sonar_legacy_chat_completions", actual_cost="0.02")[0],
            tool_value.Decimal("0.02"))
        with self.assertRaisesRegex(ValueError, "cached_input_tokens"):
            self.price("perplexity", "sonar_direct", input_tokens=100, cached_input_tokens=101, output_tokens=10)

    def test_readerlm_official_model_rate_is_separate_from_reader_url(self):
        cost, status = self.price("jina", "readerlm_v2", input_tokens=10000)
        self.assertEqual(cost, tool_value.Decimal("0.0005"))
        self.assertEqual(status, "official_model_api_pricing")

    def test_packaged_and_source_registries_match(self):
        source = Path(_support.REPO_ROOT) / "registry" / "search-scrape-tariffs.json"
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")), self.registry)


class RouteBenchTest(unittest.TestCase):
    def test_forty_task_comparison_and_zero_denominator(self):
        result = tool_value.route_bench(route_case(), iterations=100)
        self.assertEqual(len(result["arms"]), 6)
        exa = next(row for row in result["arms"] if row["arm_id"] == "exa:lite")
        self.assertEqual(exa["attempt_cost"], "0.160000")
        self.assertEqual(exa["verified_pass_rate"], 0.5)
        self.assertEqual(exa["cost_per_verified_success"], "0.008000")
        self.assertEqual(exa["context_survival_rate"], 0.75)
        self.assertEqual(exa["candidate_funnel"]["first_page_hits"], 40)
        comparison = next(row for row in result["comparisons"] if row["candidate"] == "tavily:basic")
        self.assertEqual(comparison["metrics"]["verified_pass_rate"]["status"], "INCONCLUSIVE")
        self.assertEqual(comparison["metrics"]["cost_per_verified_success"]["status"], "treatment_higher")

        zero = tool_value.route_bench(route_case(successes=False), iterations=100)
        for arm in zero["arms"]:
            self.assertIsNone(arm["cost_per_verified_success"])
            self.assertEqual(arm["cost_per_verified_success_status"], "cannot_estimate")

    def test_cli_writes_json_and_self_contained_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            json_path = root / "comparison.json"
            html_path = root / "comparison.html"
            case_path.write_text(json.dumps(route_case()), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main([
                    "route-bench", "--case", str(case_path), "--iterations", "100",
                    "--json", str(json_path), "--html", str(html_path),
                ])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(stdout.getvalue())["schema"], "verovo.route-bench/1")
            self.assertTrue(json_path.is_file())
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("Route benchmark", html)
            self.assertIn("tavily:basic", html)
            self.assertNotIn("https://cdn", html)


if __name__ == "__main__":
    unittest.main()
