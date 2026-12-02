# Task economics: technical, financial and business ledgers

`verovo economics` is a local deterministic calculation over an explicit case
file. It does not parse contracts, call vendors, estimate missing invoices or
infer a task from timestamps.

## Input

The case contains:

- `tasks`: the business unit being costed (`task_id`);
- `runs`: agent executions linked by an explicit `task_id`;
- `usage`: technical usage rows, included as money only when
  `financialized=true` and a `cost`, `currency` and `source_ref` are present;
- `documents`: invoices/bills used for coverage and source traceability;
- `cost_items`: money rows; either directly linked to a task or shared and
  linked to an `allocation_rule`;
- `allocation_rules`: `equal`, `headcount` or `revenue`, each with a version;
- `outcomes`: success/failure/pending/reverted; success enters the denominator
  only when `verified=true` and `source_ref` is present;
- `loss_events`: separately reported confirmed losses, never mixed into ordinary
  task cost.

The machine-readable schema is
[`healthcheck/schemas/task-economics.schema.json`](../healthcheck/schemas/task-economics.schema.json).

## Output

For each task: direct cost, allocated shared cost, fully loaded cost, verified
success flag and verified value. At the case level: fully loaded cost, verified
success count, cost per verified success, verified value, ROI (or null with a
reason), loss events, coverage, duplicates and unallocated items.

`task_result` follows `ovo.task-result/1`. Complete financial coverage and a
complete buyer-outcome denominator produce `completed`; otherwise the calculated
subtotals remain available as `partial_result` with scoped `cost_allocation` or
`business_acceptance` gaps and a `verovo.economics` rerun action. This projection
does not change any amount or evidence grade and never turns partial economics
into ROI, payment authorization or realized savings.

## Hard boundaries

- No cross-currency aggregation or hidden FX conversion.
- Duplicate `cost_id` or `source_ref + amount + currency + period + vendor`
  rows are not summed twice.
- A run without a known `task_id` is unallocated; time proximity is not a link.
- Shared cost without a known allocation rule is unallocated, not smeared over
  tasks.
- Unverified outcomes and values stay out of the success denominator and ROI.
- Missing costs stay `unallocated`; they are not treated as zero.
- Historical allocation and ROI are not causal proof. Optimization suggestions
  require a controlled follow-up before any saving is called realized.

## CLI

```bash
verovo economics --case case.json --json out.json --markdown out.md
verovo economics --case case.json --details
```

The default terminal report leads with confirmed cost, buyer-verified outcomes,
open business items and the next step. `--details` adds calculation rows,
coverage and audit detail. JSON and Markdown outputs keep their complete
contracts. The command is read-only with respect to the case and writes only the
requested output paths.

## Telemetry identity and cost projection

`telemetry-import` reconciles the input before any economics projection. Direct
`normalize(rows, source, *, locations=None, strict=True)` and `load(...,
strict=True)` library calls keep their fail-fast behavior. CLI and MCP use
`strict=False`: valid observations are returned with located rejects and numeric
`raw`, `accepted`, `duplicates`, `invalid` and `unsupported` counts. The identity
`raw = accepted + duplicates + invalid + unsupported` always holds, and
`count == accepted == len(observations)`. JSONL locations use one-based `line`,
CSV locations use one-based `row` including the header, and nested JSON uses a
JSON Pointer. A repeated identity with identical normalized content is an exact
duplicate; changed content under a stable identity is an invalid identity conflict.
Rows without `operation_id` use their normalized content fingerprint: exact repeats
are duplicates in both strict and reconciliation modes, while changed anonymous
content remains a separate observation because it has no stable identity to conflict
with. Mixed grains, malformed JSON/JSONL and unreadable container shapes remain
whole-batch errors. In particular, scalar OTel `attributes` are a controlled
whole-batch error on both CLI and MCP, not a row-level reject or uncaught `TypeError`.

Optional mappings create only explicit `Request` or `Span` to `Attempt` to
`Operation` to `Task` chains. Requests/spans match on both telemetry `source` and
the corresponding external ID; sources without those objects can use an
`observations` mapping with source-scoped `external_ids` and an `attempt_id`.
Every object and edge carries its mapping reference. Request/Span object and edge
identity includes source, so equal object IDs from different sources do not collapse;
conflicting duplicates within one source fail closed. A direct observation mapping
is only for observations without a Request/Span external ID: combining it with a
protocol-identified observation is ambiguous and never overrides the protocol
candidate or enters economics. Missing candidates are `unresolved`; multiple
candidates are `ambiguous`; neither enters economics. Timestamps, models and amounts
are never association fallbacks, and separate attempt IDs remain separate retries.

```json
{
  "requests": [{"id": "request-1", "source": "litellm", "request_id": "r1", "attempt_id": "a1"}],
  "spans": [{"id": "span-1", "source": "otel", "span_id": "s1", "attempt_id": "a2"}],
  "attempts": [{"attempt_id": "a1", "operation_id": "op1"}],
  "operations": [{"operation_id": "op1", "task_id": "task-1"}],
  "tasks": [{"task_id": "task-1", "type": "support"}],
  "outcomes": [],
  "period": {"start": "2026-12-01", "end": "2026-12-02"}
}
```

```bash
verovo telemetry-import --file rows.jsonl --source litellm --mappings mappings.json --json
```

MCP tool `verovo_telemetry_import` accepts the same `file`, `source` and optional
`mappings` (an object or local JSON path). Its output is the same projection with
the reconciled input under `batch`. Each `economics` entry is scoped to one task,
grain and currency and contains the explicit canonical case plus the unmodified
`task_economics.evaluate` result. Charge identity is source-scoped by default:
the canonical task-economics input uses the reserved `source:` namespace with percent-encoded `source:<source>:<charge_id>` components. This cannot collide with an explicit `canonical:<canonical_charge_id>`, even when the literal source name is `canonical`. The same raw ID
in two sources stays as two costs and adds an open `cross_source_charge_collision`
item and scoped findings; neither row becomes `represented_by_bill`. Cross-source
deduplication is allowed only through explicit `charge_mappings` entries containing
`source`, `charge_id`, and `canonical_charge_id`. Every representation mapped to one
canonical charge then uses `canonical:<canonical_charge_id>` consistently.

Within each source-scoped or explicitly canonical identity, exact amount/currency
representations are counted once across tasks, grains and currencies; later
cross-partition representations become `represented_by_bill`, and every affected
partition receives a duplicate finding. Amount/currency conflicts mark every
occurrence open/non-allocatable, add scoped mismatch findings and add a global open
item with all association/partition references. Conflicting charge IDs on one
association are also open/non-allocatable and cannot yield a complete precise cost.
Any charge group containing an unknown amount or currency instead keeps every
occurrence open/non-allocatable, including otherwise known occurrences. Unknown
rows are never suppressed as `represented_by_bill`; every affected partition has
canonical unallocated/open coverage and a `charge_coverage_unknown` finding, never
a complete zero. No cross-partition total is calculated. Missing cost or currency adds an open item;
`UNKNOWN` is only the case partition label for missing currency, not an assumed
real currency. There is no cross-task/grain/currency grand total, verified-bill
conclusion or LLMOps dashboard.

The association projection introduces no new `schema` URI: it uses `kind:
verovo.telemetry-identity-projection`, while observations and batches retain
their existing `verovo.telemetry-observation/1` and `verovo.telemetry-batch/1`
contracts.

## Human alternative baseline

```bash
verovo human-baseline --human human-tasks.jsonl --agent agent-tasks.jsonl \
  --contract human-baseline.json --json
```

A `verovo.human-baseline/1` contract binds one comparable task group, task type, acceptance rubric, currency, minimum sample, quality requirements, human hourly cost and its source/method. Human and agent files contain separate `human` / `agent` arms with unique task IDs, success, direct cost and non-negative `human_minutes`. Fully loaded cost is direct cost plus human minutes × hourly cost / 60 for both arms.

The output compares cost per task, cost per verified success, success rate and human minutes per task. `lower_observed_cost` requires enough tasks, no quality-guardrail breach, lower cost per task and no higher cost per success. Zero-success arms keep cost per success unknown and the comparison inconclusive. Differences remain descriptive, unreconciled and non-causal; they are not realized invoice savings or a procurement decision. MCP action `human_baseline` shares the evaluator.

## Reconciliation and recovery rules

A shared `charge_id` identifies the same financial charge only within one source. To reconcile usage and bill records from different sources, supply an explicit `charge_mappings` entry for each source-local ID and the same `canonical_charge_id`. The first linked row is counted and later representations become review findings; reconcile mismatched amounts before using the result. Without these explicit mappings, same-named charges from different sources remain distinct, visible costs with an open collision item.

Repeated task/source/status outcome records are counted once. Conflicting verified task states (including a later reversal) exclude that task from success and value until the caller supplies a reconciled snapshot. Verification fields must be JSON booleans, and business value needs a source reference. A verified value of zero yields ROI -1 when costs are positive.

Shared expenses use largest-remainder cent allocation. Confirmed losses need a known task and source and are deduplicated by loss identity; estimates remain visible but are excluded from confirmed totals. These are input-contract checks, not independent verification of financial documents.

ROI is withheld when any input remains unallocated: partial attributed costs are not a complete denominator. Reconcile those records first.
