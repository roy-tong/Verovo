# claude-hud 1-hour prompt-cache write 2.0x vs 1.25x vector (`claude-hud-1h-cache-write-001`)

**Status:** standalone synthetic upstream regression vector (not production logs, not an endorsement).
**Upstream fix:** [jarrodwatts/claude-hud #758](https://github.com/jarrodwatts/claude-hud/pull/758) —
*"fix(cost): price 1-hour prompt-cache writes at 2x input, not 1.25x"* (merged 2026-10-01,
merge commit `fcfc2d2e1ad22f8984cbafdd0849aaaf0d4e3b52`).

## Existing vectors checked before adding this directory

- `healthcheck/verovo_healthcheck/fixtures/claude-*.jsonl` exercise Claude transcript parsing,
  retries and duplicates; none carries `cache_creation.ephemeral_1h_input_tokens` or expected
  TTL-tier dollar costs.
- `conformance/vectors/pricing-explicit-zero.json` and
  `conformance/evidence/cache-hit-accounting-basis/` cover explicit-zero pricing and cache-hit
  basis accounting, not Anthropic 5m vs 1h cache-write TTL rates. Hence this vector.

## Rule pinned (`check_expected.py`, Decimal arithmetic, stdlib only)

Modeled on `src/cost.ts` and `src/transcript.ts` in claude-hud PR #758:

- Parse `message.usage.cache_creation.ephemeral_1h_input_tokens` as 1-hour writes (0 default).
- Per-`message.id` watermarking (`accumulateMessageUsage`): Claude writes one JSONL line per
  content block with identical `message.usage`; each counter contributes `max(0, cur - prior)`
  deltas and stores `max(prior, cur)`. (Line 3 of `transcript.jsonl` repeats `msg_1h_2m` usage
  and therefore adds **0** extra tokens.)
- Cache-creation USD with no published cache-write rate:
  - `one_hour = min(one_hour_tokens, total_cache_creation_tokens)` (clamped to total write)
  - `five_minute = total_cache_creation_tokens - one_hour` (remainder goes to 5m tier)
  - `5m rate = 1.25 × input_rate`, `1h rate = 2.0 × input_rate`
- A **published** `cache_write_usd_per_million` (if supplied by model pricing) covers **both**
  tiers unchanged, including explicit `0`.
- Cache read (`0.1×` input unless published) and `input_tokens` / `output_tokens` stay separate
  fields — cache read/creation tokens are never summed into `input_tokens` or totals.

## Fixture expectations

`transcript.jsonl` uses synthetic Sonnet-class pricing (`input = $3/M`, `output = $15/M`,
no published cache-write override -> 5m write `$3.75/M`, 1h write `$6/M`, read `$0.30/M`):

| Metric | Expected |
| --- | ---: |
| Non-cache input tokens | 300 |
| Output tokens | 90 |
| Cache read tokens | 50,000 |
| Total cache write tokens | 3,000,000 |
| 1h cache write tokens (after watermarking & clamp) | 2,400,000 |
| 5m cache write tokens (remainder) | 600,000 |
| Cache creation USD at correct tiers (5m `$2.25` + 1h `$14.40`) | `$16.65` |
| Pre-fix cache creation USD (all at 1.25x) | `$11.25` (understated by `$5.40`) |
| Total session USD (input + output + read + cache creation) | `$16.66725` |

Unit-level `unit_cases` in `expected.json` (checked by `check_expected.py`):

| Case | Correct cache-creation USD | Pre-fix USD |
| --- | ---: | ---: |
| `pure_1h_2m_pr_example` — 2M tokens all 1h (PR #758 headline example) | `$12.00` | `$7.50` |
| `pure_5m_2m_bit_for_bit_unchanged` — 2M tokens all 5m | `$7.50` | `$7.50` |
| `mixed_600k_5m_400k_1h` — 600k 5m + 400k 1h | `$4.65` | `$3.75` |
| `clamp_1h_to_total_write` — 1M total write, 5M reported 1h (1h clamped to 1M) | `$6.00` | `$3.75` |
| `published_cache_write_rate_covers_both_tiers` — published `$0.375/M` | `$0.375` | `$0.375` |

## Relationship to Verovo's own Claude parser (`verovo_healthcheck/claude.py`)

Verified in `healthcheck/tests/test_upstream_token_vectors.py`:

- Verovo's `claude.parse_session` intentionally records per-request Claude usage separately and
  emits the anomaly `"3 per-request usage record(s); Claude transcripts carry no cumulative
  counter — session token accounting is UNPROVABLE by surface"`, producing **0 cumulative
  `rec.tokens` snapshots** (and `1` tool `rec.calls` from the single `tool_use` block). It does not price
  sessions by TTL cache-write tier. This directory supplies claude-hud's TTL pricing vector and
  standalone reference checker without conflating Verovo's per-request/cumulative grain rule
  with claude-hud's per-message-id watermarked cost estimate.

## Run

```sh
# Standalone (Python 3.9+ stdlib only, no Verovo install):
python3 conformance/external/claude-hud-1h-cache-write-001/check_expected.py

# Verovo CI regression tests:
python3 -m unittest discover -s healthcheck/tests -p 'test_upstream_token_vectors.py'
```

Exit `0` and `"ok": true` on pass, exit `1` on mismatch.

## Claim boundary

Synthetic transcript and synthetic numeric pricing multipliers (1.25x, 2x, 0.1x) from Anthropic's
published cache pricing model. Verifying this vector proves only TTL arithmetic on supplied
transcripts; it is not proof of a real provider invoice, real model pricing table currency, or
claude-hud endorsement.
