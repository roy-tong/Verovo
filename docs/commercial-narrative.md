# Agent economic measurement and open-source validation

Updated 2026-12-12. [Product definition](product-definition.md). [IPD baseline](ipd/README.md).

Verovo serves teams accountable for AI agent spending and results. Business and engineering owners explain the work; finance and procurement help with spend and approval; control tests also require an authorized execution owner. Every engagement starts with one task, the available records, the decision date and the person who can act.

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

Tool Portfolio Economics is the long-term buyer-side extension: which tools to retain, replace or fund across comparable tasks and periods. Tool Adoption Analytics is a separate provider-side hypothesis for discovery, presentation, selection and execution diagnostics. The latter is not a current product line and must not turn independent measurement into paid distribution or supplier favoritism.

## Current delivery

The local buyer review combines user-defined criteria, observations, separate conclusions and offline reports. `spend-actions` turns an existing Audit Case into a line-level worklist without executing or authorizing payment. `provider check` validates adapter manifests without claiming live connectivity. Task economics connects direct and allocated cost to verified outcomes. Human review establishes applicable rules, business criteria and actual disposition. [Implementation status](feature-status.md) · [R&D plan](development-plan.md).
