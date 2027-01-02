# Codeburn missing-cumulative three-layer dedup vector (`codeburn-missing-cumulative-001`)

**Status:** standalone synthetic upstream regression vector (not production logs, not an endorsement).
**Upstream fix:** [getagentseal/codeburn #1264](https://github.com/getagentseal/codeburn/pull/1264) —
*"fix(codex): preserve distinct requests when cumulative usage is missing"* (merged 2026-09-16,
merge commit `47b7441dd68603c478dacf0413d402fa13b63d52`).

## Existing vectors checked before adding this directory

- `conformance/evidence/codex-rollout-topology/` documents the 53-session / 1,313-event public
  corpus facts behind codeburn #1264 and ships `analyze.py` for recomputing corpus statistics.
  It is a corpus analyzer, **not** a single clean JSONL vector with expected call counts/tokens.
- `healthcheck/verovo_healthcheck/fixtures/codex-*.jsonl` test Verovo's own Codex adapter fixtures
  (tool-call dedup, cumulative snapshot checks); none pins codeburn's three-layer `token_count`
  rule as standalone JSONL + `expected.json`. Hence this directory.

## Three-layer rule modeled by `check_expected.py` (stdlib only, no Verovo needed)

1. **Byte-identity collapse on `info`**: if `info` serializes identically (`JSON.stringify` compact
   key-order form) to the previous `token_count` event's `info`, skip it — **with or without**
   cumulative totals. (Whole-line JSON identity is weaker: outer `timestamp` or sibling
   `rate_limits` fields can differ while `info` repeats. Identity is computed on `info`, matching
   codeburn's finding that `rate_limits` mutate across re-emissions.)
2. **Equal-cumulative guard on finite totals only**: only when `total_token_usage.total_tokens`
   is a finite number `>= 0` and differs in meaning from a missing counter. Absent key, `null`,
   or partial `{}` is **missing identity, never 0**. `prev_cumulative_total` starts at `None`
   (so a first finite `total_tokens: 0` is kept, not dropped against a sentinel 0) and resets to
   `None` on a non-cumulative event.
3. **Fallback identity (`seen_keys`)**:
   - With cumulative: `codex:<forkedFromId|sessionId>:<total>:<input>:<cached>:<output>:<reasoning>`.
   - Without cumulative: `codex:record:<[absolute path, physical record position]>` — using
     1-based physical line number here as the deterministic stand-in for codeburn's
     `tracker.lastCompleteLineOffset`.

Per-call token fields come from `last_token_usage` (all fixture events carry it); OpenAI's
`cached_input_tokens` (a subset inside `input_tokens`) is subtracted into
`input_tokens_non_cached` and reported separately, never summed back into totals.

## Main fixture `rollout.jsonl` — expected calls and tokens

Line 1 is `session_meta`. Lines 2–13 are `event_msg` / `token_count` records.

| Segment | Lines | Shape | Expected calls | Non-cached input tokens | Output tokens |
| --- | --- | --- | ---: | ---: | ---: |
| 1 | 2–4 | identical `info` ×3, `total_token_usage` key absent (outer timestamps differ) | 1 | 100 | 20 |
| 2 | 5–7 | equal `last_token_usage` (50 in / 10 out) ×3, `total_token_usage: null`, differing `rate_limits` | 3 | 150 | 30 |
| 3 | 8–10 | differing `last_token_usage` (101/102/103 in, 21/22/23 out) ×3, `total_token_usage` absent | 3 | 306 | 66 |
| 4 | 11–13 | line 11 finite cumulative `total_tokens: 560` (200 in / 20 out); line 12 same cumulative 560 with changed `last_token_usage`+`rate_limits` (skipped by layer 2); line 13 partial `total_token_usage: {}` (40 in / 8 out, counted as new) | 2 | 240 | 28 |
| **Total** | 2–13 | | **9** | **796** | **144** |

`expected.json` also expects `9` unique `deduplication_key` values, `cached_input_tokens: 0`
throughout, and two 3-line mini files (`identical-null-cumulative.jsonl` and
`identical-partial-cumulative.jsonl`) each yielding 1 call of 70 non-cached input / 15 output.

## Boundaries and caveats (explicit, not claimed)

- **Cross-file replay without cumulative identity is NOT deduplicated and NOT claimed.**
  Because missing-cumulative keys use `(path, record position)`, replaying the same
  missing-cumulative prefix from a second forked/resumed file path gives **6 calls** from segment
  3 (3 calls) plus `cross-file-replay-copy.jsonl` (the identical 3 events at a different path)
  even when `seen_keys` is shared across both files. `expected.json` records `6` as the pinned
  boundary behavior. Without cumulative identity, cross-file fork replay double-counting is
  deliberately unclaimed rather than guessed into safety.
  - Same-file re-read / resume at the same physical positions **is** deduplicated by `seen_keys`.
  - With cumulative identity, shared `seen_keys` *does* collapse cross-file replay keys for the
    same `forkedFromId|sessionId` and cumulative tuple.
  - As codeburn's PR #1264 notes, falling back to physical position (without `forkedFromId` in
    the key) weakens sub-agent `forkedFromId` replay protection past the 5s fork cutoff for the
    hypothetical missing-cumulative shape; 0 occurrences of `info` present without
    `total_token_usage` were observed in the examined 136k+ corpus (only `info: null` pings,
    which take codeburn's char-count estimate path and are out of scope of this checker).
- **Subset tokens**: `input_tokens_non_cached`, `cached_input_tokens` and `output_tokens` are
  summed separately; `cached_input_tokens` is never added into totals.

## Relationship to Verovo's own Codex parser (`verovo_healthcheck/codex.py`)

Run with Verovo's own parser on `rollout.jsonl` (verified in
`healthcheck/tests/test_upstream_token_vectors.py`):

- `parse_session(...)` yields **0 `rec.calls`** — in Verovo's adapter `rec.calls` counts tool
  `function_call` executions (`response_item`), **not** `token_count` events. Codeburn's "1
  call" here means one billable model response derived from a `token_count` event, a different
  grain from Verovo's tool-execution `CallRecord` (Verovo invariant 16: grains are not
  interchangeable).
- Verovo's parser records **2 cumulative `TokenSnapshot` entries** (`rec.tokens`) from lines 11
  and 12 (the two complete `total_token_usage` snapshots; snapshot deduplication happens later),
  sets `rec.token_invalid = True`, and emits **10** `incomplete or invalid cumulative token
  counters at line ...` anomalies for the missing/null/partial cumulative lines. It also
  deduplicates only **whole-line byte-identical** raw JSONL lines (`seen_raw`), so lines 2–4
  with distinct outer timestamps are each seen before being flagged missing-cumulative.

Verovo therefore neither mis-coerces missing cumulative counters into zero nor claims
codeburn's `info`-level three-layer call-counting rule; this directory provides that rule's
standalone reference checker for upstream maintainers.

## Run

```sh
# Standalone reference checker (Python 3.9+ stdlib only, no Verovo install):
python3 conformance/external/codeburn-missing-cumulative-001/check_expected.py

# Verovo CI regression tests:
python3 -m unittest discover -s healthcheck/tests -p 'test_upstream_token_vectors.py'
```

`check_expected.py` prints deterministic JSON (`"ok": true`) and exits `0` on pass, `1` on any
mismatch. To apply to another JSONL rollout, import `parse_file(Path(...))` from it.
