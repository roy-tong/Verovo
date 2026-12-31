# bitpont-001 — Mapping Note

- **Attribution:** Synthetic example contributed by Bitpont, a LiMiT product
- **Source:** [Verovo #6 comment (2026-12-26)](https://github.com/roy-tong/Verovo/issues/6#issuecomment-8106279946)
- **Surface modelled:** `mcp_tool:bitpont_findAssets` (`com.bitpont`) — see the [Bitpont lookup documentation](https://www.bitpont.com/developers/mcp-endpoints/tokens/) for what the tool returns.
- **Sample:** `bitpont-001.events.jsonl` — 20 canonical rows (`spec_version: verovo-0.4`), simulated timestamps `2026-01-01T00:00:00Z` through `2026-01-01T00:00:19Z`.
- **Claim boundary:** Generated synthetic test vector only. Contains no production traffic, user identities, or claims about production frequency.

## Decision Under Test

Whether the measurement report **preserves uncertainty** when all five `failure -> success` pairs look identical in time, but only two carry explicit evidence linking attempts — and whether synthetic rows remain separated from production counts:

- **Attempts:** 10 total (5 failures, 5 successes); all 10 invocations carry `attempt_context = "synthetic"` and `production_context_attempts = 0`.
- **Explicitly grouped operations:** 2 (`op0` covering `c0`–`c1` with `retry_of: c0`; `op1` covering `c2`–`c3` with `retry_of: c2`) — 4 of 10 attempts (`operation_resolution_coverage = 0.4`).
- **Ungrouped attempts:** 6 (`c4`–`c9`) remain `operation_id = NULL`, `operation_resolution = "unknown"`.
- **Total operations:** Indeterminate (must not be inferred from timing proximity).

## Five Mapping Answers

1. **One attempt:** One received `bitpont_findAssets` lookup, paired as `attempt_started` + `attempt_completed` via `payload.tool_call_id` (`c0`–`c9`).
2. **Operation grouping:** Only explicit `payload.operation_id` values group attempts (`op0`, `op1` are synthetic labels here); calls without `operation_id` stay ungrouped.
3. **Retry linkage:** Only `c1` (`retry_of: c0`) and `c3` (`retry_of: c2`) carry explicit retry links. Caller intent for `c4`–`c9` is unobserved.
4. **Outcome vs. consumption boundary:** The server can report response outcome (`failure`/`success`). Searching a ticker can return multiple candidate contracts ([lookup documentation](https://www.bitpont.com/developers/mcp-endpoints/tokens/)); a successful lookup gives no evidence that the caller selected the intended asset, consumed the result, or achieved downstream effects.
5. **Billing / quota:** The modelled public lookup is free within request limits; these rows carry no billing or quota telemetry.

## Collector Note

- Canonical validation (`python3 schemas/validate_jsonl.py conformance/external/bitpont-001/bitpont-001.events.jsonl`) passes 20/20 rows (`observer.side = "server"`).
- `reference/collector/ingest.py :: ingest_canonical_jsonl` -> `correlator.match_invocations` -> `correlator.derive_operations(enable_structural=False)` -> `aggregator.compute` reproduces `attempts=10`, `production_context_attempts=0`, all 10 invocations `attempt_context="synthetic"`, `outcome_shares={success:5, failure:5, unknown:0}`, `resolved_operations=2`, `unresolved_attempts=6`, `operation_resolution={explicit:4, unknown:6}`, `operation_resolution_coverage=0.4`.
- Note on `retry_of`: the two explicit `payload.retry_of` links are preserved and verified on the canonical JSONL rows; `reference/collector/usage.py :: OBSERVATION_KEYS` does not yet persist `retry_of` as a dedicated SQLite column.
