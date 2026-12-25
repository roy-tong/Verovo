# From checking an AI bill to choosing tools and sources

Updated 2026-12-25. [Product definition](product-definition.md). [IPD baseline](ipd/README.md).

A team asks its agent for one market report. The agent retries a search, buys a second page of results and sends several workers to read the same sources. Finance needs to know whether the supplier charged the agreed price. Engineering needs to know whether the extra work improved the report enough to repeat it.

Start with one supplier, account, currency and period. Reconcile buyer records with the supplier’s bill, identify the person who can act and record their decision. For tool selection, compare the same tasks under the same acceptance criteria. A gateway can supply execution records. The buyer supplies the terms, outcome evidence and decision.

## Three questions with independent evidence

| Layer | Question | Evidence and output |
| --- | --- | --- |
| Audit the Money | Should this charge be paid, held or sent back for evidence? | Supported charge recounts, applicable rules, buyer observations, line-level spend actions, budget and stop receipts |
| Measure the Behavior | What work happened between the task and the charge? | Task/run linkage, candidate presentation where observable, attempt/operation grain, retry and outcome coverage, cost per verified success |
| Attribute the Value | Which tool or workflow deserves the next comparable task? | Comparable cost and acceptance analysis, controlled interventions, quality changes and explicit uncertainty |

A correct charge can still fund ineffective work. A correct delivery review does not prove that a tool caused the result. The three layers share task-linked evidence but never share one opaque score.

## Three first tasks

| First task | Result | Validation result |
| --- | --- | --- |
| One supplier period | Recalculate supported charges, review delivery and produce line-level spend actions with owner roles | The buyer pays, holds, requests evidence or sends a line for vendor review; a second period tests reuse |
| One authorized paid path | Compare stop receipts with subsequent charges, late settlement and bypass paths | The evidence shows what control covered and what happened after the stop; no hard-budget guarantee |
| One private procurement comparison | Fix the agent and acceptance rubric, compare two tools with full task cost and uncertainty | The comparison changes a real choice or remains INCONCLUSIVE; reuse in the next decision is the adoption signal |

These tasks can be performed separately by different owners. Verovo is MIT open source and currently follows an open-source validation route: repeated independent use, one complete real-task case and a second task or third-party contribution are the near-term goals. There is no fixed enterprise rate, launched paid package or recovery guarantee.

## Value and cost

Separate findings, vendor recognition, actual refunds, used credits, control receipts, subsequent charges, review hours, buyer decisions and any service fees. Do not count a proposed claim, an issued-but-unused credit or an intercepted estimate as realized recovery or savings. Do not add the same benefit twice. A useful review can confirm no difference or remain INCONCLUSIVE.

Include acquisition, unsuccessful screening, initial mapping, review, follow-up and maintenance in delivery cost. If every engagement requires substantial new work, treat it as a service rather than claiming software scalability. A future renewal opportunity not yet due is neither churn nor proof of retention. A comparison reused in procurement is stronger evidence than a generated benchmark report, but it is not yet an industry measurement network.

## Provider and technical work

Providers auditing upstream spend are buyers in that transaction. Downstream provider work needs a concrete customer dispute, revenue discrepancy or procurement request. State the commissioning party and retain findings in both directions. Shared technical infrastructure is not proof of two-sided demand.

Open-source rules, adapters, conformance and diagnostics support reproducibility, technical collaboration and distribution. Adoption, fixes and test results have value without being counted as enterprise purchases. OTel/FOCUS mappings, LiteLLM/Langfuse imports, offline mitmproxy and Inspect runners follow actual task blockers rather than forming a mandatory platform. A public ranking, payment network or cross-customer measurement panel remains a separate future hypothesis.

The need for independent third-party measurement is itself a hypothesis. Platforms already hold candidate, selection, execution and charging data. Verovo must prove value through cross-platform comparability, independent charge verification and conflicts between the party selling the work and the party reporting its value—not by assuming that every platform lacks measurement.

## What an independent directory would require

The proposed directory would give an agent a short list of tools and sources for a particular task. Its ordering would depend on comparable cost, quality and coverage. A supplier could request an aggregate diagnostic but could never buy a position or pay a referral fee to influence selection.

1. **Check a real decision.** Record what the buyer did with a bill and whether they repeated the review. A report alone leaves the decision unknown.
2. **Test a private shortlist.** Keep the task and acceptance criteria fixed, vary candidate order and compare alternatives on held-out work. If the shortlist harms quality or the evidence is incomplete, leave the choice open.
3. **Test content contributions separately.** For a cycling camera recommendation, record whether a field review reached the model, whether it was cited and what changed when it was removed. Judge any change against independent tests. A purchase needs separate order evidence, and incremental sales require a valid comparison.

In a separate December 2026 study of 3,120 content experiment records, changing the position of an authoritative-sounding false claim affected error rates differently across models. This motivates testing order and wording independently. The public [144-question FiQA replay](../healthcheck/verovo_healthcheck/fixtures/fiqa-frozen-144/fiqa-source-manifest.json) measures retrieval and selection.

A shared directory and revenue sharing remain proposals. Today, `pool-settle` only simulates allocation of a fixed amount. Any real allocation would need agreed rules, review by the funding and supplying parties, and a dispute process.

## Current delivery

The local buyer review combines user-defined criteria, observations, separate conclusions and offline reports. `spend-actions` turns an existing Audit Case into a line-level worklist without executing or authorizing payment. `provider check` validates adapter manifests without claiming live connectivity. Task economics connects direct and allocated cost to verified outcomes. Human review establishes applicable rules, business criteria and actual disposition. [Implementation status](feature-status.md) · [R&D plan](development-plan.md).
