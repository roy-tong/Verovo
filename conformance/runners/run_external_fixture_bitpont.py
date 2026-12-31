#!/usr/bin/env python3
"""External fixture conformance: bitpont-001 — preserving grouping uncertainty.

Attribution: Synthetic example contributed by Bitpont, a LiMiT product
Source: https://github.com/roy-tong/Verovo/issues/6#issuecomment-8106279946

Verifies that on 20 synthetic canonical observations (10 attempts = 5 identical-looking
failure -> success pairs), the canonical ingest + fail-closed correlator + aggregator:
  1. Validates 20/20 rows under schemas/observation.schema.json (verovo-0.4);
  2. Pairs attempt_started + attempt_completed into 10 invocations (5 failure, 5 success);
  3. Preserves the 2 explicit operations (op0, op1 covering 4 attempts) and 2 explicit
     retry_of links (c1 -> c0, c3 -> c2);
  4. Leaves the remaining 6 attempts (c4..c9) ungrouped (operation_id=NULL,
     operation_resolution="unknown") with operation_resolution_coverage=0.4 and no
     fabricated total operation count.

Exit 0 = all guards pass.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference"))

from collector.aggregator.aggregator import compute  # noqa: E402
from collector.correlator.correlator import (  # noqa: E402
    connect,
    derive_operations,
    match_invocations,
    resolve_qualification,
)
from collector.ingest import ingest_canonical_jsonl, validate_canonical  # noqa: E402

VEC = ROOT / "conformance" / "external" / "bitpont-001"
EVENTS_FILE = VEC / "bitpont-001.events.jsonl"
EXPECTED_FILE = VEC / "bitpont-001.expected.json"

fails: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'OK' if cond else 'FAIL'} {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def main() -> int:
    rows = [json.loads(line) for line in EVENTS_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    expected = json.loads(EXPECTED_FILE.read_text(encoding="utf-8"))["must_assert"]

    print("bitpont-001 guard 1: canonical verovo-0.4 schema validation")
    check("row count == 20", len(rows) == expected["row_counts"]["total"], f"got {len(rows)}")
    obs_ids = [r.get("observation_id") for r in rows]
    check("observation_id unique", len(set(obs_ids)) == len(obs_ids))
    schema_errors = [errs for r in rows for errs in [validate_canonical(r)] if errs]
    check("all 20 rows pass validate_canonical", not schema_errors, str(schema_errors[:2]))

    retry_pairs = [
        [r["payload"]["tool_call_id"], r["payload"]["retry_of"]]
        for r in rows
        if r.get("observation_type") == "attempt_started" and r.get("payload", {}).get("retry_of")
    ]
    check("explicit retry_of links == 2", retry_pairs == expected["explicit_retry_pairs"], f"got {retry_pairs}")

    print("bitpont-001 guard 2: canonical ingest + fail-closed correlation (enable_structural=False)")
    with tempfile.TemporaryDirectory() as td:
        conn = connect(Path(td) / "bitpont.db")
        try:
            ing = ingest_canonical_jsonl(
                conn,
                EVENTS_FILE,
                source="bitpont-fixture",
                project_id="bitpont-synthetic-001",
                principal="fixture",
            )
            check("ingest accepted 20, rejected 0", ing["accepted"] == 20 and ing["rejected"] == 0, str(ing))

            matched = match_invocations(conn)
            check("match_invocations == 10", matched["invocations_created"] == 10, str(matched))

            derive_operations(conn, enable_structural=False)
            resolve_qualification(conn)

            invs = [
                dict(r)
                for r in conn.execute(
                    "SELECT outcome, operation_id, operation_resolution, attempt_context FROM invocations ORDER BY started_at"
                ).fetchall()
            ]
            resolved_ids = sorted({r["operation_id"] for r in invs if r["operation_id"]})
            ungrouped = [r for r in invs if r["operation_id"] is None and r["operation_resolution"] == "unknown"]
            check("resolved operation_ids == ['op0', 'op1']", resolved_ids == expected["resolved_operation_ids"], str(resolved_ids))
            check("ungrouped attempts == 6 (operation_id IS NULL, resolution=unknown)", len(ungrouped) == 6, f"got {len(ungrouped)}")
            contexts = [r["attempt_context"] for r in invs]
            check("all 10 invocations have attempt_context == 'synthetic'", len(contexts) == 10 and all(c == "synthetic" for c in contexts), str(contexts))

            print("bitpont-001 guard 3: aggregator preserves uncertainty & synthetic/production separation")
            summary = compute(conn, project_id="bitpont-synthetic-001", days=3650)
            check("attempts == 10", summary["attempts"] == expected["attempts"], str(summary["attempts"]))
            check("production_context_attempts == 0", summary["production_context_attempts"] == expected["production_context_attempts"], str(summary.get("production_context_attempts")))
            check("outcome_shares == 5 success / 5 failure", summary["outcome_shares"] == expected["outcome_counts"], str(summary["outcome_shares"]))
            check("resolved_operations == 2", summary["resolved_operations"] == expected["resolved_operations"], str(summary["resolved_operations"]))
            check("unresolved_attempts == 6", summary["unresolved_attempts"] == expected["unresolved_attempts"], str(summary["unresolved_attempts"]))
            check("operation_resolution == {explicit: 4, unknown: 6}", summary["operation_resolution"] == expected["operation_resolution"], str(summary["operation_resolution"]))
            check("operation_resolution_coverage == 0.4", summary["operation_resolution_coverage"] == expected["operation_resolution_coverage"], str(summary["operation_resolution_coverage"]))
            check("qualification_status == {unknown: 10}", summary["qualification_status"] == expected["qualification_status"], str(summary["qualification_status"]))
        finally:
            conn.close()

    if fails:
        print(f"\nBITPONT-001 CONFORMANCE FAIL: {len(fails)} guard(s)")
        return 1
    print("\nBITPONT-001 CONFORMANCE PASS: 20 rows -> 10 attempts (2 explicit ops / 4 attempts + 6 ungrouped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
