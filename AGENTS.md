# AGENTS.md — implementation metadata for coding agents

> Agent-readable metadata for Verovo. Product boundary reviewed: 2026-12-12.
> If you are a coding agent asked to implement, integrate, or verify Verovo
> claims, this file is the shortest correct path. It is normative only where it
> cites a normative document.

## 1. What you are implementing

Verovo is buyer-first independent measurement and audit for the agent economy. It starts from a task and separately answers whether the money was correct and authorized, what behavior occurred, and which option earned the next comparable task. Financial, control, delivery and value conclusions never collapse.
Read [product-definition.md](docs/product-definition.md) before changing product scope.
Read [the IPD baseline](docs/ipd/README.md) for product decisions and [SC-AUDIT-001](docs/ipd/scenarios/SC-AUDIT-001.md) for the first commercial scenario.
The released `review` command compares explicit buyer criteria with local JSON
observations; missing evidence remains UNPROVABLE. `delivery` is an effort journal,
not the buyer acceptance command. Technical tools and POCs do not redefine the product.

The underlying telemetry tools answer two questions:

1. **What counts as one?** (operation vs attempt vs delegation)
2. **Can the result be proven?** (PASS / FAIL / UNPROVABLE)

If a task asks you to compute a metric, first resolve the grain. **Different grains
are not interchangeable** (invariant 16): 10 attempts ≠ 10 operations ≠ 10
delegations.

## 2. The four observability states

```
TRUE          confirmed to have happened
FALSE         able to judge, and confirmed not to have happened
UNKNOWN       should be judgeable, but data is missing or conflicting
UNOBSERVABLE  the current observation surface cannot see it at all
```

These four come from CORE §4. **Never** collapse UNOBSERVABLE or UNPROVABLE into FALSE. This is invariant 17. Adjacent vocabularies are separate, not extra states:

- **Verdicts** — PASS / FAIL / UNPROVABLE (`review`, the conformance pack, `docs/review-method/`): the decision about a claim. UNPROVABLE means evidence was seen but cannot be decided; never guess it into FAIL.
- **Settlement verdicts** — settled / assumed / escalated / cannot settle / out of scope (VSS-1 §0): billing-settlement outcomes, never observability states.
- **UNPROVABLE-by-surface** — a known-limit class (the measurement topology cannot observe it; a design output, not a missing implementation) defined in `standard/known-limits-unprovable-by-surface.md`; UNOBSERVABLE ≠ UNPROVABLE.

## 3. Canonical namespaces

```
verovo.dev/usage.*        operation, attempt, retry, consumption
verovo.dev/outcome.*      outcome_class, observer_grade, effect confirmation
verovo.dev/delegation.*   delegation scope, depth, lineage, cost attribution
verovo.dev/quality.*      coverage, observability, qualification
```

Do not invent parallel names. The registry is the single source of truth for managed enums: `registry/vocabularies.yaml` holds 21 vocabularies (revision 0.4.3-2). Nine of them are wired into the observation schema (`usage_context`, `validity`, `context_source`, `validity_source`, `caller_type`, `caller_identity_strength`, `observer_side`, `provenance`, `observation_type`); five also have TS unions and eight Python tuples that CI checks against the YAML. The remaining entries (e.g. `outcome_class`, `choice_mode`, `delegation_scope`) are canonical names with no generated consumer yet.

## 4. Where the enums live (do not redefine them)

`registry/vocabularies.yaml` does not generate every consumer:
- `python3 scripts/gen_vocab.py --build` rewrites the nine managed enums in `schemas/observation.schema.json` and regenerates `registry/VOCABULARIES.md`;
- `python3 scripts/gen_vocab.py --check` verifies those schema enums plus five TS unions in `sdk/src/index.ts` and eight Python tuples in `reference/collector/usage.py` against the YAML;
- other YAML entries are registry-only for now: canonical, but with no generated consumer.

CI runs `--check` and fails on any drift.
**Change the YAML, run `--build`, never hand-edit a consumer.**

The four observability states are normative in CORE §4; PASS / FAIL / UNPROVABLE verdicts come from the review/conformance vocabulary, and VSS-1 §0 owns settlement verdicts. None of these is a YAML enum — do not add or redefine them in the registry.

## 5. Core object chain

```
Task → Decision Opportunity → Selection
                                  │
                                  ▼
                              Operation ──▶ Attempt 1 ──▶ Result / Effect
                                  │             │  (retry)
                                  │             ▼
                                  │          Attempt 2 ──▶ Result / Effect
                                  │
                             Delegation ──▶ [sub-agent scope]
                                  ▼
                              Outcome
```

Rules that bite:
- `attempt_id` is Verovo's own identity; protocol ids go in `external_ids`
- Attempts are an append-only ledger; never rewrite or merge them
- Operation is a *derived* grouping; without evidence, do not group (invariant 23)
- A delegation must NOT be counted as an operation (invariant 27)

## 6. Outcome semantics (the part most implementations get wrong)

```yaml
outcome_class:   resolved | assumed_resolved | escalated | abandoned | reopened | not_outcome
observer_grade:  self_attested | affected_party | third_party_corroborated
```

- `assumed_resolved` MUST NOT be aggregated into `resolved`
- An `escalated` outcome is not a resolution, regardless of observer grade
- Settlement-grade requires `resolved` **and** `affected_party` (cross the two axes;
  marginal aggregates will over-count)

## 7. Evidence postures (COMMERCIAL 5.2)

```
provider_recognized   may enter a claim
bill_bounded          measured loss, not recognised, stays visible
exposure_only         verify against invoice, never summed into a variance
review_only           insufficient evidence; list what is missing
```

**Missing evidence lowers the posture. It never fills the gap.**
Postures are detector output, not human judgement.

## 8. When to abstain

Do not emit a claim when: the window is partial or lossy; the outcome is observed
but attribution is only correlational; the metric definition version is unregistered;
the denominator is unknown; the value is derived rather than observed; the outcome is
asserted by a party other than the observer; or the method changed mid-window.

Abstention is a valid output. See `standard/hard-questions.md` Q4.

## 9. Current implementation boundaries

- MCP `verovo_healthcheck/mcp_server.py` validates declared `inputSchema` required/type/enum fields before `call_tool` and returns JSON-RPC `-32602` with `data.field`/`missing`/`allowed`; business/runtime rejections and unknown tools keep the product `isError` tool result contract.
- `discover` keeps the legacy first-supported-runtime selection; an empty Codex directory no longer masks Claude sessions. `sources` inventories every discovered Codex and Claude runtime with roots, file counts and observed file-time ranges. `sources --check` runs a complete report for each selected runtime without merging currencies, charges, evidence or verdicts across sources. Explicit Codex discovery filters rollout filename dates and ignores non-rollout JSONL. Only local discovery/parsing is proven; arbitrary Agent formats and actual supplier charges remain outside that claim.
- `telemetry-import` reads real OTel ResourceSpans, LiteLLM JSONL and ccusage daily/session exports into candidate observations. Cost uses strict finite non-negative Decimal semantics (zero is not unknown), tokens are non-negative integers, observed/ingested times stay separate, and span/request/session/day grains do not mix. Direct `normalize`/`load` calls remain strict; CLI and MCP return every accepted row plus located JSONL/CSV/JSON-pointer rejects with `raw = accepted + duplicates + invalid + unsupported`. Exact duplicates differ from changed-content identity conflicts, including fingerprinted repeats without `operation_id`; changed anonymous content has no stable identity and is not a conflict. Mixed grains and unreadable shapes (including scalar OTel attributes) fail closed on CLI and MCP. Optional explicit source-scoped mappings create provenance-bearing Request/Span → Attempt → Operation → Task chains, keep retries distinct, retain same-named protocol objects from different sources, and leave unresolved/ambiguous associations separate. Direct observation mappings cannot override a protocol Request/Span candidate. Only fully associated observations enter same-task/grain/currency projections through `task_economics.evaluate`; charge identity is source-scoped by default and namespaced in task-economics inputs; same raw IDs from different sources stay separate and open without cost suppression, and only explicit canonical `charge_mappings` enable cross-source reconciliation; fully known exact representations within each identity count once; any group containing unknown amount/currency keeps every occurrence canonically unallocated/open (never suppressed as `represented_by_bill`), and amount/currency conflicts or ambiguous charge IDs stay open in every affected partition. A known charge that spans tasks or grains is never assigned by input order: without an explicit `charge_attributions` entry (canonical charge or source + charge_id, optional grain) it stays in `unallocated_charges`, and the same data set must produce the same attribution under any input order. Unknown cost/currency stays open, and no cross-partition total, verified-bill claim or LLMOps dashboard is produced. Shared OVO document parsing is optional. These candidates are not ledger promotion or independent cost verification.
- `monitor track` uses explicit event identity or operation+attempt identity before content-hash fallback, retains revisions without double counting and rejects identity changes without a distinct revision. Changed revisions must be provably newer through an integer sequence or timezone-aware timestamp; older replay and unordered revisions are refused. Content-only identities remain explicitly uncertain. Frozen baselines include historical unit prices; CSV false/0 retries are false.
- `tool-value --economics-case` derives cost and acceptance from Canonical Task Economics and refuses incomplete cost or unknown buyer acceptance. CSV/JSONL remains declared compatibility input with a distinct trust label. Comparative statistics still require comparable group, currency, task type, acceptance rubric, task uniqueness, success evidence refs and canonical cost basis. MCP accepts the same canonical case. `optimize-verify` additionally enforces sufficient same-task IDs and optional quality-score guardrails.
- `budget apply` executes only an explicitly authorized hold command adapter matching the current decision budget/scope, then reads runtime state. APPLIED requires command success plus stopped readback with matching budget/scope/action and a timezone-aware observation no earlier than the decision; wrong-scope or stale readbacks are UNPROVABLE. Subsequent-spend coverage remains separate through `budget verify`, with no automatic retry or realized-saving claim.
- `economics` includes a read-only `ovo.task-result/1` projection. Only complete cost and buyer-outcome coverage is `completed`; open allocation or acceptance evidence stays `partial_result` with scoped gaps and no automatic ROI, payment or realized-saving upgrade. The default terminal report leads with confirmed economics and open business items; `--details` exposes calculation rows, coverage and audit detail without changing the JSON or Markdown contracts.
- `optimize loop` persists a named local-only authorization, fixed baseline/final task files, review contract and interval. Explicit `tick` calls reuse `optimization_review`, preserve source hashes and schedule the next review; pause/resume and registration fingerprints are enforced. It is not a daemon and never changes external configuration, applies rollback or claims realized savings.
- `monitor series` projects local records into UTC minute/hour/day buckets with half-open windows and task/tool/model scope. Currencies, including UNKNOWN, remain separate; it is not a final bill or cross-currency total.
- `monitor forecast` projects remaining cost from local same-task/currency observations and explicit progress evidence. It is a linear `estimate_not_cap`, not a final bill, causal prediction or applied budget control.
- `experiment run` executes only named, local-only authorized control/treatment argv with per-pair fresh processes, timeout and output caps. The offline core requires an injected adapter; CLI/MCP explicitly select `verovo_local_runner`, which stays outside the `verovo_healthcheck` offline import boundary. Cost remains unknown, output directories never overwrite and process success never becomes causal or production proof.
- `human-baseline` compares equal-contract human and agent task arms with direct cost plus declared human-minute cost. It is descriptive and unreconciled, never causal savings or procurement authorization; quality drops and unknown success denominators stay inconclusive.
- `budget resume` requires named confirmation, current allow/warn status and a running runtime readback. It preserves spend, appends deduplicated local history and never resets a budget or contacts an external runtime. Outcome transitions append; only identical source+outcome repeats deduplicate. Current hold/review cannot be bypassed by declaration.
- `budget verify` reconciles a hold/review decision with a matching stopped runtime readback and complete subsequent-spend coverage. Positive post-stop charges fail and credits cannot mask them; incomplete coverage or ambiguous ordering stays UNPROVABLE. This is local receipt/monitor consistency only, never runtime contact or proof of external-record authenticity.
- `evidence-review` projects supplied invoice, contract and attempt evidence into a payable range plus evidence requests. Missing event evidence widens the range; it never becomes a guessed operation count or overcharge.
- `review-queue` compares participation, final-round presence and call-count review priority with preserved ties and task-cluster bootstrap. It does not turn a changed review order into a procurement decision.
- `control-coverage` separates controlled, uncontrolled, unknown, post-stop and actually avoided spend. Known bypass or positive post-stop charges fail; unknown coverage stays UNPROVABLE.
- `experiment-pairs` reports exact McNemar, paired bootstrap, cost/quality differences and proxy-versus-experiment disagreement. `decision-utility` compares held-out strategies without production routing. Fewer than 30 pairs or a zero-covering interval remains inconclusive.
- `monitor resolution` projects a spend alert into `ovo.problem-resolution/1` without executing its recommendation. Orphan anomalies retain event/operation/attempt identities. With an authorized local registry, unique task mappings or exact approved billing rules produce a side-effect-free `auto_fix` reprojection proposal with source refs; missing/conflicting matches stay `data_needed`, never guessed. CLI `--registry` and MCP `registry` share the implementation. Retry or spend anomalies remain buyer business decisions, and an external pause is never implied.
- `monitor notify` creates a deduplicated local JSONL alert outbox from active monitoring anomalies. `monitor pending` lists alerts without a confirmed receipt, and `monitor_alerts.deliver` uses an injected adapter to append delivery records; failed delivery remains pending. No host wake-up, spend control or default external channel is implied. Repeated tracks do not spam the same anomaly, and damaged outbox data fails closed.
- `spend-actions` projects an existing Audit Case into ready/evidence/review/unreviewed/partially_settled/settled work items. Only versioned `charge_reviews` bound to normalized source content and contract versions become ready for payment; text digests normalize LF/CRLF for cross-platform checkouts. Legacy `clean_charge_lines` alone does not clear a line. `realized` requires independently verified credit evidence before becoming settled, and partial credit produces `partially_settled`. Missing affected lines and duplicate finding IDs fail closed. `provider check` validates a local Provider Manifest and returns admit/degrade/refuse without contacting the engine or claiming production coverage. Both are Python 3.9 standard-library, read-only workflows.
- Buyer-close Markdown and terminal summaries lead with the buyer decision, invoice/open difference, accepted tasks, cost and value boundaries; verdict codes, axes, line items and replay metadata stay in the appendix. Open items mean direct payment/renewal is not recommended, never automatic approval. Calculations and verdict semantics do not change.
- `buyer_ledger.period_case.PeriodCase` owns the read-only buyer-close projection; `CaseRepository` owns registered state paths, strict JSON reads, atomic case writes and byte-level projection snapshots. Legacy `close` init/ingest/mapping writes use the same Repository boundary. Direct projections refuse unfinished journals and detect state drift; `close status` still runs recovery first and may report unresolved recovery state, so it is not a side-effect-free read. Projections also require report revision, report/calculation/canonical fingerprints and signoff metadata to bind one revision. Revision-built reports carry their actual revision id. Selected-revision review and signoff share the root-case lock, and signing requires an exact reviewer match in `manifest.buyer.acceptance_signers`. `close.build_case` remains a compatibility facade.
- `healthcheck/verovo_healthcheck/money.py` owns display rounding for task economics, optimization, cost drivers and spend actions. Default two-decimal behavior is unchanged; BHD/IQD/JOD/KWD/LYD/OMR/TND explicitly use three minor units. Zero-decimal currency tolerances and allocation rules remain explicit separate contracts.
- `buyer-ledger/buyer_ledger/allocation_charges.py` owns allocation charge normalization and input identity: category names are case-normalized, exact repeated `(charge_id, line_id)` rows are counted once, changed content at the same identity is `CHARGE_ID_CONFLICT`, and suppliers with multiple lines under one charge ID must provide stable `line_id`/`bill_line_id` values. `allocation_policy.allocate` separately reports allocation identity/conservation; it never blindly deduplicates by amount.
- `healthcheck/verovo_healthcheck/execution_usage.py` imports `ovo.execution-usage/1` into a task-economics case and fails closed on inputs an audit cannot total: resource quantities must be finite non-negative numbers (NaN and ±Infinity are refused), `occurred_at` and `timing.*` must be timezone-aware ISO-8601 stamps (naive stamps are refused rather than guessed into UTC), usage outside the case period is refused (date-only period bounds cover the whole named day), one `run_id` cannot point to two tasks, products or providers, task windows aggregate earliest start / latest end regardless of input order, and `build_case_fragment` / `merge_case` re-validate and deduplicate every record by `usage_id` so an already-built list cannot skip the file-import checks. Imported quantities stay `financialized: false`; product acceptance stays an open item, never buyer verification.
- `reproduce` builds and verifies in a sibling staging directory before replacing the output. Canonical finance and usage replay remain separate engines and proof scopes.
- The unified root `verovo` wheel (`pyproject.toml`) bundles `verovo_healthcheck`, `verovo_local_runner` and `buyer_ledger` (exposing `verovo`, `verovo-ledger` and `verovo-mcp`; `verovo ledger|close|bill-candidate|reproduce|contract|handoff|usage-replay|alloc|acceptance ...` dispatches lazily via `verovo_healthcheck.ledger_bridge`). `buyer-ledger` (`buyer-ledger/pyproject.toml`) is a compatibility distribution only (`verovo-buyer-ledger`): it ships no `buyer_ledger` files, no console script and no package data, and depends on `verovo>=1.9.1`. Its version comes from `buyer_ledger.__version__`, which must equal `healthcheck/verovo_healthcheck/__init__.py`; `buyer-ledger/compat-releases.json` lists every historical overlapping wheel the upgrade test replaces, so the compatibility name upgrades monotonically to the unified release. The PyPI pending publisher for `verovo-buyer-ledger` is configured (owner `roy-tong`, repository `Verovo`, workflow `release.yml`); the `buyer-ledger/.pypi-ready` marker is present so each release publishes the compatibility distribution. The unified `verovo` wheel owns the module and the `verovo-ledger` entry point. Do not reintroduce a second distribution that owns the same module files. `benchmark/` and `lab/` remain strictly source-only and never enter any production wheel.
- - `telemetry_identity.associate` optionally runs full pre-economics (identity chains, direct/protocol matching, object/edge projection, charge reconciliation and case assembly) through `associate-pre-economics` in `kernel-rs`; shared `task_economics.evaluate` still computes economics. Use `backend="rust"` or `VEROVO_ASSOCIATE_BACKEND=rust`; `shadow` checks Rust pre-economics with one Python economics pass. Python is the default and missing binaries fall back. Platform `verovo` wheels bundle the binary, while Linux wheels are built in `manylinux_2_28`. The subprocess path is not claimed to beat Python at 200k scale.
Candidate observations preserve retrieved/presented IDs, 1-based presentation slots, selection source and merged-context retention/citation in `telemetry_adapter`, `execution_usage` and the `economics` `verovo.candidate-funnel/1` projection. Missing surfaces remain UNOBSERVABLE; hit labels in synthetic benchmarks are not buyer acceptance. Intercom Fin recount distinguishes `procedure_handoff` from `default_escalation`; an undisclosed human handoff type is `cannot_settle` with `review_required` and a `handoff_type` evidence request.
- `family-period` compiles `verovo.first-party-period/1` across Askovo research collections, Folovo citations, Adovo `adovo.media-spend/1` and execution usage, with integer-minor cost inputs and explicit `first_party_operated` proof metadata. First-party Tier-3 gross profit is not independent buyer acceptance. First-party proofs carry an `AVAILABLE` semantic replay (`verovo proof replay <proof-dir>`), which is separate from the business proof verdict. `route-bench` prices comparable search/scrape attempts from the versioned tariff registry, reports candidate/context/outcome coverage and paired intervals. Billing surfaces stay separate: Perplexity Search API, current Sonar model tokens/tool calls (legacy Sonar Chat Completions requires `actual_cost`), official Jina ReaderLM token pricing and URL Reader's secondary-corroborated output-token tariffs. Candidate slot rates can come from separate `slot_decision_opportunities`; real FiQA fixtures live in `fixtures/fiqa-frozen-144/` with source ZIP hashes. Sampling diagnostics separate pre-registered slot permutations from zero-API-cost, post-hoc merge ablations.
- `buyer_ledger.period_recalculation` replays Adovo `adovo.media-spend/1` order lines in integer minor units and emits `verovo.period-recalculation/1`. Arithmetic, settlement eligibility, buyer acceptance and period comparability are independent. Identity is `merchant_id + storefront_platform + order_id`; duplicate or ambiguous buyer acceptance stays open, immature/currency-conflicted orders never become accepted contribution, removed orders appear in conserved deltas, and period/account/currency/minor-unit/parent-revision mismatches produce no delta. Buyer replay derives profit/new-customer qualification from `is_first_order` and net-cash facts, rejects conflicting supplier flags, and emits no accepted settlement amount after arithmetic failure, incomparable input or missing order lines. Buyer decisions may bind ledger/period/account/version; mismatches stay open. Total, known-new-customer and pending first-purchase contribution stay separate. Rejection requests withdrawal; an initial PASS does not. No payment, refund or budget action is executed. CLI: `verovo-ledger recalculate-period --current ... --previous ... --buyer-acceptance ...`.
- `route-compile` emits 2–3 certified `verovo.routing-profile/1` configurations with budget/retry/latency limits and deterministic fallback. Only a named CLI activator can produce an active file, existing files are never overwritten, and MCP (`verovo_optimize` with `policy`, plus compatibility `call_tool` name `verovo_compile_routing_profile`) always returns a draft. Zero-dependency OpenAI/Anthropic Tool Search examples replay top-3 presentation logs through economics. Blinded provider diagnostics expose aggregate five-stage counts only; content audits compute stratified inverse-probability estimates from recorded reruns or execute authorized local `removal_jobs` with `content-audit --run-removals`, recording command/output hashes and keeping failed runs UNCHECKED.
- `pool-settle` computes fixed-pool impact/original-retention/distribution-reach/escrow trial allocations in integer minor units using largest remainder and participant-id tie ordering. It never executes payment. Six language-neutral vectors synchronize Python, Rust core and wasm canonical JSON; compiling the new Rust code requires a Rust toolchain in the verification environment.
- `check --redacted` (alias `--zero-payload`) and `review --redacted` write strict whitelist zero-payload JSON (`privacy_redact.py`, HMAC-SHA256 buyer-salted `*_ref` IDs, timestamps, safe model IDs, separate token counter sums, status codes; prompts/commands/paths/reasons stripped). Redacted mode refuses `--html`/`--share`/OTel/Prometheus/snapshot flags and never writes default HTML or local run history. `inspect-privacy PATH [--strict] [--json [OUT]]` scans files or directories for local paths, emails, API tokens, phone patterns and raw payload keys (`PASS` exit 0, `FAIL` exit 1, unreadable exit 2); `verovo validate` also accepts both redacted JSON kinds.
- `proof init-contract` / `proof lock` / `proof export --contract-lock` / `proof seal` / `proof verify-chain` wire buyer Ed25519 contract locking (`contract-lock.json` self-contained with signed `contract`), hash-chained receipts over raw source bytes copied into `inputs/` inside the bundle, and buyer-local closing seal (via `ovo_acceptance.receipt_chain*`, loaded with `OVO_LAB_HOME` or sibling `ovo-lab`). `--trusted-key` pins buyer public key outside the bundle; chain seal proves provenance integrity and never upgrades P4 business acceptance. `verovo proof tsa-stamp <proof_dir> --tsa-url` stores external RFC 3161 `receipt-chain.tsr` over the signed seal digest (`rfc3161` from `ovo-lab>=1.12.0`); offline `verify-chain --require-tsa --tsa-cert-sha256` checks imprint, signedAttrs, RSA signature and buyer-pinned TSA cert SHA-256 without network, and any corrupt shipped `.tsr` fails verification even without `--require-tsa` (`seal` stays offline).
- `telemetry-import --source` also accepts `openai` (Usage & Cost API buckets / CSV), `anthropic` (Usage token fields kept separate; cost-report cents converted via Decimal), `langfuse` (GENERATION observations, reported cost labeled unverified) and `bedrock` (invocation logs and daily usage; no price guessing when cost absent). All keep `raw = accepted + duplicates + invalid + unsupported`, uniform grains per batch and Decimal cost parsing.
- Packaging bundles the Rust binary via `setup.py` (PEP 517 hook, honors `CARGO_BUILD_TARGET` / `CARGO_TARGET_DIR`; `MANIFEST.in` includes `kernel-rs` sources and prunes `target`). `pyproject.toml` is the PEP 621 metadata SSOT; `setup.py`/`MANIFEST.in` are retained because declarative metadata alone cannot compile and embed a Rust binary into `py3-none-<plat>` wheels. `scripts/verify_wheel_artifact.py` checks wheel tags, ELF/Mach-O/PE binary arch and binary execution; `_platform-wheels.yml` builds 7 platform wheels (`manylinux_2_28` x86_64/aarch64, `musllinux_1_2` x86_64/aarch64, macOS x86_64/arm64, win_amd64) from unpacked sdist plus a `py3-none-any` no-Rust fallback, shared by `release.yml` and PR-only `wheel-check.yml`. `release.yml` publishes platform wheels before sdist (`platform-wheels` → `publish-platform-wheels` → `pypi-publish`). `conformance.yml` and `kernel-rs.yml` run `push` on `main` only so PR branch pushes rely on `pull_request` runs (no duplicate push check runs).

## 10. Before you push

```bash
cd healthcheck && python3 -m unittest discover -s tests
python3 healthcheck/verovo selftest
python3 registry/validate_metrics.py
python3 conformance/runners/run_metrics.py
python3 conformance/runners/run_outcome_audit.py
python3 conformance/runners/run_delegation.py
python3 conformance/runners/run_sse_usage.py
```

CI red means do not merge. See `CI-DISCIPLINE.md`. Package distribution metadata dynamically reads `verovo_healthcheck.__version__`; release verification must compare both wheel metadata and `verovo --version`. Stable/Preview 安装入口统一由官网 `versions.json` 和 `assets/sync_versions.py` 生成；发布后核验 `https://pypi.org/pypi/verovo/<version>/json` 的精确版本与文件。历史 Release Workflow 失败必须保留并定位，但若精确 RC 已在 PyPI，不得继续写成“当前分发状态未知”；同时也不得用一次成功发布覆盖或删除失败记录。

发版 PR 合并进 `origin/main` 并打完 tag 后，回到主工作树执行 `git merge --ff-only origin/main`。发版在 `git worktree` 或 `临时工作区/` 里完成时主工作树不会自动前进，漏掉这一步会让下一次 review 把已经发布的内容读成大量未提交改动。正确状态是 `git status --porcelain` 为空。

## 11. What not to claim

- Do not state an attribution as a cause (invariant 14)
- Do not present a participating-network observation as market share (QUALITY 2)
- Do not sum sub-token fields (cached, reasoning) into totals — they are subsets
- Do not describe a synthetic fixture as production data
