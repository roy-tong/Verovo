"""Offline regression tests for conformance/runners/run_external_fixture_004_005.py.

Pins the three false-green / binding defects found on 2026-12-24:
- --live must never silently verify with pinned keys and exit 0 after a live
  fetch failure, missing fixture kid, or key substitution;
- M1–M4 negative controls must gate the process exit code (M4 previously
  neither updated `ok` nor counted in `fails` because "M*" was excluded);
- JWS verification must bind the SIGNED protected header (kid, alg=EdDSA) and
  raw payload bytes, not the fixture's untrusted mirror fields.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "conformance" / "runners" / "run_external_fixture_004_005.py"

_spec = importlib.util.spec_from_file_location("run_external_fixture_004_005", RUNNER)
runner = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("run_external_fixture_004_005", runner)
_spec.loader.exec_module(runner)

KID_OCT = "M7sdUOF3EzVslv1FGXAMzaA2BgBMMzSaqZRY-SNG2rI"


def make_jws(priv, header: dict, payload: dict) -> str:
    h = runner.b64u(runner.canonical(header))
    p = runner.b64u(runner.canonical(payload))
    sig = priv.sign(f"{h}.{p}".encode("ascii"))
    return f"{h}.{p}.{runner.b64u(sig)}"


class ExternalFixtureRunnerTests(unittest.TestCase):
    def setUp(self):
        runner.RESULTS.clear()

    def tearDown(self):
        runner.RESULTS.clear()

    def run_main(self, argv, fetcher=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.main(argv, fetcher=fetcher)
        return rc, buf.getvalue()

    def copy_fixture_dirs(self, tmp: str):
        tmp_path = Path(tmp)
        v4 = tmp_path / "v004"
        v5 = tmp_path / "v005"
        shutil.copytree(runner.V004, v4)
        shutil.copytree(runner.V005, v5)
        return v4, v5

    def test_offline_default_never_calls_network_and_passes(self):
        def forbidden(url):
            raise AssertionError("offline mode must not call network")

        rc, out = self.run_main([], fetcher=forbidden)
        self.assertEqual(rc, 0, out[-500:])
        self.assertIn("ALL PASS", out)
        self.assertIn("[INFO] BNDRY", out)
        self.assertNotIn("[FAIL] BNDRY", out)

    def test_live_fetch_failure_fails_closed_not_pinned_fallback(self):
        def boom(url):
            raise urllib.error.URLError("simulated network down")

        rc, out = self.run_main(["--live"], fetcher=boom)
        self.assertEqual(rc, 1)
        self.assertIn("LIVE1", out)
        by_id = {r[0]: r for r in runner.RESULTS}
        self.assertFalse(by_id["LIVE1"][2])
        self.assertFalse(by_id["A1"][2])
        self.assertFalse(by_id["B1"][2])

    def test_live_directory_missing_oct_key_fails_a1_and_live1(self):
        def empty_dir(url):
            return {"keys": []}

        rc, _ = self.run_main(["--live"], fetcher=empty_dir)
        self.assertEqual(rc, 1)
        by_id = {r[0]: r for r in runner.RESULTS}
        self.assertFalse(by_id["LIVE1"][2])
        self.assertFalse(by_id["A1"][2])
        self.assertFalse(by_id["B1"][2])
        self.assertIn(KID_OCT, by_id["LIVE1"][3])

    def test_live_directory_key_substitution_under_same_kid_fails(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        other_pub = Ed25519PrivateKey.generate().public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw)

        def substituted(url):
            doc = json.loads((runner.V004 / "key-directory-fetched-20261016.json").read_text())
            for jwk in doc["keys"]:
                if jwk["kid"] == KID_OCT:
                    jwk["x"] = runner.b64u(other_pub)
            return doc

        rc, _ = self.run_main(["--live"], fetcher=substituted)
        self.assertEqual(rc, 1)
        by_id = {r[0]: r for r in runner.RESULTS}
        self.assertFalse(by_id["LIVE1"][2])
        self.assertIn(KID_OCT, by_id["LIVE1"][3].split("mismatch_vs_pinned=")[1].split(",")[0])
        self.assertFalse(by_id["A1"][2])

    def test_live_directory_with_active_and_retired_keys_passes_live_only(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        def full_live(url):
            pinned_doc = json.loads((runner.V004 / "key-directory-fetched-20261016.json").read_text())
            jwk = dict(pinned_doc["keys"][0])
            keys = list(pinned_doc["keys"])
            for _ in range(2):
                extra = dict(jwk)
                from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

                extra["x"] = runner.b64u(
                    Ed25519PrivateKey.generate().public_key().public_bytes(
                        Encoding.Raw, PublicFormat.Raw))
                extra["kid"] = runner.rfc7638_thumbprint(extra)
                keys.append(extra)
            return {"keys": keys}

        rc, out = self.run_main(["--live"], fetcher=full_live)
        self.assertEqual(rc, 0, out[-800:])
        self.assertTrue(all(r[2] for r in runner.RESULTS))

    def test_jws_verify_enforces_expected_kid_and_alg_even_with_valid_signature(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        priv = Ed25519PrivateKey.generate()
        pub = priv.public_key()
        tok = make_jws(priv, {"alg": "EdDSA", "kid": "kid-A"}, {"amount": 1})
        self.assertTrue(runner.jws_verify(tok, pub, "kid-A"))
        self.assertFalse(runner.jws_verify(tok, pub, "kid-B"))

        wrong_alg = make_jws(priv, {"alg": "none", "kid": "kid-A"}, {"amount": 1})
        self.assertFalse(runner.jws_verify(wrong_alg, pub, "kid-A"))

    def test_decoded_payload_or_mirror_tamper_breaks_jws_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            v4, _ = self.copy_fixture_dirs(tmp)
            fx_path = v4 / "agentmeasure_iwasinnam_join_fixture_004.json"
            fx = json.loads(fx_path.read_text())
            fx["crossing_receipts"][0]["decoded_payload"]["pipe_usd"] = 999
            fx["session_receipt"]["jws_header"]["kid"] = "spoofed-kid"
            fx_path.write_text(json.dumps(fx))

            old_v4 = runner.V004
            runner.V004 = v4
            try:
                rc, _ = self.run_main([])
            finally:
                runner.V004 = old_v4
            self.assertEqual(rc, 1)
            by_id = {r[0]: r for r in runner.RESULTS}
            self.assertFalse(by_id["A1"][2])

    def test_m4_and_m_series_failures_gate_exit_code(self):
        real_check = runner.check

        def force_fail_m4(gid, desc, ok, detail=""):
            if gid == "M4":
                ok = False
            return real_check(gid, desc, ok, detail)

        with mock.patch.object(runner, "check", side_effect=force_fail_m4):
            rc, out = self.run_main([])
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL] M4", out)
        self.assertNotIn("ALL PASS", out)

        runner.RESULTS.clear()

        def force_fail_m2(gid, desc, ok, detail=""):
            if gid == "M2":
                ok = False
            return real_check(gid, desc, ok, detail)

        with mock.patch.object(runner, "check", side_effect=force_fail_m2):
            rc2, _ = self.run_main([])
        self.assertEqual(rc2, 1)


if __name__ == "__main__":
    unittest.main()
