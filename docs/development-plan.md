# Verovo R&D plan

2026-12-12 · Baseline v1.12.0 · 16-week planning window · [中文](development-plan.zh-CN.md)

This is an execution plan, not a public release commitment. Durations are planning assumptions; each phase advances only with replayable evidence. [Product definition](product-definition.md) owns scope and [AGENTS.md](../AGENTS.md) owns engineering constraints.

## 0. What the work must deliver

Turn “give every agent task an economic record” into one product chain:

```text
Task / Acceptance / Owner
  → Decision / Candidate Set / Selection
  → Operation / Attempt / Result
  → Charge / Authorization / Control Receipt
  → Accepted Outcome / Complete Cost
  → Pay / Hold / Supplement / Replace / Keep
```

| Layer | Buyer decision | Existing base | This cycle adds |
| --- | --- | --- | --- |
| Audit the Money | Pay, hold, request evidence or ask the vendor to review | `review`, `canonical_finance`, `spend-actions`, `budget verify`, Buyer Ledger | Evidence tiers, payable ranges, evidence impact and one real period |
| Measure the Behavior | Which tool to inspect, what work occurred and how cost was assigned | `discover`, `monitor`, CORE, METRICS, `task_economics` | Candidate presentation, metric sensitivity, multi-step tasks and one shared report |
| Attribute the Value | Keep, replace or select the next option | `tool-value`, `incrementality`, `experiment run`, Lab | Blinded replacement, proxy-versus-experiment comparison and decision utility |

**The north-star metric is decision change rate**: a measurement changes an actual payment, hold, evidence request, tool replacement or procurement choice. Report, command and connector counts are not substitutes.

## 1. Engineering principles

1. **Reuse the existing objects.** CORE remains `Task → Decision Opportunity → Candidate Set / Tool Presentation → Selection → Operation → Attempt → Outcome`. Research-facing Exposure maps to Tool Presentation; Charge belongs to the Financial Case; Incremental Value is derived analysis.
2. **Do not create synonymous fields.** `cost_per_verified_success` remains canonical; the research alias CAT does not enter the schema. CORR `operation_resolution` continues to express operation identity evidence.
3. **Separate facts, constructs and causality.** Missing evidence stays `UNPROVABLE`; invisible candidate presentation stays `UNOBSERVABLE`; descriptive comparisons never become incremental-value claims.
4. **Local, deterministic and replayable first.** Deterministic code owns money, identity, deduplication, statistics and reports. LLM adaptation and explanation remain isolated candidates.
5. **Adapters follow real blockers.** No OTel, FOCUS, LiteLLM, Langfuse or Inspect connector is added without a concrete task that needs it.
6. **Stable and research remain separate.** Unproven capabilities stay in Preview, Lab or `experiments/`; they do not become Stable claims.
7. **Behavioral states are diagnostics only.** ADSEVO remains an internal working label mapped to CORE objects. It is not a new standard, and a state transition is not a causal explanation. Reuse may come from defaults, caching, lock-in or missing alternatives.

## 2. Module map

| Workflow | Existing modules | Planned work |
| --- | --- | --- |
| Measurement contracts | `standard/CORE.md`, `standard/METRICS.md`, `standard/CORR.md`, `registry/vocabularies.yaml`, `schemas/`, `healthcheck/schemas/` | Candidate presentation and selection source, evidence tiers, metric sensitivity and proxy/experiment metrics |
| Consumption verification | `review.py`, `audit.py`, `canonical_finance.py`, `period_intake.py`, `spend_action.py`, `buyer-ledger/` | Payable ranges, evidence requests, supplier disclosure coverage and actual buyer disposition |
| Behavioral measurement | `discover.py`, `claude.py`, `codex.py`, `monitor.py`, `task_economics.py`, `tool_value.py` | Decision-level records, tool review queues, tie handling, clustered intervals and multi-step task packs |
| Spending control | `budget_control.py`, `control_receipt.py`, `control_adapter.py`, `monitor_state.py` | Control-path inventory, one authorized stop, subsequent-spend and bypass coverage; existing receipt logic is reused |
| Value and decisions | `tool_value.py`, `incrementality.py`, `experiment_runner.py`, `experiment_export.py`, `lab/`, `optimization_review.py` | Blinded replacement, paired tests, proxy/experiment comparison and held-out decision utility |

### 2.1 The research coverage map

This map manages research coverage; it does not describe six product subsystems:

| Layer | Research object | Engineering delivery in this cycle | Long-term reserve |
| --- | --- | --- | --- |
| Discovery & Presentation | Eligibility, retrieval, presentation, ranking and selection source | Observable fields, missing states and discovery diagnostics in one harness | Cross-harness comparability and distribution bias |
| Behavior | Task penetration, attempts, operations, retries and fallback | Unified grains, review queues and metric sensitivity | Behavioral baselines across task categories |
| Consumption | Usage, expected charges, bills, authorization and stopping | Evidence tiers, a real period and control receipts | Cross-supplier reconciliation bases |
| Outcome | Acceptance, quality, rework and complete cost | Acceptance and Cost per Verified Success on the same tasks | Monetized business value and risk |
| Incremental Value | Availability, replacement, portfolio and presentation interventions | A minimal Availability / Replacement Lift pilot | Presentation / Complementarity Lift |
| L6 Portfolio | Reuse, replacement, task expansion, longitudinal cost and dependency concentration | A longitudinal baseline beginning with the second period | Tool portfolio procurement and the provider-side Adoption Analytics hypothesis |

ADSEVO A/D/S/E/V/O is only a diagnostic view over these records: Availability maps to eligibility and authorization; Discovery separates Retrieved from Presented; Selection records decision authority; Execution reuses Operation/Attempt; Verification reuses financial and control evidence; Outcome reuses independent acceptance. Missing states remain `UNOBSERVABLE` or `UNPROVABLE`, never inferred.

## 3. Sixteen-week milestones

| Milestone | Weeks | Work package | Exit gate |
| --- | --- | --- | --- |
| M0 Measurement contracts | 1–2 | WP0 | G0: schemas, metrics, fixtures and replay pass |
| M1 Consumption verification | 3–5 | WP1 | G1: constructed cases are decidable, reports replay and evidence impact is explicit |
| M2 Behavioral measurement | 3–6, parallel with M1 | WP2 | G2: decision records work in one harness and metric results recompute |
| M3 Control evidence | 6–8 | WP3 | G1/G3: one authorized stop, with subsequent charges and bypasses separated |
| M4 Tool-incrementality pilot | 7–12 | WP4 | G3: the minimal intervention chain works, or the result is explicitly undecidable |
| M5 Decision utility | 13–16, conditional | WP5 | G4: measurement changes one real choice; otherwise the metric is revised |
| M6 Real-period dogfood | 1–16, parallel | WP6 | G1/G4: actual disposition plus second-period reuse |

M4 waits for M2 decision-level observations and multi-step tasks. M5 waits for usable incrementality estimates from M4. M6 does not block engineering, but it is the only path that can prove real payment and renewal value.

## 4. Work packages and acceptance

### WP0 — Measurement contracts (M0)

**Deliverables**

- Extend rather than replace CORE objects with `eligible_task_set_ref`, `retrieved_candidate_ids`, `presented_candidate_ids`, `presentation_order`, `selection_source`, `abstained`, `prompt_version` and `harness_version`. Retrieval and presentation retain separate evidence; order and selection source are not collapsed.
- Maintain an ADSEVO research coverage matrix mapped to CORE/CORR/METRICS. Reference existing objects first; a new enum requires proof that the existing vocabulary cannot express the observation.
- Use the frozen research evidence tiers `invoice_only / contract / events / state_version`, with a projection manifest and content hash per tier.
- Add two metric contracts:
  - `decision_reversal_rate`: rankable task queues form the denominator; report necessarily changed, tie-dependent and unchanged lists; fix tie handling and task-cluster bootstrap.
  - `proxy_experiment_disagreement`: only cohorts where both proxy and experiment produce a direction enter the denominator; zero denominator returns `cannot_estimate`, never 0%.
- Promote the research assets into small public regression fixtures: GS-02 invoice, contract and event projections, τ² per-task aggregates, and FiQA per-question outcomes with hashes. Large upstream datasets remain external under their own licenses.
- Update `docs/`; managed enum changes start in `registry/vocabularies.yaml`, followed by the generator rather than hand-edited consumers.

**Acceptance**

- Normal, boundary and fail-closed vectors exist; existing schema and protocol suites do not regress.
- Every fixture regenerates from input to report with matching hashes.
- `python3 registry/validate_metrics.py` and `python3 scripts/gen_vocab.py --check` pass.

### WP1 — Consumption verification (M1)

**Deliverables**

- Add evidence-tier projections, `payable_range` and `evidence_request` to `review.py`, `canonical_finance.py` and `spend_action.py`: name the missing record and how it could change the conclusion.
- Group operations only with explicit IDs, structural correlation or business receipts. Otherwise attempts remain unresolved and no unique-operation count is invented.
- Add supplier disclosure coverage for retry/session, human takeover and no-response rules: disclosed, undisclosed or not applicable. Undisclosed creates an evidence request, not an overcharge verdict.
- Lead the buyer report with pay/hold/evidence recommendations, then differences, evidence and gaps. Heterogeneous risks never collapse into one loss total.

**Acceptance**

- GS-02 is undecidable at the invoice and contract levels and distinguishes 400 operations payable at USD 360 from 100 operations payable at USD 90 at the event level; the USD 270 difference recomputes.
- Every evidence request maps to a concrete field or record; removing that record lowers the conclusion as specified.
- `spend-actions` never executes or authorizes payment; `proof replay` returns the same result for the same input.

### WP2 — Behavioral measurement (M2)

**Deliverables**

- Extend one real harness adapter, preferring the existing Claude Code path, to record the eligible task-set reference, retrieved candidates, actual presentation, order, selection source and abstention. Unsupported source fields remain `UNOBSERVABLE`; call logs are not reverse-engineered into presentation.
- Emit availability → retrieval → presentation → selection → execution → acceptance breakpoint diagnostics. These identify stages needing review; a difference does not automatically establish a retrieval, ranking, quality or preference cause.
- Add a pure-function module `healthcheck/verovo_healthcheck/tool_metrics.py` (planned name) for participating runs, final-round runs, attempts, operations and tied review leaders.
- Add no new public command initially. Surface the tool review queue and metric sensitivity in the existing buyer report and structured `tool-value` output.
- Build a multi-step task pack with at least two tool decisions and independent acceptance per task. Single-step tasks report that the proxies are inseparable.

**Acceptance**

- The τ² regression reproduces the primary comparison: 23/114 necessarily changed, 91 tie-dependent, plus model-stratified results; intervals use task-cluster resampling.
- No presentation rate or conditional selection rate is emitted when candidate presentation is unobservable.
- Changing a metric changes only the declared ranking and sensitivity output, never the source events, amounts or acceptance records.

### WP3 — Control evidence (M3)

**Deliverables**

- Reuse `budget_control.py`, `control_receipt.py` and `control_adapter.py`; do not rebuild the control engine.
- Add a control-path inventory for accounts, keys, runtimes, bypasses and execution points, with controlled, uncontrolled and unknown coverage.
- Execute one explicitly authorized stop on a paid path. Preserve the decision, adapter receipt, runtime readback, complete subsequent observation window, late-settled charges and new post-stop charges.
- Report detection, warning, effective stop and actually avoided spend separately. No realized saving is calculated without complete subsequent bills.

**Acceptance**

- Credits cannot hide positive post-stop charges; incomplete coverage or ambiguous ordering remains `UNPROVABLE`.
- At least one real authorized-stop evidence package replays. Without authorization, this item remains explicitly unexecuted.
- Local fake-runtime tests are never presented as production-control proof.

### WP4 — Tool-incrementality pilot (M4)

**Deliverables**

- Extend `tool-value` with a pre-registered paired experiment input (planned `--experiment-case`). Pair by `task_id`, `condition` and `presentation_hash`; hold menu text, position and order fixed while varying only the backend implementation.
- Add paired differences, exact McNemar and task-cluster bootstrap to `incrementality.py`, retaining the existing Wilson/Newcombe implementations rather than creating a conflicting statistics stack.
- Extend `experiment_export.py` with proxy-versus-experiment comparison: the same runs carry participation, calls, final-round presence, cost and intervention outcomes. No direction or zero denominator produces `INCONCLUSIVE` / `cannot_estimate`.
- Run the minimal E4: 30–50 multi-step tasks, 2 agent configurations, 3 tool configurations and at least 3 repeats per condition. This is a development experiment; formal sample size requires variance and power analysis.
- Run **Availability Lift** (whether a capability is offered) and **Replacement Lift** (fixed presentation, changed implementation) separately. **Presentation Lift** and **Complementarity Lift** require their own presentation controls and dependency designs and do not start this cycle. Marginal contributions of complementary tools are not summed; Shapley or payoff allocation is a separate research question.

**Acceptance / go-no-go**

- Technical chain: randomized assignment → complete execution → independent acceptance → attributable cost, all reviewable.
- Information chain: the same runs produce proxy metrics and incrementality estimates.
- Decision chain: a disagreement rate is computable, or the zero denominator is demonstrated explicitly.
- If any condition fails, incrementality remains in Lab or the experiment directory and does not enter Stable.

### WP5 — Decision utility (M5, conditional)

**Deliverables**

- Evaluate five strategies on held-out tasks: LLM choice, semantic relevance, lowest call price, historical success rate and task-level value with complete cost.
- Reuse `optimization_review.py` and Lab for task, version, assignment, acceptance, cost and guardrail records. Report success, complete cost, rework, latency, budget-overrun share and decision change rate.
- Provide offline evaluation and procurement review only. Do not implement a production router or change routing automatically.

**Acceptance**

- At least one real choice changes because of the measurement without breaching quality guardrails; otherwise revise the metric and withhold routing recommendations.
- Held-out tasks never enter metric fitting. Small samples, incomparable tasks or incomplete outcome coverage remain `INCONCLUSIVE`.

### WP6 — Real-period dogfood (M6, parallel)

**Deliverables**

- Select one real supplier, account, period and responsible owner, preferably the team’s own agent spend.
- Collect the available six sources: supplier bill, supplier usage, buyer execution records, contract and authorization, financial payment, and delivery/acceptance. List gaps separately.
- Use Buyer Ledger, `canonical_finance`, `spend-actions` and `proof` to produce line-level dispositions and record actual payment, hold, evidence request or vendor review.
- Reuse the same basis in a second period and record changes in manual work, conclusions and reuse blockers.
- Beginning with the second period, retain an L6 longitudinal baseline: Repeat Selection, Replacement Rate, Task Category Expansion, Longitudinal Cost and Dependency Concentration on comparable tasks. Label task distributions and periods, do not create a composite portfolio score, and never interpret reuse as loyalty.

**Acceptance**

- One real period replays from source inputs; at least one actual buyer disposition is recorded; a second period completes the same review.
- Raw customer data, credentials and logged-in browser profiles never enter the public repository. Public cases contain only reviewed minimal evidence.

## 5. Planned release train

These are planned minor releases. Actual versions and dates are governed by the CHANGELOG and release verification.

| Planned release | Content | Entry condition |
| --- | --- | --- |
| v1.1 | Measurement fields, evidence tiers, payable ranges, evidence requests and disclosure coverage | G0 + WP1 acceptance |
| v1.2 | Decision-level observations, tool review queues, metric sensitivity and real control evidence | G2 + WP3 acceptance |
| v1.3 | Blinded replacement, proxy/experiment comparison and decision-utility reporting | G3; production routing excluded |

Each release verifies that wheel metadata and `verovo --version` agree. After a merged release, fast-forward the main worktree as required by AGENTS.md. Unfrozen research results never become Stable capabilities.

## 6. Engineering quality gates

```bash
cd healthcheck && python3 -m unittest discover -s tests
cd .. && python3 healthcheck/verovo selftest
python3 registry/validate_metrics.py
python3 scripts/gen_vocab.py --check
python3 conformance/runners/run_metrics.py
python3 conformance/runners/run_outcome_audit.py
python3 conformance/runners/run_delegation.py
python3 conformance/runners/run_sse_usage.py
python3 -m unittest discover -s tests
python3 scripts/seo_check.py
```

Every new metric needs normal, boundary and fail-closed vectors. Every experiment preserves preregistration, assignments, input/code hashes, raw outcomes and replay. Every adapter declares admission, resource limits, cleanup and coverage. Red CI blocks merge.

## 7. Metrics and review cadence

| Category | Metrics | Basis |
| --- | --- | --- |
| Engineering | Test/vector pass rate and replay agreement | Same inputs, rules and versions reproduce the conclusion |
| Evidence | Evidence-tier, operation-attribution and decision-observation coverage | Separate denominators for amount, attempts and decision opportunities |
| Evidence | Discovery-chain observation coverage | Separate denominators for availability, retrieval, presentation, selection, execution and acceptance; invisible stages remain separate |
| Product | Decision decidability and evidence-request closure | Decisive recommendations ÷ applicable tasks/lines; evidence changes or confirms the conclusion |
| Research | Decision reversal and proxy/experiment disagreement | Zero denominator returns `cannot_estimate`; null results are reported |
| Longitudinal research | Repeat Selection, Replacement and Dependency Concentration | Report only across comparable tasks and periods; no loyalty or composite portfolio score |
| Business | **Decision change rate**, actual period disposition and second-period reuse | Record real actions; report generation is not adoption |
| Open source | Second independent use and third-party contribution | Stars and downloads do not replace a deep case |

Review blockers and evidence every two weeks, and scope every four weeks. New work must serve consumption audit, behavioral measurement or value attribution; add information that current evidence cannot answer; change a decision; and lack a cheaper alternative.

## 8. Risks and stop rules

| Risk | Stop or degrade when |
| --- | --- |
| Real data is unavailable | Publish constructed fixtures and methods only; never claim real error rates, savings or market value |
| Candidate presentation is unobservable | Mark `UNOBSERVABLE`; stop presentation/conditional-selection features rather than inferring them from calls |
| Single-step tasks make proxies identical | Stop disagreement calculations and build a multi-step task set first |
| Samples or interventions are insufficient | Keep development experiments out of Stable and disable automatic selection |
| Control evidence is incomplete | Do not expand real blocking or calculate avoided spend |
| Metrics change no decision | Pause value scoring and routing; revise the construct or return to cost facts |
| Presentation or reuse is misread as preference | Presentation proves only a visible opportunity; reuse must report selection source, defaults, caching, lock-in and available alternatives |
| Buyer and supplier measurement conflict | Pause provider-side Adoption Analytics; never bind independent measurement to paid distribution or supplier preference |
| Integration maintenance exceeds its value | Remove it from the main path and retain file-based input |

## 9. First two weeks

1. Review WP0 schema and metric design; confirm reuse of CORE, CORR and existing fields, complete the ADSEVO research coverage matrix, and avoid parallel names.
2. Freeze the public scope, licenses and hashes of the minimal GS-02, τ² and FiQA regression fixtures.
3. Freeze denominator, tie and zero-denominator rules for `decision_reversal_rate` and `proxy_experiment_disagreement`.
4. Map the eligible set, retrieved candidates, actual presentation, order and selection source for one harness; document why unavailable fields are `UNOBSERVABLE`.
5. Draft the GS-02 payable-range and evidence-request report for human review before implementation.
6. Name the M6 supplier, account, period, owner and decision date; record the blocker if no real object is available.
7. Record the CI baseline and required pre-push commands. Later packages add tests rather than hiding failures behind changed verdicts.

## 10. Implementation status (2026-12-12, v1.12.0)

| Milestone | Status | Current implementation |
| --- | --- | --- |
| M0 Measurement contracts | Implemented | M7.1 Decision Reversal Rate and M7.2 Proxy-Experiment Decision Disagreement registered; DATA adds optional retrieval/presentation/selection fields |
| M1 Consumption verification | Implemented on synthetic evidence | `verovo evidence-review`: 证据层级, payable range, operation attribution and evidence requests; GS-02 two-world regression |
| M2 Behavioral measurement | Implemented on local records | `verovo review-queue`: participation/final/calls, preserved ties and task-cluster bootstrap |
| M3 Control evidence | Implemented on local receipts | `verovo control-coverage`: controlled/uncontrolled/unknown, stop receipt and post-stop spend; avoided spend stays null |
| M4 Tool incrementality | Implemented as paired evaluation | `verovo experiment-pairs`: exact McNemar, paired bootstrap, cost/quality and proxy disagreement |
| M5 Decision utility | Implemented offline | `verovo decision-utility`: Pareto frontier, Cost per Verified Success and decision change; no routing |
| M6 Real period | **Blocked** | Requires a real supplier account, period, six-source records, owner and decision date; synthetic data is not substituted |

All five projections are also exposed through MCP `verovo_economics_ops` as local read-only actions. M6 unlocks the first real-period disposition and buyer action before second-period reuse. M4/M5 real-data pilots also wait for M6; current evidence is synthetic/development-scale. Current verification (2026-12-12): 919 healthcheck tests (4 skipped), 453 Buyer Ledger tests and 71 root tests pass. v1.12.0 adds top-level telemetry identity fields and C-01 contract builders for buyer tasks.

## 11. Out of scope this cycle

- No second CORE, financial engine or experiment engine.
- No universal agent score, public ranking, payment settlement or market-wide value index.
- No production automatic router, general gateway or general trace dashboard.
- No paid provider distribution, tool-loyalty score, Presentation/Complementarity Lift or Shapley payoff allocation; Tool Adoption Analytics remains a separate future hypothesis.
- No expensive per-tool randomized program and no dependency batch added before real tasks require it.
- No production-preference, real-error-rate or realized-saving claim from constructed fixtures, small local samples or a 0.5B model.
