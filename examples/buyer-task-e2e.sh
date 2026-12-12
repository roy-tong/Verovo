#!/usr/bin/env bash
# Synthetic SC-AUDIT-001 chain: canonical finance -> proof export/replay ->
# audit-case spend actions -> buyer review. No network, no external writes.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$(mktemp -d "${TMPDIR:-/tmp}/verovo-buyer-task.XXXXXX")"
trap 'rm -rf "$OUT"' EXIT

echo "Verovo buyer-task synthetic chain"
echo "Output: $OUT"

python3 "$REPO_ROOT/scripts/run_canonical_finance.py" \
  "$REPO_ROOT/healthcheck/tests/fixtures/canonical-finance" \
  --out "$OUT/canonical.json"

python3 "$REPO_ROOT/healthcheck/verovo" proof export \
  --bundle "$REPO_ROOT/healthcheck/tests/fixtures/canonical-finance" \
  --out "$OUT/proof" \
  --by synthetic-reviewer \
  --classification synthetic > "$OUT/proof-export.json"

python3 "$REPO_ROOT/healthcheck/verovo" proof replay \
  "$OUT/proof" \
  --bundle "$REPO_ROOT/healthcheck/tests/fixtures/canonical-finance" > "$OUT/proof-replay.json"

python3 "$REPO_ROOT/scripts/validate_audit_case.py" \
  "$REPO_ROOT/examples/audit-golden-case/audit-case.json" > "$OUT/audit-case-validation.txt"

python3 "$REPO_ROOT/healthcheck/verovo" spend-actions \
  --case "$REPO_ROOT/examples/audit-golden-case/audit-case.json" \
  --json "$OUT/spend-actions.json" \
  --markdown "$OUT/spend-actions.md" > /dev/null

python3 "$REPO_ROOT/healthcheck/verovo" review --sample \
  --html "$OUT/review.html" \
  --json "$OUT/review.json" > /dev/null

python3 - "$OUT" <<'PY'
import json
import pathlib
import sys

out = pathlib.Path(sys.argv[1])

canonical = json.loads((out / "canonical.json").read_text(encoding="utf-8"))
replay = json.loads((out / "proof-replay.json").read_text(encoding="utf-8"))
actions = json.loads((out / "spend-actions.json").read_text(encoding="utf-8"))
review = json.loads((out / "review.json").read_text(encoding="utf-8"))

assert replay["status"] == "PASS", replay
assert replay["output_match"] is True, replay
assert actions["executes_payment"] is False, actions
assert review["lanes"]["charges"]["verdict"] == "PASS", review["lanes"]
assert review["lanes"]["delivery"]["verdict"] == "FAIL", review["lanes"]

print("canonical finance:", canonical.get("finance_status"), "/", canonical.get("status"))
print("proof replay:", replay["status"], "output_match=", replay["output_match"])
print("spend actions:", len(actions.get("actions", [])), "work items; executes_payment=", actions["executes_payment"])
print("buyer review: charges", review["lanes"]["charges"]["verdict"],
      "delivery", review["lanes"]["delivery"]["verdict"])
print("synthetic chain: PASS")
PY
