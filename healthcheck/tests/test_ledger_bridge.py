"""Tests for unified `verovo` -> `buyer_ledger` CLI dispatch."""

import contextlib
import io
import json
import unittest
from unittest import mock

from verovo_healthcheck import cli, ledger_bridge


class LedgerBridgeTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_no_subcommand_collisions_with_healthcheck_parser(self):
        parser = cli.build_parser()
        subparsers = [
            action for action in parser._actions
            if hasattr(action, "choices") and isinstance(action.choices, dict)
        ]
        self.assertTrue(subparsers)
        hc_commands = set(subparsers[0].choices.keys())
        self.assertEqual(set(), ledger_bridge.LEDGER_COMMANDS & hc_commands)

    def test_non_ledger_command_returns_none(self):
        self.assertIsNone(ledger_bridge.maybe_dispatch([]))
        self.assertIsNone(ledger_bridge.maybe_dispatch(["review", "--sample"]))

    def test_dispatch_verovo_contract(self):
        rc, out, err = self._run(["contract"])
        self.assertEqual(0, rc, err)
        data = json.loads(out)
        self.assertEqual("verovo.delivery-contract/1", data["schema"])

        rc2, out2, err2 = self._run(["contract", "show"])
        self.assertEqual(0, rc2, err2)
        self.assertEqual(data, json.loads(out2))

    def test_dispatch_verovo_ledger_prefix(self):
        rc, out, err = self._run(["ledger", "catalog", "summary"])
        self.assertEqual(0, rc, err)
        data = json.loads(out)
        self.assertIn("total", data)
        self.assertGreater(data["total"], 0)

    def test_dispatch_verovo_close_help(self):
        rc, out, err = self._run(["close", "--help"])
        self.assertEqual(0, rc, err)
        self.assertIn("init", out)
        self.assertIn("ingest", out)

    def test_missing_buyer_ledger_reports_install_hint(self):
        with mock.patch.object(ledger_bridge, "_load_ledger_cli", return_value=None):
            rc, out, err = self._run(["contract"])
        self.assertEqual(2, rc)
        self.assertEqual("", out)
        self.assertIn("verovo-buyer-ledger", err)


if __name__ == "__main__":
    unittest.main()
