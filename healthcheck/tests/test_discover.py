import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _support

from verovo_healthcheck import discover


class RuntimeDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_explicit_codex_discovery_filters_filename_dates(self):
        sessions = self.root / "sessions"
        sessions.mkdir()
        old = sessions / "rollout-2026-01-01T10-00-00-abc.jsonl"
        current = sessions / "rollout-2026-11-01T10-00-00-def.jsonl"
        other = sessions / "notes.jsonl"
        for path in (old, current, other):
            path.write_text("", encoding="utf-8")
        result = discover.discover(
            explicit_dir=str(sessions), since=discover.parse_date("2026-11-01"))
        self.assertEqual([str(current)], result.selected_files())
        self.assertEqual(1, len(result.runtimes))
        self.assertNotIn(str(other), result.selected_files())

    def test_inventory_lists_every_runtime_with_inspectable_range(self):
        home = self.root / "home"
        codex = home / ".codex" / "sessions" / "2026" / "11" / "01"
        claude = home / ".claude" / "projects" / "project"
        codex.mkdir(parents=True)
        claude.mkdir(parents=True)
        codex_file = codex / "rollout-2026-11-01T10-00-00-abc.jsonl"
        claude_file = claude / "session-1.jsonl"
        codex_file.write_text("", encoding="utf-8")
        claude_file.write_text("", encoding="utf-8")
        with patch.dict(os.environ, {"HOME": str(home)}):
            inventory = discover.inventory(scan_all=True)
        self.assertEqual("verovo.runtime-inventory/1", inventory["schema"])
        self.assertEqual(2, len(inventory["runtimes"]))
        by_runtime = {row["runtime"]: row for row in inventory["runtimes"]}
        self.assertEqual(1, by_runtime["codex"]["file_count"])
        self.assertEqual(1, by_runtime["claude"]["file_count"])
        self.assertTrue(by_runtime["codex"]["earliest"])
        self.assertTrue(by_runtime["claude"]["latest"])
        self.assertEqual("discovered", by_runtime["codex"]["status"])

    def test_sources_check_analyzes_each_discovered_runtime(self):
        home = self.root / "home"
        codex = home / ".codex" / "sessions"
        claude = home / ".claude" / "projects" / "project"
        codex.mkdir(parents=True)
        claude.mkdir(parents=True)
        fixtures = Path(__file__).parent.parent / "verovo_healthcheck" / "fixtures"
        (codex / "rollout-2026-11-01T10-00-00-abc.jsonl").write_bytes(
            (fixtures / "codex-ok.jsonl").read_bytes())
        (claude / "session-1.jsonl").write_bytes(
            (fixtures / "claude-ok.jsonl").read_bytes())
        prefix = self.root / "source-report"
        env = dict(os.environ, HOME=str(home))
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).parents[1] / "verovo"),
             "sources", "--check", "--all", "--no-history",
             "--out-prefix", str(prefix)],
            cwd=Path(__file__).parents[1], env=env, text=True, capture_output=True)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertTrue(Path(str(prefix) + "-codex.json").is_file())
        self.assertTrue(Path(str(prefix) + "-claude.json").is_file())
        self.assertIn("Codex", completed.stdout)
        self.assertIn("Claude Code", completed.stdout)

    def test_empty_codex_directory_does_not_hide_claude_sessions(self):
        home = self.root / "home"
        codex = home / ".codex" / "sessions"
        claude = home / ".claude" / "projects" / "project"
        codex.mkdir(parents=True)
        claude.mkdir(parents=True)
        session = claude / "session-1.jsonl"
        session.write_text("", encoding="utf-8")
        with patch.dict(os.environ, {"HOME": str(home)}):
            result = discover.discover(scan_all=True)
        self.assertEqual([str(session)], result.selected_files())
        self.assertEqual("claude", result.primary().runtime)


if __name__ == "__main__":
    unittest.main()
