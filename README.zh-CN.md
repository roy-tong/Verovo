# Verovo

<img src="assets/verovo-logo-card.png" alt="Verovo" width="300">

**知道 Agent 花了多少，也知道它们交付了什么。**

Verovo 是给 AI 服务买方用的开源核账与交付核验旗舰。用自己的记录核对供应商有没有多收、校验五态任务交付证据包（**Proof Bundle**），再看哪些任务通过了验收，判断下次哪些工具和内容还值得花钱。

[English](README.md) · [买方指南](docs/buyer-review.md) · [OVO Lab](https://roy-tong.github.io/ovo/) · [微信交流](https://roy-tong.github.io/support/#wechat) · [X @elliwoodtong](https://x.com/elliwoodtong) · [Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml/badge.svg)](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml)
[![PyPI](https://img.shields.io/pypi/v/verovo)](https://pypi.org/project/verovo/)
[![GitHub Stars](https://img.shields.io/github/stars/roy-tong/Verovo)](https://github.com/roy-tong/Verovo/stargazers)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

## 账单一分没错，还要续约吗？

先跑一份虚构的 AI 客服合同。安装后，示例在本地离线运行，无需 API 密钥，也不用上传账单。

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

账单上的 **100 美元**和约定一致。买方只允许**最多 2 项**任务转人工，实际却有 **5 项**。另有一条完工记录缺失。买方可以要求供应商补齐记录，再决定是否续约。仅凭交付未达标，无法认定供应商多收费。

```bash
verovo review --sample --html sample-report.html --json sample-report.json
```

打开 `sample-report.html`，逐条查看约定、实际记录和缺失的证据。要核自己的账，按[买方指南](docs/buyer-review.md)填入验收标准和实际记录。

## 你现在要做哪个决定？

| 想弄清的问题 | 准备什么 | Verovo 能给你什么 |
| --- | --- | --- |
| **这张账单该付吗？** | 一家供应商、一个账户、一种币种、一个账期的账单，附价格约定和用量记录 | [按支持的规则复算费用](examples/showcase/README.md)，列出有依据的差额和[待补证的明细](docs/ipd/runbooks/buyer-task.md) |
| **这个月为什么突然变贵？** | 运行 `verovo sources`，查看本机有哪些 Claude Code 或 Codex 日志 | [分来源的用量报告](docs/feature-status.md)，方便把异常重试与账单逐项核对 |
| **同一批任务，下次用哪个工具？** | 每个工具的任务记录、成本和统一的验收标准 | [每完成一项合格任务的成本](docs/task-economics.md)、质量差异和未确认的结果 |
| **哪篇内容影响了答案？** | Agent 看到了哪些资料、引用了哪些资料，以及移除某个来源后的对照结果 | [内容核验记录](docs/RELEASE-v2.0.0.md)，分别看资料是否出现、是否被引用、移除后结果是否改变 |

继续用现有网关记录调用。Verovo 把调用、供应商收费和买方验收结果放在一起核对。缺少证据的成本和结果保留为未知，付款、争议和续约由买方决定。

## 多搜一页，答案会更好吗？

假设你让 AI 挑一台适合骑行的全景相机。那篇测了颠簸路面防抖效果的评测，AI 看到了吗？引用了吗？拿掉它，推荐会变吗？你最后下单了吗？这四件事需要分别找证据。

我们用另一组公开数据做了[144 道 BEIR FiQA 金融检索题的离线回放](healthcheck/verovo_healthcheck/fixtures/fiqa-frozen-144/fiqa-source-manifest.json)。扩大搜索后，更多题找到了相关资料。但合并结果后，**最终保留相关资料的题反而少了**。

| 检查阶段 | 有相关资料的题数 |
| --- | ---: |
| 只看第一页 | 42 / 144 |
| 汇总全部候选结果 | 49 / 144 |
| 合并后只留前 5 条 | 41 / 144 |

和第一页相比，最终结果新增了 4 道命中题，也挤掉了原先命中的 5 道题。这次回放中，144 次选择有 141 次选了第一项。要判断排列顺序是否影响自己的 Agent，可以固定任务，调换候选顺序再测。

[查看回放测试](healthcheck/tests/test_candidate_funnel.py) · [Tool Search 路由指南](docs/tool-search-routing.md) · [OpenAI、Anthropic 和 LiteLLM 离线适配器](extensions/tool_search_adapter/)

## 自己复核一次计费错误

Claude Code 的一条消息可能分成多行 JSONL，每行都带着相同的用量。如果一条消息拆成三行，直接逐行求和就会把成本算成三倍。我们[检查了约 110 个开源仓库](campaigns/audit-report-2026-09.md)，整理出五类常见错误和复现方法。

截至 2026 年 12 月 22 日，[26 个外部项目合并了 27 个 PR](https://github.com/search?q=author%3Aroy-tong+is%3Apr+is%3Amerged+-user%3Aroy-tong+merged%3A%3C%3D2026-12-22&type=pullrequests)（其中 20 项为代码/定价/兼容性/测试修改，1 项为评测样本，6 项为目录收录；2027-01-02 逐项复核）。可查阅 [tokendash #37](https://github.com/zhangferry/tokendash/pull/37) 和 [OpenLIT #1543](https://github.com/openlit/openlit/pull/1543)。

[浏览器账单体检](https://roy-tong.github.io/ovo/checkup/) · [计费工具基准](https://roy-tong.github.io/ovo/benchmark/) · [核验证据包](https://roy-tong.github.io/ovo/verify/)

## 从本地核账到独立推荐目录

**目前**，Verovo 可以在本地按已支持的计费规则核账，也可以移除指定来源做对照。用 `verovo route-bench` 比较 API 档位，用 `verovo route-compile` 生成路由草案。离线适配器不会修改生产路由。`pool-settle` 能试算一笔固定预算如何分配，不会转账。

**下一步**是跟进一个真实账期，记录买方是否据此做出付款或续约决定，以及下个账期是否继续用。长期希望用同类任务的实际表现，建立不接受付费买榜的工具与内容推荐目录。目录和分润机制仍在[规划中](docs/commercial-narrative.md)。

可以[带一个账期来做核验](https://roy-tong.github.io/Verovo/first-look.html#contact)，也欢迎[贡献可复现的案例](CONTRIBUTING.md)。请勿在公开 Issue 中贴出账单、密钥或原始日志。

## 开发者入口

从源码运行[任务成本示例](examples/task-economics.json)。这组模拟任务共归集了 43.50 美元成本，买方确认其中 1 项成功，结果尚未核实的任务不计入成功数。

```bash
git clone https://github.com/roy-tong/Verovo.git && cd Verovo
python3 healthcheck/verovo economics \
  --case examples/task-economics.json \
  --json economics.json --markdown economics.md
```

- [命令示例](llms.txt) · [Agent Skill](skills/verovo/SKILL.md) · [买方账本](buyer-ledger/README.md) · [供应商 SDK](sdk/README.md) · [开发指南](docs/developer-guide.zh-CN.md)
- [产品定义](docs/product-definition.md) · [功能状态](docs/feature-status.md) · [路线图](ROADMAP.md) · [版本记录](CHANGELOG.md) · [AGENTS.md](AGENTS.md)

## 引用

GitHub 会根据 [`CITATION.cff`](CITATION.cff) 自动生成软件引用格式。如需引用 Verovo 背后的度量模型与开放语义，也可同时引用白皮书 [《Measuring Software Used by AI Agents》](whitepaper/measuring-software-used-by-ai-agents.zh-CN.md)（v0.3 工作草案，尚未同行评审）。

<details>
<summary>安装包与旧版升级</summary>

`verovo` 安装包包含 `verovo`、`verovo-ledger` 和 `verovo-mcp`。`verovo-buyer-ledger` 是兼容别名。若已安装 `verovo-buyer-ledger<1.12`，请在同一环境先运行 `pip uninstall -y verovo-buyer-ledger`，再运行 `pip install --upgrade verovo`，最后用 `verovo-ledger doctor` 检查安装。

`benchmark/` 和 `lab/` 仅随源码提供，一致性测试包也需要从源码运行。

</details>
