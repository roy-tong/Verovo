"""Structural architecture invariants for Verovo healthcheck.

Prevents regressions of broken ledger CLI bridge targets, MCP schema/version
drift, and bare Banker's-rounding `.quantize()` calls.
"""
from __future__ import annotations

import ast
import contextlib
import io
import unittest
from pathlib import Path

from verovo_healthcheck import __version__, ledger_bridge, mcp_server, telemetry_adapter


class HealthcheckArchitectureInvariantsTest(unittest.TestCase):
    def test_ledger_bridge_commands_exist_in_buyer_ledger_cli(self):
        cli_mod = ledger_bridge._load_ledger_cli()
        if cli_mod is None:
            self.skipTest("buyer_ledger not present")
        parser = cli_mod.build_parser()
        subparsers = [a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict)]
        self.assertTrue(subparsers)
        target_cmds = set(subparsers[0].choices.keys())
        # Every forwarded command (except prefix 'ledger' and rewritten alias 'usage-replay') must exist.
        direct = ledger_bridge.LEDGER_COMMANDS - {"ledger", "usage-replay"}
        missing = direct - target_cmds
        self.assertEqual(set(), missing, f"LEDGER_COMMANDS missing in buyer_ledger.cli: {missing}")
        self.assertIn("usage", target_cmds)

    def test_ledger_bridge_usage_replay_alias_and_usage_both_work(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc1 = ledger_bridge.maybe_dispatch(["usage-replay", "--help"])
            rc2 = ledger_bridge.maybe_dispatch(["usage", "replay", "--help"])
        self.assertEqual(0, rc1)
        self.assertEqual(0, rc2)

    def test_mcp_telemetry_source_enum_and_version_ssot(self):
        tool = next(t for t in mcp_server.TOOLS if t["name"] == "verovo_telemetry_import")
        declared_sources = tool["inputSchema"]["properties"]["source"]["enum"]
        self.assertEqual(list(telemetry_adapter.PARSERS.keys()), declared_sources)

        init_resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(__version__, init_resp["result"]["serverInfo"]["version"])

    def test_no_bare_quantize_without_explicit_rounding_in_healthcheck(self):
        root = Path(mcp_server.__file__).resolve().parent
        violations = []
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "quantize"):
                    has_rounding = len(node.args) >= 2 or any(kw.arg == "rounding" for kw in node.keywords)
                    if not has_rounding:
                        violations.append(f"{path.name}:{node.lineno}")
        self.assertEqual([], violations, f"Bare .quantize() without explicit rounding: {violations}")


if __name__ == "__main__":
    unittest.main()
