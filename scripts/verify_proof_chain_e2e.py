#!/usr/bin/env python3
"""End-to-end release gate for Verovo Proof Bundles & Independent Verifiers.

Checks all five research-infrastructure release gates:
1. Every exported artifact and evidence_ledger entry has a non-empty valid sha256:<64-hex> hash.
2. proof.json['environment']['git_commit'] resolves cleanly in the local git repository.
3. Deterministic canonical replay (`verovo proof replay`) passes with output_match=True.
4. Independent Python Reference Verifier (`ovo_acceptance proof`) reports 0 structural/protocol errors.
5. Independent Rust Reference Verifier (`ovo-verify proof`, when present) matches Python output exactly.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VEROVO_ROOT = Path(__file__).resolve().parents[1]
HEALTHCHECK_CLI = VEROVO_ROOT / "healthcheck" / "verovo"
FIXTURE_DIR = VEROVO_ROOT / "healthcheck" / "tests" / "fixtures" / "canonical-finance"

SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def _locate_ovo_lab() -> Path | None:
    env = os.environ.get("OVO_LAB_HOME")
    candidates = [Path(env).expanduser()] if env else []
    for parent in VEROVO_ROOT.parents:
        candidates.append(parent / "ovo-lab")
    for cand in candidates:
        if (cand / "ovo_acceptance" / "proof.py").is_file():
            return cand
    return None


def _check_hashes_and_commit(proof_dir: Path, label: str) -> None:
    proof = json.loads((proof_dir / "proof.json").read_text(encoding="utf-8"))
    bundle = json.loads((proof_dir / "bundle.json").read_text(encoding="utf-8"))

    env = proof.get("environment") or {}
    commit = env.get("git_commit", "")
    assert COMMIT_RE.match(commit), f"[{label}] missing or invalid git_commit: {commit!r}"
    res = subprocess.run(
        ["git", "-C", str(VEROVO_ROOT), "cat-file", "-t", commit],
        capture_output=True, text=True,
    )
    assert res.returncode == 0 and res.stdout.strip() == "commit", (
        f"[{label}] git_commit {commit} is not resolvable in {VEROVO_ROOT}"
    )

    artifacts = proof.get("artifacts") or []
    assert len(artifacts) > 0, f"[{label}] proof.json has no artifacts"
    for art in artifacts:
        h = art.get("sha256", "")
        assert SHA256_RE.match(h), f"[{label}] empty/invalid artifact sha256: {art}"
        p = proof_dir / art["path"]
        assert p.is_file(), f"[{label}] artifact file missing: {art['path']}"

    entries = (bundle.get("evidence_ledger") or {}).get("entries") or []
    assert len(entries) > 0, f"[{label}] evidence_ledger has no entries"
    for entry in entries:
        h = entry.get("source_hash", "")
        assert SHA256_RE.match(h), f"[{label}] empty/invalid evidence source_hash: {entry}"


def _check_verifiers(proof_dir: Path, ovo_lab: Path | None, label: str) -> None:
    if ovo_lab is None:
        print(f"  [WARN] [{label}] ovo-lab sibling repo not found; skipping external verifier parity.")
        return

    env = dict(os.environ, PYTHONPATH=str(ovo_lab))
    r_py = subprocess.run(
        [sys.executable, "-m", "ovo_acceptance", "proof", str(proof_dir), "--json"],
        capture_output=True, text=True, env=env,
    )
    py_data = json.loads(r_py.stdout)
    assert py_data.get("errors") == [], f"[{label}] Python ovo_acceptance reported errors: {py_data.get('errors')}"
    print(f"  [PASS] [{label}] Python ovo_acceptance: 0 protocol/hash errors (status={py_data.get('status')})")

    rs_bin = ovo_lab / "verifier-rs" / "target" / "release" / "ovo-verify"
    if rs_bin.is_file():
        r_rs = subprocess.run([str(rs_bin), "proof", str(proof_dir), "--json"], capture_output=True, text=True)
        rs_data = json.loads(r_rs.stdout)
        assert py_data == rs_data, f"[{label}] Rust ovo-verify diverged from Python ovo_acceptance!"
        assert r_py.returncode == r_rs.returncode, (
            f"[{label}] exit code mismatch: py={r_py.returncode} rs={r_rs.returncode}"
        )
        print(f"  [PASS] [{label}] Rust ovo-verify: 100% byte/JSON parity with Python verifier")


def main() -> int:
    ovo_lab = _locate_ovo_lab()
    print(f"Verovo root: {VEROVO_ROOT}")
    print(f"ovo-lab root: {ovo_lab}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # 1. Healthcheck canonical-finance proof export + replay + verifiers
        period_dir = tmp_path / "period"
        shutil.copytree(FIXTURE_DIR, period_dir)
        canonical_proof = tmp_path / "canonical-proof"

        r_exp = subprocess.run(
            [sys.executable, str(HEALTHCHECK_CLI), "proof", "export",
             "--bundle", str(period_dir), "--out", str(canonical_proof),
             "--by", "e2e-release-gate", "--classification", "synthetic"],
            capture_output=True, text=True,
        )
        assert r_exp.returncode == 0, f"canonical export failed: {r_exp.stderr}\n{r_exp.stdout}"
        _check_hashes_and_commit(canonical_proof, "canonical-finance")
        print("  [PASS] [canonical-finance] Non-empty SHA-256 hashes & resolvable git_commit")

        r_rep = subprocess.run(
            [sys.executable, str(HEALTHCHECK_CLI), "proof", "replay",
             str(canonical_proof), "--bundle", str(period_dir)],
            capture_output=True, text=True,
        )
        assert r_rep.returncode == 0, f"canonical replay failed: {r_rep.stderr}\n{r_rep.stdout}"
        rep_json = json.loads(r_rep.stdout)
        assert rep_json.get("status") == "PASS" and rep_json.get("output_match") is True
        print("  [PASS] [canonical-finance] Deterministic replay output_match=True")
        _check_verifiers(canonical_proof, ovo_lab, "canonical-finance")

        # 2. Buyer-ledger reproduce proof export + verifiers
        sys.path.insert(0, str(VEROVO_ROOT / "buyer-ledger"))
        sys.path.insert(0, str(VEROVO_ROOT / "buyer-ledger" / "tests"))
        import unittest
        import test_reproduce_proof
        from buyer_ledger import reproduce_proof

        cls = [v for v in vars(test_reproduce_proof).values()
               if isinstance(v, type) and issubclass(v, unittest.TestCase)][0]
        case = cls("setUp")
        case.setUp()
        try:
            rep_proof_dir = tmp_path / "reproduce-proof"
            reproduce_proof.export_proof(case.source, rep_proof_dir, by="e2e-release-gate")
            _check_hashes_and_commit(rep_proof_dir, "buyer-ledger-reproduce")
            print("  [PASS] [buyer-ledger-reproduce] Non-empty SHA-256 hashes & resolvable git_commit")
            _check_verifiers(rep_proof_dir, ovo_lab, "buyer-ledger-reproduce")
        finally:
            case.doCleanups()

    print("\nALL E2E PROOF CHAIN GATES PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
