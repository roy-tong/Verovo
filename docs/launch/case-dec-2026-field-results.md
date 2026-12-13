# Verovo Field Results & Upstream Impact (December 2026)

**Snapshot date:** 2026-12-13  
**Repository:** [`roy-tong/Verovo`](https://github.com/roy-tong/Verovo) (`v1.12.1`) · **314 Stars · 11 Forks**

<p align="center">
  <img src="../../assets/launch/verovo-field-results-202612.svg" alt="Verovo December 2026 Open-Source Field Results" width="840">
</p>

## 1. Public Open-Source Audit & Conformance Footprint

Across the September–December 2026 public accounting audits and conformance outreach:

- **110+ open-source AI cost/usage tools audited** across 5 recurring accounting defect classes (multi-block message inflation, inclusive cached-token double-charging, 1h vs 5m cache-write multiplier errors, silent missing-usage coercion to `$0.00`, and billed retries/aborted turns).
- **17 upstream PRs merged** out of 58 public PRs filed (plus 79 public technical issues), alongside **3 merged awesome-list inclusions** (`QuesmaOrg/awesome-ai-tokenomics#63`, `anhermon/awesome-agent-observability#25`, `dyronrh/awesome-agentops-landscape#34`) and **2 open directory PRs** (`punkpeye/awesome-mcp-servers#22678`, `tensorchord/Awesome-LLMOps#1440`).
- **4 direct-link conformance fixtures** published on GitHub Pages (`HTTP 200`, zero-upload):
  - [`otel-usage-reconciliation.json`](https://roy-tong.github.io/ovo/verify/fixtures/otel-usage-reconciliation.json)
  - [`claude-cache-billing.jsonl`](https://roy-tong.github.io/ovo/verify/fixtures/claude-cache-billing.jsonl)
  - [`agent-acceptance-boundary.jsonl`](https://roy-tong.github.io/ovo/verify/fixtures/agent-acceptance-boundary.jsonl)
  - [`idempotent-readback.json`](https://roy-tong.github.io/ovo/verify/fixtures/idempotent-readback.json)

## 2. Merged Upstream PRs (Verified on GitHub)

| Repository | PR | What Was Fixed / Added |
| --- | --- | --- |
| `jarrodwatts/claude-hud` | [`#758`](https://github.com/jarrodwatts/claude-hud/pull/758) | Price 1-hour prompt-cache writes at `2×` input instead of `1.25×` ([case card](case-claude-hud-758.md)) |
| `openlit/openlit` | [`#1543`](https://github.com/openlit/openlit/pull/1543) | Separate measured-zero reasoning tokens from unknown/missing usage |
| `zhangferry/tokendash` | [`#37`](https://github.com/zhangferry/tokendash/pull/37) | Reconcile Claude cumulative usage snapshots across multi-block messages ([case card](case-tokendash-37.md)) |
| `getagentseal/codeburn` | [`#1264`](https://github.com/getagentseal/codeburn/pull/1264) | Preserve distinct Codex requests when cumulative usage is missing |
| `Terse-AI/terseai` | [`#3`](https://github.com/Terse-AI/terseai/pull/3) | Charge OpenAI cached tokens once (`prompt_tokens` already includes cached input) |
| `llmspendguard/llm-spendguard` | [`#7`](https://github.com/llmspendguard/llm-spendguard/pull/7) | Fix Claude Code `cache_creation` billing at `1.25×` base |
| `tigerless-labs/cost-xray` | [`#20`](https://github.com/tigerless-labs/cost-xray/pull/20) | Make cache-price fallback provider-aware |
| `phuryn/claude-usage` | [`#181`](https://github.com/phuryn/claude-usage/pull/181) | Update current Claude generation pricing tables |
| `tddworks/ClaudeBar` | [`#299`](https://github.com/tddworks/ClaudeBar/pull/299) | Update current Claude generation pricing tables |
| `mag123c/toktrack` | [`#250`](https://github.com/mag123c/toktrack/pull/250) | Collapse byte-identical `token_count` re-emissions |
| `hoangsonww/Claude-Code-Agent-Monitor` | [`#328`](https://github.com/hoangsonww/Claude-Code-Agent-Monitor/pull/328) | Add cumulative counter regression test in Codex token deltas |
| `auswm85/candor` | [`#8`](https://github.com/auswm85/candor/pull/8) | Fix OpenAI `gpt-4o` cached input pricing (`0.3125` → `1.25` per 1M) |
| `camjac251/cc-enhanced` | [`#24`](https://github.com/camjac251/cc-enhanced/pull/24) | Resolve repo root before symlink containment check |
| `louisnwadike52-design/tokenmonitor` | [`#3`](https://github.com/louisnwadike52-design/tokenmonitor/pull/3) | Prevent unknown models from silently inheriting prefix sibling prices |
| `dahai80/fusion-bench` | [`#125`](https://github.com/dahai80/fusion-bench/pull/125) | Add `ovo-lab` unaccepted-patch JSONL conformance fixture (`12/12` tests passing) |

## 3. December 2026 Maintainer Follow-Ups & Community Fix Loop

- **`Kilo-Org/kilocode#16870`**: Maintainer adopted aborted-attempt billing settlement fix and added regression tests.
- **`INK-Q/agy-fast#135` → `#151`**: Merged accounting boundary fix into `dev`.
- **`open-multi-agent/open-multi-agent#611` → `#720`**: Added billing coverage referencing the audit comment.
- **`ccusage/ccusage#2672` → `#2681`**: Opened follow-up PR with zeroed-compaction regression test.
- **`janhq/jan#9784` → `#9787`** & **`brokspace/brok-agent#27`**: Adopted lock-release / acceptance-criteria recommendations.
- **`roy-tong/Verovo` Discussion `#36` → PR `#119`**: External user `@chcbz` reported an offline browser recount boundary edge case; fixed with cross-language parity tests (`website/recount.js` + `vendors.py`) and merged within hours.

## 4. Evidence Boundary

Merged PRs, upstream issue adoption, GitHub stars (`314`), and fixture citations are engineering and open-source propagation evidence. They do not imply endorsement by third-party maintainers and are not claimed as paid enterprise contracts.
