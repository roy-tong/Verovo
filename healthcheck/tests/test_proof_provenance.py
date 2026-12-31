"""End-to-end Verovo proof lock -> export -> seal -> verify-chain tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO = Path(__file__).resolve().parents[2]
HC = REPO / "healthcheck"
LAUNCHER = str(HC / "verovo")
PERIOD_FIXTURE = HC / "tests" / "fixtures" / "canonical-finance"


class ProofProvenanceCliTests(unittest.TestCase):
    def run_cli(self, argv, cwd, expect=None):
        env = dict(os.environ)
        wt_root = REPO.parent  # temp family workspace parent containing ovo-lab
        cand = next(
            (parent / "ovo-lab" for parent in [wt_root] + list(wt_root.parents)
             if (parent / "ovo-lab" / "ovo_acceptance" / "receipt_chain.py").is_file()),
            wt_root / "ovo-lab",
        )
        if (cand / "ovo_acceptance" / "receipt_chain.py").is_file():
            env["OVO_LAB_HOME"] = str(cand)
            env["PYTHONPATH"] = str(cand) + os.pathsep + str(HC) + os.pathsep + str(REPO / "buyer-ledger")
        else:
            env.pop("OVO_LAB_HOME", None)
            env["PYTHONPATH"] = str(HC) + os.pathsep + str(REPO / "buyer-ledger") + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.run([sys.executable, LAUNCHER, *argv], cwd=str(cwd), env=env,
                              capture_output=True, text=True, timeout=90)
        if expect is not None:
            self.assertEqual(proc.returncode, expect, f"argv={argv}\nstdout={proc.stdout}\nstderr={proc.stderr}")
        return proc

    def test_full_buyer_lock_seal_and_tamper_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            key_path = work / "buyer.key"
            seed_hex = "7a" * 32
            key_path.write_text(seed_hex + "\n", encoding="utf-8")
            os.chmod(str(key_path), 0o600)

            contract_path = work / "task-contract.json"
            self.run_cli(["proof", "init-contract", "--bundle", str(PERIOD_FIXTURE), "--by", "buyer-cfo",
                          "--at", "2026-12-20T00:00:00Z", "--out", str(contract_path)], work, expect=0)

            # Buyer customizes baseline/budget note in contract before locking.
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            contract["goal"] = "买方锁定的 12 月账期复核（预算上限与基线口径不得事后改）"
            contract["deliverables"][0]["acceptance_criteria"] = ["买方自定义账期验收口径：账期与退款净额一致"]
            contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8")

            lock_path = work / "contract-lock.json"
            lock_proc = self.run_cli([
                "proof", "lock", "--contract", str(contract_path), "--key", str(key_path),
                "--by", "buyer-cfo", "--locked-at", "2026-12-20T01:00:00Z", "--out", str(lock_path),
            ], work, expect=0)
            lock_info = json.loads(lock_proc.stdout)
            lock_sha = lock_info["lock_sha256"]
            buyer_pub = lock_info["signer_public_key"]

            proof_dir = work / "proof-out"
            exp = self.run_cli([
                "proof", "export", "--bundle", str(PERIOD_FIXTURE), "--out", str(proof_dir),
                "--by", "independent-reviewer", "--contract-lock", str(lock_path),
            ], work, expect=0)
            exp_doc = json.loads(exp.stdout)
            self.assertEqual(exp_doc["provenance"]["lock_sha256"], lock_sha)

            # Bundled contract must equal buyer-locked contract.
            self.assertEqual(json.loads((proof_dir / "contract.json").read_text(encoding="utf-8")), contract)
            # Raw source files copied inside bundle for offline verification.
            copied = list((proof_dir / "inputs").rglob("*"))
            self.assertTrue(any(p.is_file() for p in copied), "raw source files must be embedded under inputs/")

            # Before buyer seal, chain check reports only RECEIPT_SEAL_MISSING.
            pre = self.run_cli(["proof", "verify-chain", str(proof_dir), "--trusted-key", buyer_pub], work, expect=1)
            pre_doc = json.loads(pre.stdout)
            codes = [e["code"] for e in pre_doc["contract_validation"]["errors"]]
            self.assertEqual(codes, ["RECEIPT_SEAL_MISSING"], pre_doc["contract_validation"])

            # Wrong buyer retention hash refuses sealing.
            self.run_cli([
                "proof", "seal", str(proof_dir), "--key", str(key_path),
                "--expect-lock-sha256", "sha256:" + "0" * 64,
            ], work, expect=2)

            # Proper seal succeeds and chain verification passes with buyer key pin.
            sealed = self.run_cli([
                "proof", "seal", str(proof_dir), "--key", str(key_path), "--expect-lock-sha256", lock_sha,
            ], work, expect=0)
            self.assertTrue(json.loads(sealed.stdout)["chain_authentic"])
            self.run_cli(["proof", "verify-chain", str(proof_dir), "--trusted-key", buyer_pub], work, expect=0)

            # Canonical replay still passes on chained bundle.
            self.run_cli(["proof", "replay", str(proof_dir), "--bundle", str(PERIOD_FIXTURE)], work, expect=0)

            # Tamper an embedded raw source file after sealing -> offline chain check FAILs.
            a_payload = next(p for p in (proof_dir / "inputs").rglob("*") if p.is_file())
            a_payload.write_bytes(b"tampered bill bytes\n")
            tampered = self.run_cli(["proof", "verify-chain", str(proof_dir), "--trusted-key", buyer_pub], work, expect=1)
            t_codes = [e["code"] for e in json.loads(tampered.stdout)["contract_validation"]["errors"]]
            self.assertIn("RECEIPT_PAYLOAD_HASH_MISMATCH", t_codes)

            # Wrong trusted key pin fails even on untampered copy.
            proof_dir2 = work / "proof-out-2"
            self.run_cli([
                "proof", "export", "--bundle", str(PERIOD_FIXTURE), "--out", str(proof_dir2),
                "--by", "independent-reviewer", "--contract-lock", str(lock_path),
            ], work, expect=0)
            self.run_cli(["proof", "seal", str(proof_dir2), "--key", str(key_path)], work, expect=0)
            wrong_pub = "02" + "11" * 32
            wrong = self.run_cli(["proof", "verify-chain", str(proof_dir2), "--trusted-key", wrong_pub], work, expect=1)
            w_codes = [e["code"] for e in json.loads(wrong.stdout)["contract_validation"]["errors"]]
            self.assertIn("CONTRACT_LOCK_UNTRUSTED_SIGNER", w_codes)


if __name__ == "__main__":
    unittest.main()


class ProofTsaCliTests(unittest.TestCase):
    def _run(self, argv, cwd):
        base_cls = ProofProvenanceCliTests("run_cli")
        proc = base_cls.run_cli(argv, cwd, expect=None)
        return proc

    def test_seal_tsa_stamp_and_offline_pinned_verify(self):
        import http.server
        import threading
        import tsa_test_helper as th

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or "0")
                body = self.rfile.read(length)
                token = th.reply_for_request(body)
                self.send_response(200)
                self.send_header("Content-Type", "application/timestamp-reply")
                self.send_header("Content-Length", str(len(token)))
                self.end_headers()
                self.wfile.write(token)

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            proof_dir = work / "proof"
            key_path = work / "buyer.key"
            key_path.write_text("7a" * 32 + "\n", encoding="utf-8")
            os.chmod(str(key_path), 0o600)

            contract_path = work / "task-contract.json"
            self._run(["proof", "init-contract", "--bundle", str(PERIOD_FIXTURE), "--by", "buyer-cfo",
                       "--at", "2026-12-20T00:00:00Z", "--out", str(contract_path)], work)
            lock_proc = self._run(["proof", "lock", "--contract", str(contract_path), "--key", str(key_path),
                                  "--by", "buyer-cfo", "--locked-at", "2026-12-20T01:00:00Z",
                                  "--out", str(work / "contract-lock.json")], work)
            lock_sha = json.loads(lock_proc.stdout)["lock_sha256"]
            self._run(["proof", "export", "--bundle", str(PERIOD_FIXTURE), "--out", str(proof_dir),
                       "--by", "reviewer", "--contract-lock", str(work / "contract-lock.json")], work)
            self._run(["proof", "seal", str(proof_dir), "--key", str(key_path),
                       "--expect-lock-sha256", lock_sha], work)

            default_unstamped = self._run(["proof", "verify-chain", str(proof_dir)], work)
            self.assertEqual(0, default_unstamped.returncode, default_unstamped.stdout + default_unstamped.stderr)
            pre = self._run(["proof", "verify-chain", str(proof_dir), "--require-tsa"], work)
            self.assertEqual(1, pre.returncode, pre.stdout + pre.stderr)
            self.assertIn("TSA_TOKEN_MISSING", pre.stdout)

            server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = "http://127.0.0.1:%d/tsr" % server.server_port
            try:
                stamped = self._run(["proof", "tsa-stamp", str(proof_dir), "--tsa-url", url], work)
                self.assertEqual(0, stamped.returncode, stamped.stdout + stamped.stderr)
                cert_pin = json.loads(stamped.stdout)["tsa"]["signers"][0]["signer_cert_sha256"]
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

            # Server is shut down: verification must be strictly offline.
            ok_offline = self._run(["proof", "verify-chain", str(proof_dir), "--require-tsa",
                                   "--tsa-cert-sha256", cert_pin], work)
            self.assertEqual(0, ok_offline.returncode, ok_offline.stdout + ok_offline.stderr)

            wrong_pin = self._run(["proof", "verify-chain", str(proof_dir), "--require-tsa",
                                  "--tsa-cert-sha256", "0" * 64], work)
            self.assertEqual(1, wrong_pin.returncode)

            tsr_path = proof_dir / "receipt-chain.tsr"
            raw = bytearray(tsr_path.read_bytes())
            raw[-10] ^= 0x33
            tsr_path.write_bytes(bytes(raw))
            tampered = self._run(["proof", "verify-chain", str(proof_dir), "--require-tsa"], work)
            self.assertEqual(1, tampered.returncode)

            default_with_corrupt_token = self._run(["proof", "verify-chain", str(proof_dir)], work)
            self.assertEqual(1, default_with_corrupt_token.returncode)
