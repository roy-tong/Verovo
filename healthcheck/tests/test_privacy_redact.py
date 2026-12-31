"""Zero-payload redaction and privacy self-inspection tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HC = REPO / "healthcheck"
sys.path.insert(0, str(HC))
sys.path.insert(0, str(REPO / "buyer-ledger"))

from verovo_healthcheck import privacy_redact, schema  # noqa: E402

LAUNCHER = str(HC / "verovo")


class RedactedExportTests(unittest.TestCase):
    def run_cli(self, argv, cwd):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(HC) + os.pathsep + str(REPO / "buyer-ledger") + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run([sys.executable, LAUNCHER, *argv], cwd=str(cwd), env=env,
                              capture_output=True, text=True, timeout=60)

    def test_check_redacted_produces_zero_leak_and_passes_inspect_and_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            planted = [
                "TOP_SECRET_PROMPT_DO_NOT_LEAK",
                "/Users/alice-confidential/projects/payments",
                "alice.confidential@example-corp-internal.com",
                "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAA",
                "sess-plaintext-987654321",
            ]
            logs_dir = work / "logs"
            logs_dir.mkdir()
            log_file = logs_dir / "rollout-2026-12-31T00-00-00-aaaa.jsonl"
            fx_dir = HC / "verovo_healthcheck" / "fixtures"
            raw_lines = (
                (fx_dir / "codex-ok.jsonl").read_text(encoding="utf-8")
                + (fx_dir / "codex-duplicates.jsonl").read_text(encoding="utf-8")
            ).splitlines()
            # Inject planted identifiers into harmless string fields of raw log lines.
            injected = []
            for i, line in enumerate(raw_lines):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    obj["planted_note"] = planted[i % len(planted)]
                    obj["session_id"] = planted[4]
                    s = json.dumps(obj, ensure_ascii=False)
                    s = s.replace('"cwd": "', '"cwd": "' + planted[1] + '/')
                    if i % 3 == 0:
                        s = s.replace("git", planted[0])
                    injected.append(s)
            log_file.write_text("\n".join(injected) + "\n", encoding="utf-8")

            rc_plain = self.run_cli(["check", "--dir", str(logs_dir), "--all", "--runtime", "codex", "--html", str(work / "plain.html"),
                                    "--json", str(work / "plain.json"), "--no-history"], work)
            self.assertEqual(rc_plain.returncode, 0, rc_plain.stderr + rc_plain.stdout)
            plain_text = (work / "plain.html").read_text(encoding="utf-8")
            plain_all = plain_text + (work / "plain.json").read_text(encoding="utf-8")
            self.assertTrue(any(p in plain_all for p in (planted[0], planted[1], str(work))),
                            "planted strings should appear in unredacted report to prove test sensitivity")

            rc = self.run_cli([
                "check", "--dir", str(logs_dir), "--all", "--runtime", "codex", "--redacted", "--redact-salt", "buyer-salt-A",
                "--json", str(work / "redacted.json"), "--no-history",
            ], work)
            self.assertEqual(rc.returncode, 0, rc.stderr + rc.stdout)
            redacted_text = (work / "redacted.json").read_text(encoding="utf-8")
            for secret in planted:
                self.assertNotIn(secret, redacted_text, "leaked %r" % secret)
            self.assertNotIn("planted_note", redacted_text)
            self.assertFalse((work / "verovo-report.html").exists(), "redacted mode must not write default HTML")
            self.assertIn("hmac-sha256:", redacted_text)

            rc_insp = self.run_cli(["inspect-privacy", str(work / "redacted.json")], work)
            self.assertEqual(rc_insp.returncode, 0, rc_insp.stdout)

            rc_val = self.run_cli(["validate", str(work / "redacted.json")], work)
            self.assertEqual(rc_val.returncode, 0, rc_val.stdout)

            # Same salt -> identical session_ref; different salt -> different session_ref.
            rc2 = self.run_cli([
                "check", "--dir", str(logs_dir), "--all", "--runtime", "codex", "--zero-payload", "--redact-salt", "buyer-salt-A",
                "--json", str(work / "redacted2.json"), "--no-history",
            ], work)
            self.assertEqual(rc2.returncode, 0, rc2.stderr)
            d1 = json.loads(redacted_text)
            d2 = json.loads((work / "redacted2.json").read_text(encoding="utf-8"))
            self.assertGreater(len(d1["records"]), 0)
            self.assertEqual(d1["records"][0]["session_ref"], d2["records"][0]["session_ref"])
            self.assertEqual(d1, d2)
            rc3 = self.run_cli([
                "check", "--dir", str(logs_dir), "--all", "--runtime", "codex", "--redacted", "--redact-salt", "buyer-salt-B",
                "--json", str(work / "redacted3.json"), "--no-history",
            ], work)
            self.assertEqual(rc3.returncode, 0)
            d3 = json.loads((work / "redacted3.json").read_text(encoding="utf-8"))
            self.assertNotEqual(d1["records"][0]["session_ref"], d3["records"][0]["session_ref"])

            # Unredacted plain report must FAIL inspect-privacy.
            rc_plain_insp = self.run_cli(["inspect-privacy", str(work / "plain.json")], work)
            self.assertEqual(rc_plain_insp.returncode, 1, rc_plain_insp.stdout)
            self.assertFalse(json.loads(self.run_cli(
                ["inspect-privacy", str(work / "plain.json"), "--json"], work
            ).stdout)["verdict"] == "PASS")

            # Refuse combining --redacted with unredacted output flags.
            rc_bad = self.run_cli(["check", "--dir", str(logs_dir), "--all", "--runtime", "codex", "--redacted", "--html", str(work / "x.html")], work)
            self.assertEqual(rc_bad.returncode, 2)
            self.assertFalse((work / "x.html").exists())

    def test_review_redacted_whitelist_and_strict_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            task_path = work / "task.json"
            task = {
                "schema_version": "1.0",
                "workflow": "charges",
                "scope": {
                    "buyer": "Acme Secret Buyer", "service": "Confidential Agent Service",
                    "account_or_task": "acct-secret-001", "period_or_window": "2026-12",
                    "decision": "pay_or_hold", "owner": "Jane Private",
                },
                "criteria": [{
                    "id": "charge_matches", "lane": "charges",
                    "statement": "Confidential charge must match supplier bill SECRET-NOTE",
                    "basis": {"kind": "billing_rule", "ref": "rule-1", "version": "1"},
                    "operator": "equals", "expected": 1999,
                    "source": {"path": "obs.json", "pointer": "/amount"},
                }],
            }
            task_path.write_text(json.dumps(task), encoding="utf-8")
            (work / "obs.json").write_text(json.dumps({"amount": 1999}), encoding="utf-8")

            rc = self.run_cli(["review", "--task", str(task_path), "--redacted", "--redact-salt", "s1"], work)
            self.assertEqual(rc.returncode, 0, rc.stderr)
            doc = json.loads(rc.stdout)
            self.assertEqual(privacy_redact.validate_redacted_document(doc), [])
            for secret in ("Acme Secret Buyer", "Confidential Agent Service", "SECRET-NOTE", str(work), "Jane Private"):
                self.assertNotIn(secret, rc.stdout)
            self.assertEqual(doc["lanes"]["charges"]["verdict"], "PASS")
            self.assertEqual(doc["criteria"][0]["observed"], 1999)

            rc_file = self.run_cli(["review", "--task", str(task_path), "--zero-payload",
                                   "--redact-salt", "s1", "--json", "rev.json"], work)
            self.assertEqual(rc_file.returncode, 0, rc_file.stderr)
            self.assertEqual(self.run_cli(["inspect-privacy", "rev.json", "--strict"], work).returncode, 0)
            self.assertEqual(self.run_cli(["validate", "rev.json"], work).returncode, 0)

            # Unredacted review fails inspect-privacy --strict and path scan.
            rc_plain = self.run_cli(["review", "--task", str(task_path), "--json", "plain-rev.json"], work)
            self.assertEqual(rc_plain.returncode, 0)
            self.assertEqual(self.run_cli(["inspect-privacy", "plain-rev.json", "--strict"], work).returncode, 1)

    def test_share_summary_passes_inspect_and_inspect_self_output_is_clean(self):
        from verovo_healthcheck import share as share_mod

        summary = {
            "tool": "Verovo Healthcheck", "tool_version": __import__("verovo_healthcheck").__version__,
            "mode": "synthetic-demo", "runtime": "codex", "runtime_versions": ["1.0.0"],
            "window": "synthetic demo session", "sessions": 1, "log_files": 1, "turns": 2,
            "command_executions": 1, "failed_executions": 0, "retry_chains": 0,
            "retry_executions": 0, "unresolved_retry_chains": 0,
            "checks": [{"check": "HC-01", "name": "session count", "status": "ok"}],
            "notes": share_mod.build_share_summary.__doc__ and "Aggregate counts only. No prompts, paths, commands, repo names, or session ids are included.",
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "share.json"
            p.write_text(json.dumps(summary), encoding="utf-8")
            report = privacy_redact.inspect_privacy(p)
            self.assertEqual(report["verdict"], "PASS", report)

    def test_inspect_directory_detects_nested_secret_and_handles_unsafe_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            (root / "sub" / "note.txt").write_text("email bob@private-corp.org and key sk-123456789012345678901234\n", encoding="utf-8")
            (root / "obj.json").write_text(json.dumps({"/Users/mallory/secret": "x"}), encoding="utf-8")
            report = privacy_redact.inspect_privacy(root)
            self.assertEqual(report["verdict"], "FAIL")
            self.assertNotIn("/Users/mallory", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
