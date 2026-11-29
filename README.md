# Verovo

<img src="assets/verovo-logo-card.png" alt="Verovo" width="300">

**Know what your agents are worth.**

Open-source agent economic measurement. Audit AI spending, measure task economics, and evaluate agent and tool value.

Verovo is independent economic intelligence for AI agents. It helps developers, AI teams, finance and procurement discover abnormal spend, audit supplier charges and compare the real cost of accepted outcomes across tools, models and workflows.

[OVO unified website](https://roy-tong.github.io/ovo/en.html) · [中文](README.zh-CN.md) · [Buyer guide](docs/buyer-review.md) · [Replay example](https://roy-tong.github.io/Verovo/examples/replayable-period.html)

**Follow the build:** [X @elliwoodtong](https://x.com/elliwoodtong) · [Join the OVO Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml/badge.svg)](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml)
[![PyPI](https://img.shields.io/pypi/v/verovo)](https://pypi.org/project/verovo/)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

## Why we exist

Agents are starting to spend on our behalf. They choose models, call MCP tools, buy API services and run continuously at high frequency. An agent is no longer just a production tool; it is becoming an economic actor.

But supervision and measurement have not kept up. Most users cannot answer how much their agents actually spent, whether those charges were real and authorized, which tools created value, or which spend came from failed retries and redundant work. This is an **accountability gap** between autonomous economic behavior and the ability to verify it. Verovo exists to close that gap.

## The problem: a platform can tell you what it charged. Verovo checks what the work was worth.

Agent platforms, gateways and observability tools already show usage and prices. The buyer still needs an independent answer: which retry created no value, which invoice line needs evidence, and which tool delivers an accepted task at a defensible cost.

Verovo connects agent logs, supplier records and independently accepted business outcomes without turning financial correctness, control, delivery and value into one opaque score.

## What you get

- **Measure the Behavior.** Observe agent selection, calls, execution and real business operations.
- **Audit the Money.** Verify that agent spending is real, accurate, authorized and within budget.
- **Attribute the Value.** Evaluate the actual economic contribution of agents and tools under explicit comparison conditions.
- **Improve the Decision.** Choose better agents, tools and budget allocation.

### Three economic services

| Service | Start with | Business delivery |
| --- | --- | --- |
| **Agent Spend Healthcheck** | Accessible agent logs and usage records | Cost distribution, retries, anomalies and the tasks behind inefficient spend |
| **Independent Bill Audit** | A supplier bill and buyer-side records | Recalculated charges, supported differences, unresolved amounts and dispute-ready evidence |
| **Agent Economics Optimization** | Real tasks, costs and acceptance results | Tool/model comparisons, controlled experiments and an independent review of the optimized result |

A useful first result is direct: **“I found an economic problem I could not see before.”** When no anomaly exists, a reliable bounded review is also a valid delivery.

## Real example: measurement found what a dashboard could not

Verovo grew out of public measurement work across **110+ repositories**, producing **65+ evidence-backed findings across 5 recurring accounting problem classes**. Those reproductions demonstrate technical measurement, not customer savings or paid adoption.

A separate **USD 4.50 synthetic billing difference** shows why historical pricing rules must enter the calculation. It is a fixture, not a customer loss or a recovered amount.

[Read the Token-Accounting Bug Report](campaigns/audit-report-2026-09.md) · [Inspect claims and reproductions](https://roy-tong.github.io/Verovo/claims.html)

## How it works

1. **Discover the actual environment.** Identify supported local agent runtimes and the records they can prove; subscription usage is not automatically a marginal cash bill.
2. **Calculate the economics.** Connect task, operation and attempt identities without double counting revisions or collapsing separate currencies.
3. **Investigate the exception.** Find abnormal cost, retry loops, orphan calls and incomplete evidence.
4. **Audit independently.** Apply explicit supplier rules and keep confirmed, estimated and unresolved amounts separate.
5. **Compare and verify.** Run comparable tasks, measure cost per accepted outcome and review quality before calling an option better.

Verovo does not need to become another model gateway. Existing gateways and runtimes execute controls; Verovo checks their scope, readback and subsequent evidence.

## Quick start

```bash
# Stable
<!--OVO:verovo-stable-->pipx install verovo==1.0.0
verovo review --sample<!--/OVO:verovo-stable-->
# Preview
<!--OVO:verovo-preview-->pipx install verovo==1.0.0
verovo review --sample<!--/OVO:verovo-preview-->
verovo review --sample --html buyer-review.html --json buyer-review.json
```

The offline synthetic review compares explicit charge and delivery criteria with local observations. For task economics:

```bash
git clone https://github.com/roy-tong/Verovo.git && cd Verovo
python3 healthcheck/verovo economics \
  --case examples/task-economics.json \
  --json economics.json --markdown economics.md
```

The terminal report leads with confirmed economics, open business items and the next step; add `--details` for calculation rows and audit detail. The result keeps attributed subtotals when full economics are incomplete. Unknown costs, outcomes and ROI remain unknown instead of becoming zero.

To discover every supported local agent runtime and analyze each without manual log hunting:

```bash
python3 healthcheck/verovo sources
python3 healthcheck/verovo sources --check --out-prefix /tmp/verovo-source
```

## Quality and trust

- Confirmed, estimated and unresolved amounts stay separate; potential savings and realized savings are different results.
- Unknown costs, outcomes and ROI remain unknown instead of becoming zero.
- A successful experiment with no observed saving is also an honest outcome.
- OTel, Langfuse, LiteLLM and evaluation runners remain integration counterparts, not proof that every connector is shipped.

## Measurement philosophy

Verovo sits where two mature disciplines meet: financial audit and commercial measurement.

| Economic activity | Measurement need |
| --- | --- |
| Human commerce | Accounting, internal control, financial audit |
| Enterprise IT | ERP, procurement, reconciliation |
| Internet transactions | Payment verification, ad measurement |
| Cloud consumption | Cloud cost management, FinOps |
| AI model consumption | Token cost, usage management |
| Autonomous agent consumption | Cross-supplier verification, authorization, task economics and value measurement |

The long-term vision has two layers: a user-facing **AI spend audit and optimization service**, and an **agent economic measurement infrastructure** for the agent ecosystem. The two are allowed to have different shapes.

## Roadmap

- **Available now:** local runtime discovery, persistent spend monitoring, anomaly records, advisory budgets and control receipts, independent buyer review, line-level spend actions, task economics, controlled local experiments and proof replay.
- **Next to validate:** authorized production control, complete subsequent-spend reconciliation, a real supplier period and equal-or-better-quality optimization.
- **Adoption goal:** repeated independent use by developers, technical owners and professional reviewers, rather than more cost charts.

See [feature status](docs/feature-status.md) and [the validation roadmap](ROADMAP.md) for live-provider and customer-validation boundaries.

## OVO ecosystem

OVO is AI-native professional services for the three problems that surround building a product:

- **Askovo** — research and validation: decide what is worth building.
- **Growovo** — go-to-market and growth: help the product find real users.
- **Verovo** — economic measurement: know what the work cost and what it was worth.

## Continue

- [Buyer review guide](docs/buyer-review.md)
- [Task economics](docs/task-economics.md)
- [Supported recounts](examples/showcase/README.md)
- [Buyer Ledger](buyer-ledger/README.md)
- [Provider SDK](sdk/README.md)
- [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [AGENTS.md](AGENTS.md)

Verovo is MIT open source. Bring one agent environment, one supplier period and one decision to the [buyer task page](https://roy-tong.github.io/Verovo/first-look.html#contact), or join [Discord](https://discord.gg/UqrM8MCXb).
