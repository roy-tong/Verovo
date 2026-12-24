#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "healthcheck"))

from verovo_healthcheck import pool_settle


def cases():
    basic = {
        "schema": "verovo.pool-settlement-input/1",
        "settlement_id": "basic",
        "currency": "USD",
        "minor_units": 2,
        "pool_minor": 10000,
        "original_bps": 2000,
        "distribution_bps": 1000,
        "participants": [
            {"participant_id": "creator-a", "impact_weight": 2, "original_weight": 1, "distribution_weight": 1},
            {"participant_id": "creator-b", "impact_weight": 1, "original_weight": 1, "distribution_weight": 1, "disputed": True},
        ],
    }
    tie = {
        "schema": "verovo.pool-settlement-input/1",
        "settlement_id": "tie-order",
        "currency": "USD",
        "minor_units": 2,
        "pool_minor": 3,
        "original_bps": 0,
        "distribution_bps": 0,
        "participants": [
            {"participant_id": "z", "impact_weight": 1},
            {"participant_id": "a", "impact_weight": 1},
        ],
    }
    zero = dict(basic, settlement_id="zero-weights")
    zero["participants"] = [
        {"participant_id": "zero-a", "impact_weight": 0, "original_weight": 0, "distribution_weight": 0},
    ]
    kwd = dict(basic, settlement_id="kwd-three-minor-units", currency="KWD", minor_units=3)
    partial = dict(basic, settlement_id="partial-disputes")
    partial["participants"] = [
        {"participant_id": "pending-a", "impact_weight": 1, "original_weight": 1, "distribution_weight": 1, "status": "pending"},
        {"participant_id": "verified-b", "impact_weight": 1, "original_weight": 1, "distribution_weight": 1, "disputed_ledgers": ["original_retention"]},
    ]
    empty = dict(basic, settlement_id="empty-participants", participants=[])
    return [
        ("basic-with-dispute", basic),
        ("tie-is-participant-id-deterministic", tie),
        ("zero-weight-pools-escrow", zero),
        ("kwd-three-minor-units", kwd),
        ("partial-and-pending-disputes", partial),
        ("empty-participants-escrow", empty),
    ]


def vector_path():
    explicit = os.environ.get("OVO_POOL_VECTORS")
    if explicit:
        return Path(explicit)
    lab = os.environ.get("OVO_LAB_HOME") or os.environ.get("OVO_ACCEPTANCE_HOME")
    if not lab:
        for parent in ROOT.parents:
            candidate = parent / "ovo-lab"
            if candidate.is_dir():
                lab = candidate
                break
    if not lab:
        raise RuntimeError("set OVO_LAB_HOME to generate pool-settlement vectors")
    return Path(lab) / "verifier-rs" / "conformance" / "pool-settlement.jsonl"


def rendered():
    lines = []
    for name, document in cases():
        expected = pool_settle.settle(document)
        vector = {
            "name": name,
            "input": document,
            "expected": expected,
            "canonical": pool_settle.canonical(expected),
        }
        lines.append(json.dumps(vector, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = vector_path()
    expected = rendered()
    if args.check:
        actual = target.read_text(encoding="utf-8") if target.is_file() else ""
        if actual != expected:
            print("pool-settlement vectors are stale; regenerate with OVO_LAB_HOME set", file=sys.stderr)
            return 1
        print("pool-settlement vectors: %d PASS" % len(cases()))
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(expected, encoding="utf-8")
    print("wrote %s (%d vectors)" % (target, len(cases())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
