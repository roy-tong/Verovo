# Verovo product definition

Product baseline dated 2026-12-12. Implementation notes updated for [v2.0.2](../CHANGELOG.md).

**Document authority.** This file owns product scope and the current capability boundary. The [IPD baseline](ipd/README.md) owns the product decisions, the frozen scenario contract and the remediation plan. `ROADMAP.md` owns current focus; `docs/feature-status.md` owns implementation status. README, llms.txt, the website and the Skill reference these sources and do not redefine the product.

**Verovo helps buyers check AI bills and decide which tools and sources to use again.** A buyer can verify a charge against the agreed price and still find that the work failed acceptance. For a renewal decision, compare full costs and accepted results on equivalent tasks.

It starts from a delegated task, then connects the task's runs, tool decisions,
attempts, operations, charges and independently accepted outcomes. It answers
three questions without collapsing them into one score:

| Layer | Question | Product output |
| --- | --- | --- |
| **Audit the Money** | Was the charge real, correctly calculated, authorized and properly dispositioned? | Supported recounts, independent buyer review, line-level spend actions, budget and stop-receipt evidence |
| **Measure the Behavior** | What work happened between the task and the charge? | Task/run linkage, decision and execution identities, attempt/operation grain, retry and outcome coverage, cost per verified success |
| **Attribute the Value** | Which tool, agent or workflow deserves the next comparable task? | Comparable cost and acceptance analysis, controlled local experiments and quality review; incremental value only when a valid intervention supports it |

Verified monetary value supports ROI calculation; missing evidence remains explicit.
The same records support payment, reconciliation, acceptance, remediation,
renewal and procurement decisions. Provider-side work extends from concrete
transactions rather than defining a second equal-priority market.

### Buyer period decision chain (SC-AUDIT-001)

For a supplier period, keep three judgments separate: **Contract Permissibility**
(what the contract allows), **Transaction Verification** (which economic
operations are evidenced) and **Amount Identification** (whether the evidence
supports a unique payable amount). The buyer then records pay, hold, evidence
request, dispute, renewal or replacement. See
[SC-AUDIT-001](ipd/scenarios/SC-AUDIT-001.md). Delivery acceptance and control
effectiveness are separate reports.

## Users and responsibilities

Business, engineering and team owners are accountable for AI spending or business
results. Finance and procurement help with payment, contracts and approval.
Identify the person who has the records, the person who uses the result and the
person who can commission work; these may be different people.

## Independent review workflows and task economics

| Workflow | Basis | Result |
|---|---|---|
| Charges | Applicable charging rules, account, period and records | Matching items, supported differences and unresolved items |
| Delivery | Explicit business acceptance criteria and observable results | Met, unmet and unprovable requirements, with remediation needs |

A correct charge can accompany inadequate delivery. A failed buyer requirement
does not automatically establish a billing violation. Delivery review can be
commissioned independently of a billing discrepancy. Every result is limited to
the criteria, observations and coverage actually reviewed.

## Objects and current focus

The canonical object chain remains `Task → Decision Opportunity → Selection →
Operation → Attempt → Outcome`; Candidate Set and Tool Presentation describe what
was actually offered. Charges live in the financial case. Incremental value is a
derived analysis, not another usage event. The research-facing names Exposure,
Charge and Incremental Value do not create parallel core objects.

The research map additionally distinguishes **eligible, retrieved, presented,
selected, executed, verified and accepted** states. Retrieved and presented are
different observations; presentation does not prove model attention, and repeated
selection does not prove preference or loyalty. The long-term research coverage map covers
Discovery, Behavior, Consumption, Outcome, Incremental Value and Portfolio. These
are measurement views over the existing objects, not six new subsystems. Provider-
side Tool Adoption Analytics is a future hypothesis; the product stays buyer-first
to avoid confusing independent measurement with a supplier's commercial interest.

The agent's optimization objective, the supplier's billing unit and the buyer's
value measure are separate constructs. An agent may optimize for task success while
a supplier charges per request and a buyer evaluates incremental accepted outcomes.
AI-mediated advertising, where an advertiser pays to influence a human decision,
is also distinct from agent-mediated consumption, where a principal pays for work
performed on its behalf. The two systems may converge, but that possibility is not
a current market fact.

AI applications, coding agents, automation platforms, tools/APIs and model
services are the long-term object map. AI support is an initial application
scenario. Tool-period reconciliation is another concrete buyer task. Broader
coverage requires its own adapters, usable records and customer validation.

The first implementation combines existing local tools and scoped human review.
Review reports carry three separate conclusion levels: rule consistency (what a run
establishes), evidence credibility (explicitly not established by the tool: rule
applicability confirmation, third-party corroboration, coverage), and the buyer
business decision (outside the tool). The levels are never collapsed into a score
and Level 3 never becomes a tool output.
The [buyer review command](buyer-review.md) compares explicit criteria with local
JSON observations and produces separate charge/delivery reports. Supported
recounts and Buyer Ledger remain specialized input and calculation capabilities.
It is not a universal contract parser, autonomous quality judge or refund system.

## Keep these layers separate

- Buyer-first, charges, behavior, delivery and value: product boundary.
- Support, coding, automation, tools and models: objects and scenarios.
- Ledger, rules, SDK, browser access and evidence hashes: capabilities.
- Controlled experiments, decision comparisons and routing profiles run locally. Production routing and real procurement decisions require separate validation.
- Open source, repeated use and actual buyer dispositions: operating evidence.

Provider upstream spend is a buyer task. Provider downstream billing work needs
a specific dispute, revenue discrepancy or procurement requirement. Shared code
does not establish demand on both sides or a network effect.

## Scope changes

State the changed layer, previous scope, proposed scope, reason and review
condition. New engineering capabilities or a narrow experiment do not silently
replace this definition. Customer value, actual payment and repeat purchase are
separate from engineering tests and open-source use. The north-star validation is
a measurement changing a real payment, retention or procurement decision; report
volume is not a substitute.

The current [free measurement runs](https://roy-tong.github.io/Verovo/services.html)
remain free and limited to measurement samples. Verovo currently follows an
open-source validation route; no fixed enterprise rate or recovery guarantee is
published. See [commercial scope](commercial-narrative.md).

## Spend actions and Provider admission (implemented 2026-11-23)

The two product goals share an evidence base but not a single score. AI Spend Assurance asks whether charges occurred, were authorized, were calculated correctly and received a disposition. Agent Value Measurement asks which agent, tool or workflow delivers accepted outcomes at a defensible cost. Financial correctness, control effectiveness, delivery and economic value remain independent conclusions.

`spend-actions` projects an existing Audit Case into ready/evidence/review/unreviewed/partially_settled/settled work items with owner roles and per-currency amount coverage. Only versioned `charge_reviews` bound to normalized source content and contract versions can make a line ready for payment; legacy `clean_charge_lines` alone does not clear it. A Finding marked `realized` becomes settled only when an applied credit matches the finding amount, currency and charge identity; partial credit produces `partially_settled`. Actual payment or vendor review remains outside the tool. `provider check` validates adapter identity, version, readiness, source trust, resource limits, coverage, cleanup and raw snapshot digests. Local `admit` does not claim live connectivity, complete coverage or control effectiveness. See [feature status](feature-status.md) and [Provider contract](provider-contract.md).

The next business validations are an actual buyer disposition on one period, a real authorized stop-receipt reconciliation using `budget verify` against subsequent charges, and one private two-tool procurement comparison. The local receipt/monitor consistency verifier is implemented, but runtime enforcement, authenticated external evidence, public benchmarks and universal connectors are not current capabilities.

## Task economics

`economics` consumes explicit local case files linking tasks, runs, financialized usage, costs and outcomes. See [the contract](task-economics.md). This extends charge and delivery review without treating one as proof of the other. General-purpose automated invoice extraction, causal optimization and insurance are not shipped capabilities. The narrow Buyer Ledger OCR candidate intake below creates review drafts only; it is not a universal invoice parser.

## Canonical narrow finance chain (implemented 2026-11-04)

`canonical_finance.py` and `scripts/run_canonical_finance.py` orchestrate the existing Period Intake, approved Rule Map and Task Economics components rather than adding another financial engine. The supported slice is known CSV/JSONL inputs, one vendor/account/currency, approved per-unit pricing and approved allocation drivers. Unsupported formats and unapproved rules fail closed. Raw OCR/invoice2data documents attached directly to Period Intake remain unreviewed/unbooked; the separately reviewed candidate export below is the only OCR bridge into the existing close input path.

- Missing amount, currency or quantity is `unknown/open`, never a default currency or zero. Related totals stay unknown; attributed subtotals remain separate.
- Allocation coverage and reconciliation are orthogonal: per-currency `allocatable = allocated + unallocated + non_allocatable`, with separate matched/difference/unknown states. Shared costs require versioned drivers and approval; missing weights are not averaged.
- Evidence conclusions are `Invoice Matched`, `Vendor Reconciled`, `Buyer Verified` and `Delivery Accepted`, with source party, collection method, independence and recalculation status. Two vendor exports can at most support Vendor Reconciled; they do not independently prove Buyer Verified.
- Delivery and task-economics evidence is joined through Agent traces, tasks and BuyerOutcome. Cost per Verified Success is not ROI; unverified business value never fills the ROI gap.

### OCR candidate intake (Buyer Ledger, synthetic validation only)

`buyer-ledger bill-candidate add/review/book` is the narrow front door for visible bill text and PNG/JPG/JPEG screenshots. It does not require `invoice2data`; the older healthcheck `invoice-intake` command remains a separate optional invoice2data draft adapter and never books its output. Screenshot OCR uses Verovo's own local macOS Vision runner. Non-darwin local Vision is explicitly unavailable; pasted text and caller-supplied offline OCR lines remain portable alternatives.

The candidate preserves the source bytes and SHA-256, the exact OCR text, line confidence and field-level text spans or image bounding boxes. Missing `vendor`, `invoice_no`, `period`, `currency` and `amount` values remain `null`. Every key field requires named human confirmation; low-confidence or flagged fields also remain queued. Only an explicit `bill-candidate book --by ...` exports reviewed values as an ordinary bills CSV plus `verovo.period-job/1` for the existing close chain. Bad OCR, unresolved fields, line-total mismatches and duplicate vendor+invoice numbers cannot book; mixed currencies are rejected by close import rather than merged or converted.

This bridge neither verifies OCR accuracy nor upgrades vendor evidence into Buyer Verified. The generic counts-only `recount` adapter is not a universal invoice target, and `review` still needs its own explicit criteria and local observations. Booking, close review and signoff do not execute or authorize payment or refunds. See [the OCR command contract](../buyer-ledger/docs/ocr-golden-chain.md).

The complex fixture covers shared API keys, seat fees, buyer-accepted and rejected delivery, and vendor-claimed value. It verifies fully loaded cost and Cost per Verified Success while leaving ROI unknown. This fixture is synthetic, not a production customer result. Real supplier data, FX, general contract parsing, arbitrary invoice formats, external identity/signature verification and OCR accuracy remain unverified.

## Trial routing and clearing scope (2026-12-23)

- **Changed layer:** measurement-driven decision outputs and trial settlement, added to the existing behavior/economics views. The previous scope did not include candidate-slot/context-survival projections, machine-readable routing menus or fixed-pool trial clearing.
- **Scope now:** local candidate and content audits, priced route benchmarks, draft or named-active routing profiles, provider-blinded aggregate diagnostics and integer-minor trial settlement. These outputs reuse existing task economics and evidence contracts rather than introducing a production gateway, second financial ledger or automatic router.
- **Reason:** make measurement actionable for the next comparable task while keeping charges, context survival, buyer acceptance and commercial outcomes separately reviewable.
- **Review condition:** production routing, payment, realized savings and independent-audit claims require separate host authorization, real task evidence and business acceptance. A routing JSON, `TRIAL` settlement or first-party Proof Bundle does not establish any of them.
