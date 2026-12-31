"""Packaging invariants, root directory whitelist and CLI/JSON golden snapshots."""
from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HC = REPO / "healthcheck"
sys.path.insert(0, str(HC))
sys.path.insert(0, str(REPO / "buyer-ledger"))

GOLDEN_PATH = HC / "tests" / "fixtures" / "golden_contract_snapshot.json"

ROOT_DIRS = frozenset([
    ".github", "archive", "assets", "benchmark", "bundles", "buyer-ledger", "campaigns",
    "conformance", "design-rationale", "docs", "examples", "experiments", "extensions",
    "fixtures", "healthcheck", "kernel-rs", "lab", "product", "profiles", "proposals",
    "reference", "registry", "reports", "schemas", "scripts", "sdk", "skills",
    "standard", "tests", "website", "whitepaper",
])
ROOT_FILES = frozenset([
    ".gitattributes", ".gitignore", "AGENTS.md", "CHANGELOG.md", "CI-DISCIPLINE.md",
    "CITATION.cff", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "GITHUB_LAUNCH.md",
    "GOVERNANCE.md", "LEGACY-MIGRATION.md", "LICENSE", "MANIFEST.in", "README.md",
    "README.zh-CN.md", "RECONCILE.md", "ROADMAP.md", "SECURITY.md", "action.yml",
    "llms.txt", "pyproject.toml", "setup.py", "verify_vectors.py",
    "verovo-demo-report.html", "verovo-report.html",
])
IGNORED_LOCAL_DIR_NAMES = frozenset({
    ".git", ".venv", "venv", "build", "dist", "verovo.egg-info", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", "__pycache__",
})

MONEY_INTEGER_MODULES = (
    HC / "verovo_healthcheck" / "canonical_finance.py",
    HC / "verovo_healthcheck" / "pool_settle.py",
    REPO / "buyer-ledger" / "buyer_ledger" / "period_recalculation.py",
)


def load_setup_namespace():
    """Extract pure helper functions/constants from setup.py without importing setuptools."""
    tree = ast.parse((REPO / "setup.py").read_text(encoding="utf-8"), filename=str(REPO / "setup.py"))
    body = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            body.append(node)
        elif isinstance(node, ast.ImportFrom):
            if node.module and not node.module.startswith("setuptools"):
                body.append(node)
        elif isinstance(node, (ast.Assign, ast.FunctionDef)):
            body.append(node)
    module_ast = ast.Module(body=body, type_ignores=[])
    ast.fix_missing_locations(module_ast)
    ns = {"__file__": str(REPO / "setup.py"), "__name__": "verovo_setup_probe"}
    exec(compile(module_ast, str(REPO / "setup.py"), "exec"), ns)
    return ns


def build_contract_snapshot() -> dict:
    from verovo_healthcheck import cli, mcp_server, review as review_mod, share

    parser = cli.build_parser()
    sub_actions = [
        action for action in parser._subparsers._group_actions  # type: ignore[union-attr]
        if isinstance(action, argparse._SubParsersAction)
    ]
    choices = sub_actions[0].choices
    cli_commands = {
        name: sorted({opt for act in subparser._actions for opt in act.option_strings})
        for name, subparser in sorted(choices.items())
    }

    sample_path = Path(review_mod.__file__).resolve().parent / "demo" / "buyer-review.json"
    result = review_mod.evaluate(sample_path, synthetic=True)
    review_sample = {
        "schema_version": result["schema_version"],
        "kind": result["kind"],
        "workflow": result["workflow"],
        "lanes": result["lanes"],
        "criteria": [
            {"id": row["id"], "lane": row["lane"], "operator": row["operator"], "verdict": row["verdict"]}
            for row in result["criteria"]
        ],
    }
    mcp_names = sorted(tool["name"] for tool in mcp_server.TOOLS)
    return {
        "cli_command_names": sorted(choices.keys()),
        "cli_command_flags": cli_commands,
        "review_sample_contract": review_sample,
        "share_summary_allowed_keys": sorted(share.ALLOWED_KEYS),
        "mcp_tool_names": mcp_names,
        "mcp_tool_count": len(mcp_names),
    }


class PackagingAndGovernanceTests(unittest.TestCase):
    def test_root_directory_and_file_whitelist_ratchet(self):
        self.assertTrue((REPO / "conformance").is_dir(), "test requires git source checkout")
        current_dirs = {p.name for p in REPO.iterdir() if p.is_dir() and p.name not in IGNORED_LOCAL_DIR_NAMES and not p.name.endswith(".egg-info")}
        current_files = {
            p.name for p in REPO.iterdir()
            if (p.is_file() or p.is_symlink()) and p.name != ".git"
        }
        self.assertEqual(set(), current_dirs - ROOT_DIRS, "unregistered root directories added")
        self.assertEqual(set(), current_files - ROOT_FILES, "unregistered root files added")
        html_files = {p.name for p in REPO.glob("*.html")}
        self.assertEqual({"verovo-demo-report.html", "verovo-report.html"}, html_files)
        self.assertEqual(set(), {p.name for p in REPO.glob("*.command")})

    def test_pyproject_classifiers_cover_3_9_to_3_13(self):
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        for minor in (9, 10, 11, 12, 13):
            self.assertIn('"Programming Language :: Python :: 3.%d"' % minor, text)
        self.assertIn('requires-python = ">=3.9"', text)

    def test_setup_binary_path_and_rust_gate_logic(self):
        ns = load_setup_namespace()
        self.assertEqual(
            Path("/tmp/cbuild") / "x86_64-unknown-linux-musl" / "release" / "verovo-kernel",
            ns["kernel_binary_path"](REPO / "kernel-rs", {
                "CARGO_TARGET_DIR": "/tmp/cbuild",
                "CARGO_BUILD_TARGET": "x86_64-unknown-linux-musl",
            }),
        )
        path_default = ns["kernel_binary_path"](REPO / "kernel-rs", {})
        self.assertEqual(REPO / "kernel-rs" / "target" / "release", path_default.parent)
        self.assertFalse(ns["rust_available"]({"VEROVO_SKIP_RUST_BUILD": "1"}))

    def test_no_float_calls_in_integer_money_modules(self):
        for path in MONEY_INTEGER_MODULES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
                    self.fail("float() is forbidden in integer-minor money kernel %s:%d" % (path.name, node.lineno))

    def test_golden_cli_and_json_contract_snapshot(self):
        current = build_contract_snapshot()
        if os.environ.get("VEROVO_UPDATE_GOLDEN_SNAPSHOT") == "1":
            GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
            GOLDEN_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        expected = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        self.assertEqual(expected, current, "CLI or JSON contract snapshot drifted; update golden intentionally")


if __name__ == "__main__":
    unittest.main()
