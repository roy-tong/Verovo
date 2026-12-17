# Verovo

<img src="assets/verovo-logo-card.png" alt="Verovo" width="300">

**Know what your agents cost. Know what they deliver.**

Open-source AI economics and financial verification. Audit AI spend back to actual tasks, measure task economics, and evaluate agent and tool value.

*Scope: AI spend verification and task economics, not a model leaderboard or a generic observability dashboard.*

Verovo is independent economic intelligence for AI agents. It helps developers, AI teams, finance and procurement discover abnormal spend, audit supplier charges and compare the real cost of accepted outcomes across tools, models and workflows. The first engagement covers one supplier and one billing period.

[OVO Lab unified website](https://roy-tong.github.io/ovo/en.html) · [中文](README.zh-CN.md) · [Buyer guide](docs/buyer-review.md) · [Replay example](https://roy-tong.github.io/Verovo/examples/replayable-period.html)

**Follow the build:** [X @elliwoodtong](https://x.com/elliwoodtong) · [Join the OVO Lab Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml/badge.svg)](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml)
[![PyPI](https://img.shields.io/pypi/v/verovo)](https://pypi.org/project/verovo/)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

## 30-Second Offline Tryout (Zero API Key, Zero Upload)

<!--OVO:verovo-stable-->
```bash
pipx install verovo==1.14.0
verovo review --sample
```
<!--/OVO:verovo-stable-->

> **30-second zero-upload browser tools:** **[AI Bill Health Check &amp; Shareable Card](https://roy-tong.github.io/ovo/checkup/en.html)** (drop local Claude Code / Codex / OTel JSONL, runs 100% in-browser) · **[110+ AI Cost Tracker Accuracy Benchmark](https://roy-tong.github.io/ovo/benchmark/en.html)** (17 merged upstream PRs, 25+ fixes/adoptions, plus clean passes) · **[WASM Proof Bundle Verifier](https://roy-tong.github.io/ovo/verify/en.html)**.
>
> **Hit a billing or prompt-cache discrepancy?** OpenAI inclusive `cached_tokens` double-counting (up to 8.5x cost inflation), dropped usage on context overflow, or multi-currency invoice drift? **[Open an issue](https://github.com/roy-tong/Verovo/issues/new)** with a redacted JSONL/invoice snippet for a free conformance check, or **⭐ Star** this repo to bookmark the audit fixtures.

## Package boundaries (2026-12-11)

- **Unified `verovo` wheel (repo root `pyproject.toml`)** is the single authoritative distribution: it owns both `verovo_healthcheck` (telemetry import, charge review, task economics, optimization, conformance pack, MCP via `verovo-mcp`) and `buyer_ledger` (`verovo ledger|close|bill-candidate|reproduce|contract|handoff|usage-replay|alloc|acceptance ...` plus the `verovo-ledger` console script and bundled `buyer_ledger/data/` runtime assets).
- **`verovo-buyer-ledger` (`buyer-ledger/pyproject.toml`)** is a thin compatibility alias package (`packages = []`, no console scripts, depends on `verovo>=1.9.1`) so installing or uninstalling it never collides with `verovo`'s ownership of `buyer_ledger`.
- **Legacy migration:** if `verovo-buyer-ledger<1.12` is installed, run `pip uninstall -y verovo-buyer-ledger` before `pip install --upgrade verovo`. On pip 21 a single upgrade command installs `verovo` first and then deletes `buyer_ledger/__init__.py` while uninstalling the legacy alias; `verovo-ledger doctor` detects the resulting namespace package.
- Shared contracts (proof bundle, error semantics, notification outbox) live in `ovo-lab/ovo_acceptance`; Verovo keeps only product semantics and the thin adapters.
- `benchmark/` and `lab/` never enter any production wheel; the source checkout remains the place to run them. A wheel without `lab/` reports `conformance pack not available in this install` instead of pretending the pack ran.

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

## Proof from public audits: 110+ AI cost tools checked, 14+ upstream PRs merged

Most AI billing bugs hide in plain sight: multi-block Claude JSONL rows counted 3x, Codex token counters double-counted after compaction, 1-hour cache writes priced at 1.25x instead of 2x, and vendored price tables drifting 1.2x–5x from published rates.

Our public audit of **110+ repositories** produced **65+ evidence-backed findings across 5 recurring accounting bug classes** and **14+ merged upstream fixes**, including [`langfuse #17117`](https://github.com/langfuse/langfuse/issues/17117) (34k★), [`claude-hud #758`](https://github.com/jarrodwatts/claude-hud/pull/758) (27.9k★), [`litellm #40360`](https://github.com/BerriAI/litellm/issues/40360), [`openlit #1543`](https://github.com/openlit/openlit/pull/1543), [`codeburn #1264`](https://github.com/getagentseal/codeburn/pull/1264), and [`tokendash #37`](https://github.com/zhangferry/tokendash/pull/37).

<p align="center">
  <img src="assets/launch/hero.png" alt="Verovo buyer review output separating confirmed charges, differences, and unprovable items" width="760">
</p>

[Read the Token-Accounting Bug Report](campaigns/audit-report-2026-09.md) · [Inspect claims and reproductions](https://roy-tong.github.io/Verovo/claims.html) · [Verify a Proof Bundle in your browser (WASM)](https://roy-tong.github.io/ovo/verify/en.html)

## How it works

1. **Define the task and acceptance.** Name the owner, task set, business result, applicable rules and decision date.
2. **Connect execution and finance.** Link tasks, runs, tool decisions, attempts, operations, charges and outcomes without merging different grains or currencies.
3. **Audit the money.** Recalculate supported charges, inspect anomalies and verify control scope, readback and subsequent spend.
4. **Measure the work.** Keep tool participation, flow position, response errors and task outcomes distinct; a returned response is not an accepted result.
5. **Compare before choosing.** Use the same task set and acceptance rubric. Report the interval, quality change and incomplete coverage before recommending an option.
6. **Record the actual decision.** Payment, hold, evidence request, replacement or no change is the business result; a generated report alone is not.

Verovo does not need to become another model gateway. Existing gateways and runtimes execute controls; Verovo checks their scope, readback and subsequent evidence.

## Start in two ways

### For agent users

Bring the economic question to your agent — no audit contract or JSON template:

> Check my AI spend for the last month. Find unusual charges and waste, verify the bills you can access, and tell me which models and tools are worth keeping and what can be optimized.

The host agent discovers the runtime records, restates scope and authorization, then runs the audit and returns confirmed amounts, open items and the next step.

### For developers

Install and run the zero-upload offline sample in 30 seconds (see the quickstart at the top), generate an HTML + JSON audit report, or inspect your own local Claude Code / Codex runtime logs immediately:

```bash
verovo review --sample --html buyer-review.html --json buyer-review.json
verovo sources
verovo sources --check --out-prefix /tmp/verovo-source
```

For task-level economics from source:

```bash
git clone https://github.com/roy-tong/Verovo.git && cd Verovo
python3 healthcheck/verovo economics \
  --case examples/task-economics.json \
  --json economics.json --markdown economics.md
```

The terminal report leads with confirmed economics, open business items and the next step; add `--details` for calculation rows and audit detail. Unknown costs, outcomes and ROI stay unknown instead of becoming zero.

## New economic workflows

```bash
# Evidence-tiered payable range and evidence requests
verovo evidence-review --case evidence.json --json

# Tool review priority under participation, final-round presence and calls
verovo review-queue --file requests.jsonl --json

# Control-path coverage, stop receipt and post-stop spend
verovo control-coverage --case control.json --json

# Paired tool experiment: McNemar, paired intervals and proxy disagreement
verovo experiment-pairs --case experiment.json --json

# Held-out strategy comparison; no production routing
verovo decision-utility --case decision.json --json
```

These commands read local records and emit replayable projections. Missing event evidence produces a payable range, not a point estimate; no direction produces `INCONCLUSIVE` or `cannot_estimate`, never 0%.

## Quality and trust

- Confirmed, estimated and unresolved amounts stay separate; potential savings and realized savings are different results.
- Unknown costs, outcomes and ROI remain unknown instead of becoming zero.
- A successful experiment with no observed saving is also an honest outcome.
- OTel, Langfuse, LiteLLM and evaluation runners remain integration counterparts, not proof that every connector is shipped.

## Measurement philosophy

Verovo sits where two mature disciplines meet: financial audit and commercial measurement.

### Track 1 — Financial audit

| Economic activity | Measurement need |
| --- | --- |
| Human commerce | Accounting, internal control, financial audit |
| Enterprise IT | ERP, procurement, reconciliation |
| Internet transactions | Payment verification, ad measurement |
| Cloud consumption | Cloud cost management, FinOps |
| AI model consumption | Token cost, usage management |
| Autonomous agent consumption | Cross-supplier verification, authorization and stop coverage |

### Track 2 — Commercial measurement

| Era | What it measured | What it answered |
| --- | --- | --- |
| Nielsen | Audience attention | How many people were reached |
| Google search ads | Demand and conversion | Did expressed demand convert |
| ByteDance O-5A | Audience relationships | How demand and trust moved |
| Alibaba AIPL | Consumer lifecycle | How transactions and long-term value formed |
| OpenAI ads | Intent in conversation | How commercial information matches intent |
| Verovo | Task, operation, cost and accepted outcome | What the agent did, what it cost and what the result was worth |

The long-term vision has two layers: a user-facing **AI spend audit and optimization service**, and an **agent economic measurement infrastructure** for the agent ecosystem. The two are allowed to have different shapes.

## Roadmap

- **Available now:** local runtime discovery, persistent spend monitoring, anomaly records, advisory budgets and control receipts, independent buyer review, line-level spend actions, task economics, controlled local experiments, evidence-tiered charge review, review queues, control coverage, paired experiments, decision utility and proof replay.
- **Next to build and validate:** eligible, retrieved, presented, ordered and selected records in one real harness, evidence-tiered charge conclusions, metric-sensitivity review queues, blinded tool replacement and a real supplier period with a recorded buyer disposition.
- **Research direction:** calibrated incremental value, measurement-driven tool selection, and longitudinal portfolio measures across periods: reuse, replacement, task expansion and supplier concentration.
- **Adoption goal:** repeated independent use by developers, technical owners and professional reviewers, rather than more cost charts.

See [feature status](docs/feature-status.md), the [R&D plan](docs/development-plan.md) and [the validation roadmap](ROADMAP.md) for current capability and customer-validation boundaries. The [IPD baseline](docs/ipd/README.md) owns product decisions.

## OVO ecosystem

OVO Lab is AI-native professional services. We choose work that benefits from stronger models and general agents, yet still needs professional assets, operations and accountability.

- **Verovo** — AI economics and financial verification: audit AI spend back to actual tasks.
- **Growovo** — revenue growth and sales development: deliver qualified opportunities, not send volume.
- **Askovo** — empirical research and demand validation: validate product decisions with primary evidence.
- **Folovo** — professional information and content operations (early preview): turn sustained information advantage into content.

## Continue

- [Product definition](docs/product-definition.md)
- [Buyer review guide](docs/buyer-review.md)
- [Task economics](docs/task-economics.md)
- [Supported recounts](examples/showcase/README.md)
- [Buyer Ledger](buyer-ledger/README.md)
- [Provider SDK](sdk/README.md) (open measurement layer; future hypothesis, not the current commercial line)
- [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [AGENTS.md](AGENTS.md)

Verovo is MIT open source. Bring one agent environment, one supplier period and one decision to the [buyer task page](https://roy-tong.github.io/Verovo/first-look.html#contact), or join [Discord](https://discord.gg/UqrM8MCXb).
