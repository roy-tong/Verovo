"""Upstream regression vector tests: codeburn #1264 and claude-hud #758."""
import importlib.util
import json
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

from _support import REPO_ROOT

ROOT = Path(REPO_ROOT)
sys.path.insert(0, str(ROOT / "healthcheck"))
from verovo_healthcheck import claude, codex  # noqa: E402

CODEBURN_DIR = ROOT / "conformance" / "external" / "codeburn-missing-cumulative-001"
CLAUDE_HUD_DIR = ROOT / "conformance" / "external" / "claude-hud-1h-cache-write-001"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCodeburnMissingCumulativeVector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = _load(CODEBURN_DIR / "check_expected.py", "codeburn_ref_check")

    def test_standalone_checker_passes(self):
        proc = subprocess.run([sys.executable, str(CODEBURN_DIR / "check_expected.py")],
                              capture_output=True, text=True, cwd="/")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        out = json.loads(proc.stdout)
        self.assertTrue(out["ok"])
        main_check = next(c for c in out["checks"] if c["file"] == "rollout.jsonl")
        self.assertEqual(main_check["computed"], {
            "expected_calls": 9, "input_tokens_non_cached": 796,
            "cached_input_tokens": 0, "output_tokens": 144, "unique_deduplication_keys": 9,
        })

    def test_cumulative_zero_and_sentinel_and_reread_rules(self):
        lines = [
            json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": 10, "output_tokens": 2},
                "total_token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}}}),
        ]
        # First finite total_tokens=0 is kept (prev starts None); second equal total 0 skipped.
        second = dict(json.loads(lines[0]))
        second["timestamp"] = "2026-09-01T10:00:05Z"
        second["payload"] = {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": 20, "output_tokens": 4},
            "total_token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}}
        rows = lines + [json.dumps(second)]
        numbered = [(1, rows[0]), (2, rows[1])]
        shared = set()
        p = self.ref.TokenCountParser(str(CODEBURN_DIR / "virtual-zero.jsonl"), seen_keys=shared)
        first_run = p.feed_lines(numbered)
        self.assertEqual(len(first_run), 1)
        # Same-file re-read with a fresh parser but shared seen_keys dedups on record position.
        p2 = self.ref.TokenCountParser(str(CODEBURN_DIR / "virtual-zero.jsonl"), seen_keys=shared)
        self.assertEqual(p2.feed_lines(numbered), [])
        # Non-finite / bool / negative cumulative values are treated as missing identity.
        self.assertFalse(self.ref.reports_cumulative(True))
        self.assertFalse(self.ref.reports_cumulative(float("nan")))
        self.assertFalse(self.ref.reports_cumulative(-5))
        self.assertFalse(self.ref.reports_cumulative(None))
        self.assertTrue(self.ref.reports_cumulative(0))

    def test_verovo_own_codex_parser_boundary(self):
        rec = codex.parse_session(str(CODEBURN_DIR / "rollout.jsonl"))
        # Verovo counts tool function_calls in rec.calls, not token_count model requests.
        self.assertEqual(len(rec.calls), 0)
        self.assertEqual(len(rec.tokens), 2)
        self.assertTrue(rec.token_invalid)
        self.assertEqual(len(rec.anomalies), 10)
        self.assertEqual(len(set(s.line for s in rec.tokens)), 2)


class TestClaudeHudOneHourCacheVector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = _load(CLAUDE_HUD_DIR / "check_expected.py", "claude_hud_ref_check")

    def test_standalone_checker_passes(self):
        proc = subprocess.run([sys.executable, str(CLAUDE_HUD_DIR / "check_expected.py")],
                              capture_output=True, text=True, cwd="/")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        out = json.loads(proc.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(Decimal(out["session"]["cache_creation_usd"]), Decimal("16.65"))
        self.assertEqual(Decimal(out["session"]["pre_fix_cache_creation_usd"]), Decimal("11.25"))

    def test_explicit_zero_published_write_rate_preserved(self):
        got = self.ref.estimate_cost(
            {"inputTokens": 0, "outputTokens": 0, "cacheCreationTokens": 1000000,
             "cacheReadTokens": 0, "cacheCreationOneHourTokens": 500000},
            {"input_usd_per_million": "3", "output_usd_per_million": "15",
             "cache_write_usd_per_million": "0", "cache_read_usd_per_million": None},
        )
        self.assertEqual(Decimal(got["cache_creation_usd"]), Decimal("0"))

    def test_verovo_own_claude_parser_boundary(self):
        rec = claude.parse_session(str(CLAUDE_HUD_DIR / "transcript.jsonl"))
        # Per-request Claude usage is not promoted to session-cumulative snapshots.
        self.assertEqual(len(rec.tokens), 0)
        self.assertTrue(any("UNPROVABLE by surface" in a for a in rec.anomalies))


if __name__ == "__main__":
    unittest.main()
