from __future__ import annotations

import importlib.util
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "_pypi_project_gate", str(ROOT / "scripts" / "check_pypi_project.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PyPIProjectGateTest(unittest.TestCase):
    def test_missing_project_is_a_named_blocker(self):
        module = _load()
        error = urllib.error.HTTPError(
            "https://pypi.org/pypi/x/json", 404, "not found", {}, io.BytesIO(b""))
        with mock.patch.object(module.urllib.request, "urlopen", side_effect=error):
            result = module.check("verovo-buyer-ledger")
        self.assertFalse(result["exists"])
        self.assertEqual(404, result["status"])
        self.assertIn("pending trusted publisher", result["message"])

    def test_existing_project_reports_latest_version(self):
        module = _load()
        payload = json.dumps({"info": {"version": "1.12.2"}}).encode()
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = payload
        with mock.patch.object(module.urllib.request, "urlopen", return_value=response):
            result = module.check("verovo")
        self.assertTrue(result["exists"])
        self.assertEqual("1.12.2", result["version"])


if __name__ == "__main__":
    unittest.main()
