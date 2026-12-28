---
name: verovo
description: Review AI service charges and delivery from the buyer side, with explicit criteria, local evidence and separate conclusions. Also route supported billing recounts and agent telemetry conformance checks. Task entries: verovo-review-charge (费用核验: does the invoice match the rules on independent recount), verovo-review-delivery (交付核验: did the service meet stated requirements), verovo-prepare-dispute (build the negotiable Dispute & Recovery Pack). 中文触发：AI 服务费用核验、交付验收、续约核验、账单复算、争议材料、遥测语义核查、重试计数、用量口径。
---

# Verovo — AI Economic Verification, Zero-Pay-to-Play Route Catalog & Unified Proof Bundle Verifier (Pure-Rust Core)

Verovo is OVO Lab's open-source flagship and unified accountability mainline (**3+1 Architecture**: hosting exact `i128` billing reconciliation, full-cost `CPAO`, zero-pay-to-play tool/content selection `route-bench` / `content-audit`, and the unified external `ovo.proof/1` Proof Bundle + WASM verification entrypoint), running natively on `ovo verovo` / `verovo` / `verovo-ledger` and `verovo-mcp` (zero Python runtime).

## Primary AI-Native Strategy & Economic Verification Loop (`verovo-mcp` / `ovo verovo`)

1. **Situational Audit Strategy Retrieval:** Reformulate billing disputes, retry anomalies, seat overlaps, route selection, or cross-product `CPAO` goals into `structured_intent` or 3–6 `expanded_queries` (**`ovo_strategy_search`** with `product: "verovo"` / `ovo_session_open` / `ovo_experience_catalog`).
2. **Bind Real Tools & Execute Typed DAG (`ovo_session_check` → `ovo_session_commit` → `ovo_session_execute`):** Query `ovo_experience_manage(op="list_executable_tools", product="verovo")` to bind every executable `ActionNode` to an exact registered `tool` ID (`verovo.run_close`, `verovo.reconcile`, `verovo.cpao`, `verovo.route_bench`, `verovo.content_audit`, `verovo.verify_proof`, `verovo.verify_delivery`) plus `expected_outputs` when verifying files. Classify non-Rust human/buyer decisions explicitly as `execution_kind: "human_step"` or `"host_step"` (never silent `PASS`). Execution enforces live pre-execution policy/retraction rechecks and atomic input-bound idempotency.
3. **Dynamic Observation & Lesson Ingestion (`ovo_session_observe` / `ovo_experience_manage`):** Late refunds, revised invoices, or supplier evidence automatically invalidate only impacted partitions (`ovo_session_observe`). Ingest new billing/dispute lessons directly in natural language via `ovo_experience_manage(op="ingest")`.

## Quick Native Verification (`ovo verovo` / `verovo`)

Unified 8-group grammar (`verovo --help`, `--help-all` for all flat commands; bare `verovo` runs 30s local `check`):
`verovo check [scan|sources|recount|drilldown|share]` · `verovo ledger <init|import|close|reconcile|dispute>` · `verovo cpao <eval|drivers|human-baseline|delivery|review>` · `verovo proof <verify|export|replay|reproduce>` · `verovo bench <route|content|pool-settle>` · `verovo optimize <propose|verify|budget|monitor>` · `verovo serve` · `verovo demo`

```bash
verovo close --input ledger.json
verovo close-csv --input invoice.csv
verovo close-join --usage usage.ndjson --billing billing.ndjson --refunds refunds.ndjson --out join.json
verovo cpao --media-spend media.json --execution-usage usage.json --outcomes outcomes.json
verovo pool-settle --input pool.json
verovo route-bench --input routes.json
verovo content-audit --input events.json
verovo export-proof --input join.json --out-dir ./proof
verovo verify-proof ./proof
```

The synthetic sample has matching charges, one unmet delivery requirement and
one unprovable observation. For real inputs follow `docs/buyer-review.md`: confirm
scope and decision owner, record separate rule references and business criteria,
and reference authorized local JSON observations. Do not invent rules or missing
facts. This compares supplied criteria; it does not independently certify sources,
parse arbitrary contracts, or decide refunds. Delivery review can run alone.

### Task entries (one skill — never separate installs)

| Task | User asks | Loop (stages: `docs/review-method/buyer-review-stages.md`) | Closing artifact |
| --- | --- | --- | --- |
| `verovo-review-charge` | “检查这笔 AI 服务费用是否该付” | Intake → Source Check → Rule Resolution (`basis.kind=billing_rule`) → `recount`/`crosscheck` → review charges lane | Review report, charges lane + Tier 1/2 recount |
| `verovo-review-delivery` | “交付是否达标，能否验收” | Intake → Source Check → Rule Resolution (`basis.kind=buyer_requirement`) → review delivery lane | Review report, delivery lane (runs alone) |
| `verovo-prepare-dispute` | “准备争议材料” | Review both lanes → `verovo dispute` (cover letter + Tier 1 vendor rules + Tier 2 settlement standard) → buyer decides | Dispute & Recovery Pack (`verovo.commercial/dispute-pack`) |

Every report carries three conclusion levels, kept separate: **Level 1** rule
consistency (what the run establishes), **Level 2** evidence credibility (rule
applicability confirmations, third-party corroboration — reported as not
established when absent), **Level 3** the buyer business decision (outside the
tool; record via `verovo decisions`). A rule-consistent invoice is not delivery
proof; a failed delivery check is not authorization to withhold payment.

Use `recount` for supported billing exports, `buyer-ledger/` for tool-period
reconciliation and the measurement runners below for technical questions. No
command here uploads data. `delivery` is the review team's effort journal,
not the buyer acceptance command.


## Local spend operations and optimization review

```bash
verovo monitor freeze-baseline --file USAGE --state STATE
verovo monitor track --file USAGE --state STATE
verovo monitor series --state STATE --granularity day
verovo monitor notify --state STATE --out ALERTS_JSONL --severity medium
verovo monitor resolution --file ALERTS_JSONL --alert ALERT_ID [--registry AUTHORIZED_REGISTRY_JSON]
verovo sources
verovo sources --check --out-prefix PREFIX
verovo monitor forecast --state STATE --contract FORECAST_JSON
verovo budget check --state STATE --budget BUDGET
verovo budget apply --adapter HOLD_ADAPTER --decision HOLD_DECISION --receipt-out NEW_RECEIPT
verovo budget verify --state STATE --decision DECISION --receipt RECEIPT
verovo budget resume --state STATE --budget BUDGET --recovery RECOVERY --out HISTORY_JSONL
verovo optimize-verify --baseline BASE --final FINAL --contract CONTRACT
verovo optimize-loop create --contract LOOP --out NEW_LOOP_DIR
verovo optimize-loop strategy --dir LOOP_DIR --planning '{}'
verovo optimize-loop tick|status --dir LOOP_DIR --at ISO_TIMESTAMP
verovo optimize-loop pause|resume --dir LOOP_DIR --at ISO_TIMESTAMP
verovo economics --case CASE --json OUT --markdown OUT_MD
verovo human-baseline --human HUMAN_TASKS --agent AGENT_TASKS --contract HUMAN_BASELINE
verovo experiment run --contract CONTROLLED_TASK_RUN --out NEW_RUN_DIR
verovo tool-value --economics-case CASE --json  # derived canonical costs and acceptance
verovo tool-value --file TASKS --json          # declared compatibility input
verovo tool-value-export --file TASKS --design DESIGN --out OUT
```

Monitoring prefers explicit event or operation+attempt identity and retains distinct revisions only when an integer sequence or timezone-aware timestamp proves them newer; historical replay and unordered revisions are refused. Content-hash-only identity remains uncertain. Unit-price drift compares the frozen baseline. Tool-value comparisons prefer derived Canonical Economics, label declared CSV/JSONL separately and require one eligible task/currency/acceptance/cost contract before any interval or difference is calculated.

`economics` returns an `ovo.task-result/1` projection alongside the deterministic amounts. `completed` requires complete cost and buyer-outcome coverage; open allocation or acceptance evidence remains `partial_result` with scoped gaps and a rerun action. The projection never upgrades ROI, payment authorization or realized savings.

Monitoring and notification write only the named local state/outbox files. Alerts remain
`pending_local_delivery`; no email, IM, webhook, external delivery confirmation or
host wake-up is performed. `alert_resolution` emits a shared Problem Resolution Contract;
no retry, pause or supplier disposition is applied. `monitor_forecast` linearly estimates
remaining cost from explicit progress and same-task/currency observations; missing data
stays null, and the estimate is neither a cap nor a final bill. `monitor series`
provides UTC minute/hour/day amounts and retry counts per currency, with half-open
windows and no cross-currency total. Budget `allow/warn/hold/review`
results are advisory signals until an explicit adapter is configured. `budget apply`
requires named authorization plus a matching current hold decision and scope, executes
the configured hold command and reads runtime state. APPLIED requires a stopped
readback with the same budget, scope and hold action, observed no earlier than the decision;
wrong-scope and stale readbacks stay UNPROVABLE. It never implies complete
subsequent-spend coverage or realized savings.
`budget verify` reconciles a matching
stopped runtime readback with complete subsequent-spend coverage. Positive post-stop
charges fail and credits cannot hide them; incomplete evidence stays UNPROVABLE.
This is local consistency evidence, not external-record authentication or runtime contact.
`budget resume` additionally requires named confirmation, current allow/warn status and
running readback; it preserves spend and appends deduplicated local history without
resetting the budget or contacting a runtime. `human-baseline` compares direct cost
plus declared human-minute cost across equal human/agent task contracts; quality drops
and zero-success denominators stay inconclusive, with no causal or realized-saving claim.
`experiment run` executes named local-only control/treatment argv in fresh isolated
processes with timeout/output caps and source hashes; costs stay unknown and no
external actions or causal winner are produced. `optimize-verify` returns a
`keep/rollback/inconclusive` recommendation from observed before/after cost and
quality; it never applies a rollback, claims causality, or books realized invoice
savings. `optimize-loop` persists a named local-only contract and explicitly ticks the same
review when due, preserving source hashes and pause/resume state. It is not a daemon,
configuration writer or applied rollback. Tool-value analysis adds per-arm Wilson and difference Newcombe 95% intervals,
including whether the difference interval covers zero; empty arms stay null and no
interval automatically selects a winner. Population representativeness and selection
bias remain unassessed. Tool-value export writes a new shared experiment contract and preserves
descriptive rather than causal interpretation.

The MCP tool `verovo_economics_ops` exposes the same nineteen paths through actions
`monitor_track`, `monitor_freeze_baseline`, `monitor_series`, `monitor_notify`, `monitor_forecast`, `alert_resolution`, `budget_check`, `budget_verify`, `budget_resume`, `optimize_verify`, `optimization_loop_create`, `optimization_loop_tick`, `optimization_loop_status`, `optimization_loop_pause`, `optimization_loop_resume`, `human_baseline`, `experiment_run`, `tool_value_analyze`, and
`tool_value_export`. It has no network, supplier-contact, enforcement, or
automatic-rollback action.

## Technical measurement checks (offline, deterministic)

```bash
git clone https://github.com/roy-tong/Verovo && cd verovo
python3 conformance/pack/verovo selftest          # Pack fixtures, PASS / FAIL / UNPROVABLE
python3 conformance/pack/verovo conformance \
  --fixture conformance/vectors/external/urusilla-001/agentmeasure_urusilla_fixture_001.events.jsonl
./examples/demo-e2e.sh                                  # 42 calls -> 84 canonical observations, deterministic
python3 conformance/runners/run_metrics.py              # metric conformance vectors
python3 verify_vectors.py                               # receipts / correlation / operation grouping
```

These commands run locally. The Pack reads the caller-supplied FMT-002 fixture;
`selftest` is deliberately separate and only checks repository fixtures. No
network, cloud, or credentials are required.

## What to check, and where

| Question | Runner / artifact |
| --- | --- |
| Do retries inflate counted usage? (one operation vs N attempts) | `conformance/vectors/metric-execution-grain.json` |
| Does a selection rate claim hold at its grain? | `conformance/vectors/metric-selection-rate.json` |
| Do declared operation summaries reconcile against attempt rows? | `conformance/vectors/external/urusilla-001/` |
| Does an operation-grain metric aggregate at the wrong grain? | `conformance/vectors/external/urusilla-002/` |
| Can this trace safely support an operation count at all? | `conformance/evidence/langfuse-demo-traces/` (the 0%-coverage case) |

Verdict vocabulary: `PASS` / `FAIL` / `UNPROVABLE`. Ambiguity is retained in
the reason for an `UNPROVABLE` finding; it is not a fourth public verdict.
Report `UNPROVABLE` as a finding, never as zero.

## Boundaries

- Local by default. Nothing is uploaded; a sanitized sample is shared only with explicit authorization.
- A short sample check is not a full audit and claims no causal effect.
- The Pack CLI and root GitHub Action are shipped on `main`. Until a release
  tag explicitly includes the Pack, pin the Action to the verified immutable
  commit `2cf476d6f7d0fc45401db5a822e1f12de009ac74` rather than a moving branch.
- Provider-side usage questions (who called, how often, production traffic) belong to the open measurement layer and are a future hypothesis. They are not the current commercial entry; current buyer-first scope is in `docs/ipd/README.md`.

Catalog entry: `https://raw.githubusercontent.com/roy-tong/roy-tong/main/agent-tools.json`

## Adaptive strategy decisions

Use the existing MCP optimization tool with action `optimization_loop_strategy`, dir and planning. An owner may include `adaptive_window: {start, end}` in the registered loop contract. A changed authorized input can then be reviewed before the ordinary interval. A tick performs only a selected local review and records its decision ID. Pause and rollback ownership stay with the original product.

Request choices using an empty planning object. Pass the same window, slots, conflicts and observations when submitting the proposal. Windows use timezone-aware `start` and `end`. `slots` maps choice IDs to narrower windows. `observations.for_decision` links feedback to a saved combination. Compare alternatives and return `proposal` with the request’s `basis`, `producer_id`, `decision` (plan, wait, stop), `reason`, `alternative`, `revisit_when` and `phases`. A phase supplies `scope`, `start_when`, `choices`, `rationale`, `observe`, `stop_if`. Only the first starts `now`. Wait/stop use an empty phase list. A wait may include `wake_at`; check again sooner if facts change.


## AI-Native Strategy & Execution Loop (v4 Rust Core)

When auditing AI spend, billing discrepancies, or cost-attribution workflows via `ovo` CLI or MCP (`verovo-mcp` / `ovo mcp`):

1. **Host Semantic Framing:** Clarify billing scope, currencies, dispute constraints, and prohibitions into `facts`, 3–6 `expanded_queries`, and authoritative `exclusions`, then open a session via `ovo_session_open` (using `ovo_experience_catalog` when full strategy context is needed).
2. **Deterministic Rust Verification:** Validate proposed remediation plans with `ovo_session_check` → `ovo_session_commit` (binding `strategy_ids` and `depends_on`), and run exact minor-unit multi-currency checks via `ovo_verovo_reconcile` + `ovo_auth_verify_ed25519` before any billing action or write.
3. **Dynamic Revision:** When late invoices, refunds, or policy overrides arrive, call `ovo_session_observe` so affected nodes invalidate selectively without corrupting settled ledger entries.
