import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import optimization, tool_value
from test_route_bench import route_case

ROOT = Path(_support.REPO_ROOT)
sys.path.insert(0, str(ROOT / "extensions" / "tool_search_adapter"))
import verovo_tool_search
import verovo_litellm_adapter


class ToolSearchAdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        benchmark = tool_value.route_bench(route_case(), iterations=100)
        self.profile = optimization.compile_routing_profile(benchmark, {
            "max_cost_per_task_minor": 100,
            "max_retries": 0,
            "max_latency_ms": 30000,
            "min_pairs": 30,
        })
        self.profile_path = Path(self.temp.name) / "profile.json"
        self.profile_path.write_text(json.dumps(self.profile), encoding="utf-8")

    def test_zero_dependency_adapters_return_top_three_and_log_order(self):
        selected = verovo_tool_search.candidates(
            self.profile_path, "cross_source_verify", "multistep_retrieval")
        self.assertEqual(len(selected), 3)
        openai = verovo_tool_search.openai_tool_search(
            self.profile_path, "cross_source_verify", "multistep_retrieval")
        self.assertEqual(len(openai), 3)
        self.assertTrue(all(":" not in row["name"] for row in openai))
        anthropic = verovo_tool_search.anthropic_tool_search(
            self.profile_path, "cross_source_verify", "multistep_retrieval")
        self.assertEqual(anthropic["type"], "tool_search_tool")
        observation = verovo_tool_search.presentation_observation(selected, "t1", "d1")
        self.assertEqual(observation["presentation_order"], {
            row["candidate_id"]: index + 1 for index, row in enumerate(selected)
        })
        litellm = verovo_litellm_adapter.litellm_tool_search(
            self.profile_path, "cross_source_verify", "multistep_retrieval")
        self.assertEqual(len(litellm["tools"]), 3)
        self.assertEqual(litellm["metadata"]["max_cost_per_task_minor"], 100)
        self.assertEqual(litellm["metadata"]["max_retries"], 0)
        litellm_obs = verovo_litellm_adapter.litellm_observation_hook(
            self.profile_path, "cross_source_verify", "multistep_retrieval", "t1", "d1")
        self.assertEqual(litellm_obs["surface"], "litellm")
        self.assertEqual(litellm_obs["presentation_order"], observation["presentation_order"])
        python_lines = (ROOT / "extensions/tool_search_adapter/verovo_tool_search.py").read_text(encoding="utf-8").splitlines()
        litellm_lines = (ROOT / "extensions/tool_search_adapter/verovo_litellm_adapter.py").read_text(encoding="utf-8").splitlines()
        ts_lines = (ROOT / "extensions/tool_search_adapter/verovo_tool_search.ts").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(python_lines), 50)
        self.assertLessEqual(len(litellm_lines), 50)
        self.assertLessEqual(len(ts_lines), 50)

    def test_local_tool_search_to_economics_replay(self):
        out = Path(self.temp.name) / "replay"
        completed = subprocess.run([
            sys.executable, str(ROOT / "examples/tool-search-routing/run_local.py"),
            "--profile", str(self.profile_path), "--out", str(out),
        ], capture_output=True, text=True, timeout=60)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        summary = json.loads(completed.stdout)
        self.assertEqual(summary["status"], "PASS")
        self.assertEqual(summary["top_k"], 3)
        self.assertTrue((out / "litellm-tools.json").is_file())
        economics = json.loads((out / "economics.json").read_text(encoding="utf-8"))
        self.assertEqual(economics["candidate_funnel"]["first_page_hits"], 3)
        self.assertEqual(economics["candidate_funnel"]["slot_1_selection_rate"]["display"], "3/3")


if __name__ == "__main__":
    unittest.main()
