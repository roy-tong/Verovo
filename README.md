# Verovo

<img src="assets/verovo-logo-card.png" alt="Verovo" width="300">

**Know what your agents cost. Know what they deliver.**

Verovo is an open-source tool for teams paying for AI agents — and OVO Lab's unified buyer-side verification flagship. Check a supplier’s bill and five-state delivery **Proof Bundles** against your own records, then use the tasks your team accepted to decide which tools and sources are worth paying for again.

[中文](README.zh-CN.md) · [Buyer guide](docs/buyer-review.md) · [OVO Lab](https://roy-tong.github.io/ovo/en.html) · [Contact](https://roy-tong.github.io/en/support/) · [X @elliwoodtong](https://x.com/elliwoodtong) · [Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml/badge.svg)](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml)
[![PyPI](https://img.shields.io/pypi/v/verovo)](https://pypi.org/project/verovo/)
[![GitHub Stars](https://img.shields.io/github/stars/roy-tong/Verovo)](https://github.com/roy-tong/Verovo/stargazers)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

## A correct bill can still be a bad renewal

Try a synthetic support contract locally. Once installed, the example runs offline without an API key or an upload.

<!--OVO:verovo-stable-->
```bash
pipx install verovo==2.3.0
verovo review --sample
```
<!--/OVO:verovo-stable-->

```text
CHARGES: PASS (1 checks; 0 evidence gaps)
DELIVERY: FAIL (2 checks; 1 evidence gaps)
```

The invoice matches the agreed **$100**. But **5 tasks** needed a human to take over when the buyer allowed **at most 2**. A separate completion record is missing. The buyer can ask for that record and revisit renewal without treating a delivery failure as an overcharge.

```bash
verovo review --sample --html sample-report.html --json sample-report.json
```

Open `sample-report.html` to inspect each rule, observation and evidence gap. For a real review, [provide your own criteria and observations](docs/buyer-review.md).

## Start with the decision you need to make

| Question | Bring | What Verovo gives you |
| --- | --- | --- |
| **Should we pay this invoice?** | One supplier, account, currency and billing period, plus the applicable prices and usage records | [Recalculated charges](examples/showcase/README.md), supported differences and [items that need evidence](docs/ipd/runbooks/buyer-task.md) |
| **Why did spend jump?** | Local Claude Code or Codex logs. Run `verovo sources` to see what is available. | [Runtime reports](docs/feature-status.md) with usage and retry patterns to investigate against the bill |
| **Which tool earns the next task?** | The same tasks, costs and acceptance criteria for each option | [Cost per verified success](docs/task-economics.md), quality differences and missing outcomes |
| **Which sources mattered?** | Presented sources, citations and comparable runs with a source removed | [Content checks](docs/RELEASE-v2.0.0.md) that distinguish exposure, citation and a change in the result |

Keep your gateway. Its logs tell you which calls ran. Verovo combines those records with supplier charges and buyer acceptance. Missing costs and outcomes stay unknown. The buyer decides whether to pay, dispute or renew.

## Would a second search have helped?

Imagine asking an agent to choose a 360° camera for cycling. Did it see the review that tested vibration on rough roads? Did it cite that review? Would removing it change the recommendation? Did the rider buy the camera? Each question needs different evidence.

In a separate [frozen replay of 144 BEIR FiQA financial questions](healthcheck/verovo_healthcheck/fixtures/fiqa-frozen-144/fiqa-source-manifest.json), fetching more results found relevant material for more questions. **Fewer questions kept a relevant result** after the merge.

| Where we checked | Questions with a relevant result |
| --- | ---: |
| First page | 42 / 144 |
| All candidates before merging | 49 / 144 |
| Five results retained after merging | 41 / 144 |

After merging, 4 questions gained a hit and 5 lost one compared with page one. The first option was selected in 141 of 144 decisions in this replay. To test whether order matters in your own setup, vary the order while keeping the task fixed.

[Inspect the replay tests](healthcheck/tests/test_candidate_funnel.py) · [Tool Search routing guide](docs/tool-search-routing.md) · [Offline OpenAI, Anthropic and LiteLLM adapters](extensions/tool_search_adapter/)

## Check the accounting yourself

A single Claude Code message can span several JSONL rows, each repeating the same usage. Counting all three rows of a three-block message triples the apparent cost. Our [source audit of roughly 110 repositories](campaigns/audit-report-2026-09.md) describes five recurring accounting errors and how to reproduce them.

As of December 22, 2026, [26 external projects had merged 27 contributions](https://github.com/search?q=author%3Aroy-tong+is%3Apr+is%3Amerged+-user%3Aroy-tong+merged%3A%3C%3D2026-12-22&type=pullrequests) (20 code/pricing/compatibility/test changes, 1 evaluation sample, 6 directory listings as verified 2027-01-02). See [tokendash #37](https://github.com/zhangferry/tokendash/pull/37) and [OpenLIT #1543](https://github.com/openlit/openlit/pull/1543).

[Browser bill check](https://roy-tong.github.io/ovo/checkup/en.html) · [Accounting benchmark](https://roy-tong.github.io/ovo/benchmark/en.html) · [Verify a proof bundle](https://roy-tong.github.io/ovo/verify/en.html)

## From local checks to an independent directory

**Today** you can audit supported charges, compare tools, test source removal and draft a shortlist locally. Use `verovo route-bench` to compare API tiers and `verovo route-compile` to draft a routing profile. The reference adapters leave production routing unchanged. `pool-settle` simulates how to split a fixed pool without moving money.

**Next** we want to see whether a buyer uses a review to make a real payment or renewal decision and repeats it the following period. Our longer-term goal is an independent directory of tools and content based on comparable task results. Suppliers cannot buy placement. The directory and revenue sharing are [proposals](docs/commercial-narrative.md), pending real-world validation.

[Bring one billing period for review](https://roy-tong.github.io/Verovo/first-look.html#contact) or [contribute a reproducible case](CONTRIBUTING.md). Keep bills, credentials and raw logs out of public issues.

## Developer reference

From a source checkout, try the [synthetic task economics case](examples/task-economics.json). It attributes $43.50 in costs and counts one buyer-verified success. A task with an unverified outcome stays out of the success count.

```bash
git clone https://github.com/roy-tong/Verovo.git && cd Verovo
python3 healthcheck/verovo economics \
  --case examples/task-economics.json \
  --json economics.json --markdown economics.md
```

- [CLI examples](llms.txt) · [Agent Skill](skills/verovo/SKILL.md) · [Buyer Ledger](buyer-ledger/README.md) · [Provider SDK](sdk/README.md) · [Developer guide](docs/developer-guide.md)
- [Product definition](docs/product-definition.md) · [Feature status](docs/feature-status.md) · [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) · [AGENTS.md](AGENTS.md)

## Citation

GitHub generates citation metadata automatically from [`CITATION.cff`](CITATION.cff). For the measurement model and open semantics behind Verovo, you can also cite the accompanying whitepaper, [Measuring Software Used by AI Agents](whitepaper/measuring-software-used-by-ai-agents.md) (v0.3 working draft, not yet peer-reviewed).

<details>
<summary>Packaging and upgrades</summary>

The `verovo` wheel includes `verovo`, `verovo-ledger` and `verovo-mcp`. The `verovo-buyer-ledger` package is a compatibility alias. If you have `verovo-buyer-ledger<1.12`, run `pip uninstall -y verovo-buyer-ledger` before `pip install --upgrade verovo` in that environment. Check the installation with `verovo-ledger doctor`.

Use the source checkout for `benchmark/` and `lab/`, including the conformance pack.

</details>
