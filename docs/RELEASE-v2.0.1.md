# Verovo v2.0.1 — LiteLLM adapter pack, README hero refresh and strict live-key conformance fix

Patch release on top of Verovo 2.0.0. Verovo remains buyer-first measurement and audit: financial, control, delivery and value conclusions stay separate.

## Added

- **LiteLLM presented-candidates adapter** (`extensions/tool_search_adapter/verovo_litellm_adapter.py`): bridges `Z_safe` routing profiles to LiteLLM tool-call inputs without owning execution, with regression tests in `healthcheck/tests/test_tool_search_adapter.py`.
- **Upstream RFC packs** for LiteLLM (`upstream-prs/litellm-presented-candidates-rfc.md`) and Langfuse (`upstream-prs/langfuse-presented-candidates-rfc.md`), indexed in `extensions/tool_search_adapter/UPSTREAM_PR_PACK.md`, to propose presented-candidate telemetry and slot-position diagnostics upstream.
- Extended `verify_vectors.py` conformance coverage and expanded README Hero (`Know what your agents cost. Know what they deliver. Know which tools & sources earn their slot.`) documenting `route-bench`, `Z_safe` and 27 merged PRs across 26 external repositories (71,541★ combined).

## Fixed

- **External fixture conformance runner `iwasinnam-004` / `-005` (PR #152)**:
  - `--live` now verifies strictly against fetched live keys and exits 1 if the key fetch fails, a fixture `kid` is missing from the live directory, or key bytes changed — never silently falling back to pinned 2026-10-16 keys.
  - JWS verification checks the signed protected header (`alg == EdDSA`, `kid == expected_kid`, `kid` equals the RFC 7638 thumbprint), requires fixture `decoded_payload` and `jws_header` mirrors to match signed segments, and returns clean `False` on malformed input instead of `KeyError`.
  - Exit code now gates on every non-informational check (`LIVE1`, `A1–A8`, `M1–M4`, `B1–B8`); `BNDRY` prints as `[INFO]`. Offline default mode stays network-free against pinned keys; `spec-conformance` CI runs the runner plus 8 new offline unit tests.

## Evidence boundaries

- Offline Tool Search / LiteLLM adapters do not make paid external model calls by themselves; live host smoke requires separate API authorization and budget.
- Public merged-PR counts and star totals are audit snapshots as of 2026-12-24, separate from issue-discussion counts and product ROI claims.

## Verification

- Offline default runner: `20 checks, 0 failures — ALL PASS`; strict `--live` runner verified against `api.metrecept.co.uk` live keys: `21 checks, 0 failures — ALL PASS`.
- Conformance unit suite: 79 root tests OK (8 new offline external-fixture tests); healthcheck 951+ tests OK; buyer-ledger suite OK; `verovo selftest` PASS; `scripts/spec_drift.py` clean; unified `verovo` and `verovo-buyer-ledger` wheel metadata version `2.0.1`.
