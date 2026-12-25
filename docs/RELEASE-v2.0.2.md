# Verovo v2.0.2 — packaged Skill in wheel and O(N) telemetry identity hash index

Patch release on top of Verovo 2.0.1 delivering packaging completeness and a large-ledger identity-association speedup. Buyer-first measurement boundaries stay unchanged.

## Added

- **O(N) hash-indexed identity association** (`telemetry_identity.associate`): replaces repeated linear scans with hash-indexed candidate lookup, benchmarked at roughly 40x speedup on representative telemetry ledgers, backed by 45 hash-pinned golden vectors (`healthcheck/tests/fixtures/telemetry_identity_golden.jsonl`) verified against existing behavior.

## Fixed

- **Skill packaged in unified wheel** (`pyproject.toml` adds `verovo_healthcheck._skills` mapping to `skills/verovo` with `*.md` package data): wheel installs now carry `SKILL.md` and satisfy the OVO family packaged-skill RECORD and link checks.

## Evidence boundaries

- Identity-association speedup changes indexing complexity, not association semantics; golden vectors pin prior match results.
- Local packaging and conformance checks do not certify external client ROI; `Z_safe` and `route-bench` claims stay on their measured benchmarks.

## Verification

- Healthcheck (1000+ tests), buyer-ledger (464 tests) and root vector suites pass locally and in CI; `scripts/spec_drift.py` clean; `sync_website_version.py --check` reports `v2.0.2`; unified wheel metadata version `2.0.2` matches `verovo-buyer-ledger` version `2.0.2`.
