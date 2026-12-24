# Verovo v2.0.0 — routing evidence, removal accounting and pool settlement

Major release delivering all ten tickets of the v1.15.0 → v2.0.0 iteration plan in one train. Verovo remains buyer-first measurement and audit: financial, control, delivery and value conclusions stay separate.

## Added

- **Candidate funnel and real FiQA replay**: ordered candidate slots (`presentation_order`), explicit `merged_context_retained` (explicit `false` is `FALSE`, missing surface stays `UNOBSERVABLE`), separate tool-slot opportunity denominators, and a packaged BEIR FiQA 144-question frozen fixture with source ZIP hashes (`42` first-page / `49` all-candidate / `41` top-5 retained hits, `+4` gained, `5` displaced, slot-1 rate `141/144`).
- **Search and scrape tariff tiers (`route-bench`)**: Perplexity Search API tiers, current Sonar token/cache/tool-call pricing with missing-usage fallback to `review_required`/`actual_cost`, legacy Sonar Chat Completions restricted to `actual_cost`, official Jina ReaderLM token tariff from `api.jina.ai/v1/models`, and URL Reader output-token tariffs labeled `secondary_corroborated` while the official page is unreachable.
- **Sampling and merge diagnostics**: pre-registered slot permutation to estimate position bias, zero-extra-API merge-quota ablation on already-returned results, and interval-aware elimination reporting.
- **Routing profiles**: `verovo.routing-profile/1` drafts via `verovo route-compile` and MCP draft via `verovo_optimize` (`policy` parameter; `call_tool` also accepts `verovo_compile_routing_profile` for compatibility); only a named CLI activator writes an active profile. Lightweight OpenAI/Anthropic Tool Search offline reference adapters included.
- **Diagnostics, content removal and trial pool settlement**: aggregate-only provider distribution diagnostic; `verovo content-audit` stratified inverse-probability accounting plus authorized local `--run-removals` execution with receipts and `UNCHECKED` failure semantics; `verovo pool-settle` integer-minor fixed-pool allocation across decision impact, original retention, distribution reach and dispute escrow with Python/Rust/WASM conformance vectors.
- **Intercom Fin escalation precision**: `procedure_handoff` and `default_escalation` separated; undisclosed handoff type returns `cannot_settle` with `review_required`.
- **First-party period bridge**: `family-period` exports and semantically replays first-party `ovo.proof/1` bundles (`verovo proof replay <dir>`). Unobserved research/media costs stay unobserved, never zero.

## Evidence boundaries

- `pool-settle` computes trial allocations and never initiates a payment or fund transfer.
- Offline Tool Search adapters and local content-removal runners do not make paid external model calls; live host smoke requires separate API authorization and a task budget.
- First-party business proof stays `BLOCKED` until an actual closed period supplies Adovo `adovo.media-spend/1`, Tier-3 net-margin order evidence and complete research collection costs. Local bundle and replay PASS do not certify commercial ROI.

## Verification

- Healthcheck: 1002 tests pass (1 conditional skip); buyer-ledger: 464 tests pass; root tests: 71 pass; schema registry tests: 11 pass.
- Rust `cargo test --workspace` (including pool-settlement Python byte parity and WASM canonical JSON tests) and `wasm32-unknown-unknown --release` build pass on the integrated checkout.
- Unified `verovo` and compatibility `verovo-buyer-ledger` wheels build and pass isolated-install smoke checks.
