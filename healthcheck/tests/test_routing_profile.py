import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import budget_control, cli, mcp_server, optimization, tool_value
from test_route_bench import route_case


def benchmark():
    return tool_value.route_bench(route_case(), iterations=100)


def policy():
    return {
        "profile_id": "synthetic-safe-routing",
        "max_cost_per_task_minor": 100,
        "max_retries": 0,
        "max_latency_ms": 30000,
        "min_pairs": 30,
        "min_verified_pass_rate": "0.4",
    }


class RoutingCompileTest(unittest.TestCase):
    def test_compiles_three_certified_configurations(self):
        profile = optimization.compile_routing_profile(benchmark(), policy(), now="2026-12-23T00:00:00Z")
        self.assertEqual(profile["schema"], "verovo.routing-profile/1")
        self.assertEqual(profile["status"], "draft")
        self.assertEqual(len(profile["configurations"]), 3)
        self.assertEqual(profile["configurations"][0]["max_cost_per_task_minor"], 100)
        self.assertTrue(all(
            candidate["certified"]
            for config in profile["configurations"]
            for candidate in config["candidates"]
        ))
        schema = json.loads((Path(_support.REPO_ROOT) / "schemas" / "routing-profile.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["configurations"]["minItems"], 2)
        self.assertEqual(schema["properties"]["configurations"]["maxItems"], 3)

    def test_cli_named_activation_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "bench.json"
            policy_path = root / "policy.json"
            out = root / "profile.json"
            case_path.write_text(json.dumps(benchmark()), encoding="utf-8")
            policy_path.write_text(json.dumps(policy()), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main([
                    "route-compile", "--case", str(case_path), "--policy", str(policy_path),
                    "--out", str(out), "--activate-by", "owner@example.test",
                ])
            self.assertEqual(rc, 0)
            profile = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(profile["status"], "active")
            self.assertEqual(profile["activation"]["activated_by"], "owner@example.test")
            with contextlib.redirect_stdout(io.StringIO()):
                second = cli.main([
                    "route-compile", "--case", str(case_path), "--policy", str(policy_path),
                    "--out", str(out), "--activate-by", "owner@example.test",
                ])
            self.assertEqual(second, 2)
            self.assertEqual(profile, json.loads(out.read_text(encoding="utf-8")))

    def test_mcp_is_always_a_read_only_draft(self):
        self.assertEqual(len(mcp_server.TOOLS), 8)
        with tempfile.TemporaryDirectory() as tmp:
            case_path = Path(tmp) / "bench.json"
            case_path.write_text(json.dumps(benchmark()), encoding="utf-8")
            response = mcp_server.call_tool("verovo_compile_routing_profile", {
                "case": str(case_path), "policy": policy(), "activate_by": "must-not-be-used",
            })
            via_optimize = mcp_server.call_tool("verovo_optimize", {
                "case": str(case_path), "policy": policy(), "activate_by": "must-not-be-used",
            })
        self.assertFalse(response.get("isError", False))
        self.assertFalse(via_optimize.get("isError", False))
        self.assertEqual(json.loads(via_optimize["content"][0]["text"]), json.loads(response["content"][0]["text"]))
        profile = json.loads(response["content"][0]["text"])
        self.assertEqual(profile["status"], "draft")
        self.assertIsNone(profile["activation"]["activated_by"])
        self.assertFalse(profile["activation"]["production_config_overwritten"])


class RoutingControlSimulationTest(unittest.TestCase):
    def setUp(self):
        self.profile = optimization.compile_routing_profile(benchmark(), policy())

    def test_every_anomaly_leaves_a_deterministic_receipt(self):
        config = self.profile["configurations"][1]
        candidate = config["candidates"][0]["candidate_id"]
        events = [
            ("cost_overrun", {"candidate_id": candidate, "cost_minor": 101, "latency_ms": 1, "retry_count": 0}),
            ("timeout", {"candidate_id": candidate, "cost_minor": 1, "latency_ms": 30001, "retry_count": 0}),
            ("retry_exhausted", {"candidate_id": candidate, "cost_minor": 1, "latency_ms": 1, "retry_count": 1}),
            ("uncertified_tool", {"candidate_id": "unknown", "cost_minor": 1, "latency_ms": 1, "retry_count": 0}),
        ]
        for trigger, event in events:
            with self.subTest(trigger=trigger):
                result = budget_control.simulate_routing_control(
                    self.profile, config["configuration_id"], [dict(event, event_id=trigger)])
                self.assertEqual(result["status"], "FALLBACK")
                self.assertEqual(result["final_configuration_id"], "restricted_low_cost")
                receipt = result["control_receipts"][0]
                self.assertEqual(receipt["trigger"], trigger)
                self.assertEqual(receipt["fallback_configuration_id"], "restricted_low_cost")
                self.assertFalse(receipt["external_runtime_contacted"])

    def test_base_config_safe_rejects_and_valid_event_allows(self):
        base = self.profile["configurations"][0]
        candidate = base["candidates"][0]["candidate_id"]
        rejected = budget_control.simulate_routing_control(
            self.profile, base["configuration_id"],
            [{"event_id": "over", "candidate_id": candidate, "cost_minor": 101,
              "latency_ms": 1, "retry_count": 0}])
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(rejected["control_receipts"][0]["action"], "safe_reject")
        allowed = budget_control.simulate_routing_control(
            self.profile, base["configuration_id"],
            [{"event_id": "ok", "candidate_id": candidate, "cost_minor": 1,
              "latency_ms": 1, "retry_count": 0}])
        self.assertEqual(allowed["status"], "ALLOWED")
        self.assertEqual(len(allowed["accepted_events"]), 1)
        self.assertFalse(allowed["production_config_changed"])


if __name__ == "__main__":
    unittest.main()
