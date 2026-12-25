# Verovo

<img src="assets/verovo-logo-card.png" alt="Verovo" width="300">

**知道 Agent 花了多少，也知道它们交付了什么。更要知道哪些工具与信源配得上进上下文。**

开源 AI 经济核验、商业搜索/抓取 API 淘汰漏斗基准与 `Z_safe` 预授权路由编译器。把 AI 支出核到实际任务，量化外部工具在槽位偏见与上下文合并中的真实流失，并一键导出可接入 OpenAI / Anthropic `Tool Search` 与 LiteLLM 的预授权路由配置单。

*边界：独立支出核验、外部工具/信源选型经济性与可重放 Proof Bundle——不是模型排行榜，也不是通用可观测性代理网关。*

Verovo 是面向 AI Agent 的独立经济度量与选型基础设施，帮助研究/导购/情报类 Agent 负责人、开发者、商业搜索与抓取 API 厂商及财务团队发现异常支出、核验账单、实测多步检索/抓取 API 效能（`verovo route-bench`），并在同一验收标准下比较每次合格交付的真实成本（`cost_per_verified_success`）。

[OVO Lab 统一官网](https://roy-tong.github.io/ovo/) · [English](README.md) · [Tool Search 路由文档](docs/tool-search-routing.md) · [买方指南](docs/buyer-review.md) · [重放示例](https://roy-tong.github.io/Verovo/examples/replayable-period.html)

**关注研发进展：**[X @elliwoodtong](https://x.com/elliwoodtong) · [加入 OVO Lab Discord](https://discord.gg/UqrM8MCXb)

[![CI](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml/badge.svg)](https://github.com/roy-tong/Verovo/actions/workflows/conformance.yml)
[![PyPI](https://img.shields.io/pypi/v/verovo)](https://pypi.org/project/verovo/)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

## 30 秒本地零上传体验（无需 API Key）

<!--OVO:verovo-stable-->
```bash
pipx install verovo==2.0.2
verovo review --sample
```
<!--/OVO:verovo-stable-->

> **为什么 Agent 调用外部搜索/抓取 API 会悄悄失血（`v2.0.0` 内置哈希锁定 BEIR FiQA 144 题实测复现）：**
> - **97.9% 首位偏见（`141/144`）**：Agent 几乎默认只点菜单第 1 个工具；网关只记录“调了谁”，不记录“当时给模型看了什么候选顺序”。
> - **多搜一页反而丢答案**：多花钱做第二页检索把候选命中从 `42` 提到 `49`（新增 `4` 条独有证据），但 Top-5 上下文合并**挤掉了 `5` 条原有命中**（仅留 `41` 条，净收益为负）。
> - **不换网关直接落盘**：本地零上传运行 `verovo route-bench` 与 `verovo route-compile`，生成 `verovo.routing-profile/1`（`Z_safe`），通过 [`extensions/tool_search_adapter/`](extensions/tool_search_adapter/) 直接喂给 OpenAI `tool_search`、Anthropic `tool_search_tool` 或 LiteLLM。
>
> **30 秒浏览器零上传工具：** **[AI 账单体检与分享卡](https://roy-tong.github.io/ovo/checkup/)** · **[110+ AI 计费工具精度基准](https://roy-tong.github.io/ovo/benchmark/)**（`27` 个 PR 已合入 `26` 个外部开源仓，合计覆盖 `71,541★`） · **[WASM Proof Bundle 离线核验器](https://roy-tong.github.io/ovo/verify/)**。

## 包边界（2026-12-11）

- **统一 `verovo` 分发包（仓库根 `pyproject.toml`）**是唯一实现归属：同时打包 `verovo_healthcheck`（遥测导入、账单复核、任务经济性、优化、合规包与 `verovo-mcp`）和 `buyer_ledger`（通过 `verovo ledger|close|bill-candidate|reproduce|contract|handoff|usage-replay|alloc|acceptance ...` 以及独立命令 `verovo-ledger` 调用）。
- **`verovo-buyer-ledger`（`buyer-ledger/pyproject.toml`）**只是兼容别名包（`packages = []`、无 console script、依赖 `verovo>=1.9.1`）；实现文件与运行时资产均由统一 `verovo` 包拥有。
- **兼容升级：** 如果已安装 `verovo-buyer-ledger<1.12`，先执行 `pip uninstall -y verovo-buyer-ledger`，再执行 `pip install --upgrade verovo`。旧 pip 上单条升级命令会先装 `verovo`、再在卸载 legacy 别名时删掉 `buyer_ledger/__init__.py`；`verovo-ledger doctor` 会检测这种 namespace package。
- 共享契约（Proof Bundle、错误语义、通知 outbox）位于 `ovo-lab/ovo_acceptance`；Verovo 仅保留产品语义与薄适配层。
- `benchmark/` 与 `lab/` 绝不进入任何生产 wheel，仍在源码检出中运行；未含 `lab/` 的安装会明确报告 `conformance pack not available in this install`。

## 为什么需要 Verovo

Agent 正在开始代表我们消费。它们选择模型、调用 MCP 工具、购买 API 服务，并以高频率持续运行。Agent 不再只是生产工具，它正在成为一种经济行为主体。

但监督与度量并没有同步跟上。大多数用户无法回答 Agent 实际花了多少钱、这些费用是否真实且经过授权、哪些工具创造了价值，以及哪些支出来自失败重试和冗余操作。这是一个**经济监督缺口**——自主经济行为与核验能力之间的缺口。Verovo 的存在就是为了补上它。

## 问题所在：两笔账、内容四步分离与零买榜冲突

Agent 平台、网关和可观测工具已经能展示用量与价格，但它们本身靠流量和执行赚钱，无法既当裁判又当运动员。一次自治调用背后其实是**两笔完全不同的账**：

1. **第一笔账（费用账：钱有没有多收？）**：按供应商合同与计费规则独立重算收费、去重日志，查不清的金额保持未知而不是补零。
2. **第二笔账（价值账：花得值不值、下一次把预算分给谁？）**：用 `verovo route-bench` 在真实验收任务上实测候选工具（BEIR FiQA 144 任务实测 `97.9%` 默认首位偏置；`3,120` 次位置×话术实验使误选率偏移 `+45.0pp`），并把内容贡献拆分为**读取 → 引用 → 影响判断 → 促成下单**四步分别记账。

Verovo 坚守**零利益冲突底线**：绝不向工具或内容供应商收取买榜回扣，收入只来自买方路由订阅、供应商盲测诊断报告与中立固定资金池清算费。

Verovo 把 Agent 日志、供应商记录和独立验收的业务结果关联起来，不把财务正确性、控制、交付和价值压成一个不透明的分数。

## 你会得到什么

- **度量行为。** 观察 Agent 的选择、调用、执行和真实业务操作。
- **核验资金。** 核验 Agent 消费的真实性、准确性、授权和预算约束。
- **归因价值。** 在明确的对照条件下评价 Agent 和工具的实际经济贡献。
- **改善决策。** 选择更合适的 Agent、工具和预算分配策略。

### 三项经济服务

| 服务 | 从什么开始 | 业务交付 |
| --- | --- | --- |
| **Agent 费用体检** | 可访问的 Agent 日志和用量记录 | 成本分布、重试、异常和低效支出背后的任务 |
| **独立账单审计** | 一份供应商账单和买方侧记录 | 重新核算的费用、有依据的差异、未决金额和可用于争议的材料 |
| **Agent 经济性优化** | 真实任务、成本和验收结果 | 工具/模型比较、受控实验和对优化结果的独立复核 |

有用的首个结果很直接：**“我发现了一个之前看不见的经济问题。”** 没有异常时，一次可靠的、有边界的核验同样是有效交付。

## 公开源码审计实绩：401★，110+ 个 AI 计费工具核查，27 个 PR 合入 26 个外部开源仓（71,541★）

常见 AI 计费与用量统计误差藏在最基础的数据口径里：Claude 多内容块 JSONL 重复计费 3×、Codex 压缩后重发事件重复累加、1 小时缓存写入按 1.25× 而非 2× 错算、内置价表偏离官方价 1.2×–5×。

我们公开审计了 **110+ 个开源仓库**，提交 **65+ 项有代码证据的缺陷报告（覆盖 5 类系统性计费问题）**，已有 **27 个 PR 被外部维护者正式合并到 26 个仓库（合计覆盖 71,541★，含 10 个千星项目）**，包括 [`claude-hud #758`](https://github.com/jarrodwatts/claude-hud/pull/758)（29.4k★）、[`codeburn #1264`](https://github.com/getagentseal/codeburn/pull/1264)（12.2k★）、[`cost-xray #20`](https://github.com/tigerless-labs/cost-xray/pull/20)（4.3k★）、[`openlit #1543 / #1476`](https://github.com/openlit/openlit/pull/1543)（3.2k★）、[`claude-usage #181`](https://github.com/phuryn/claude-usage/pull/181)（2.4k★）与 [`tokendash #37`](https://github.com/zhangferry/tokendash/pull/37)。另在 [`langfuse #17117`](https://github.com/langfuse/langfuse/issues/17117)（38.9k★）与 [`litellm #40360`](https://github.com/BerriAI/litellm/issues/40360) 留有公开议题讨论，未计入合并 PR 数。

<p align="center">
  <img src="assets/launch/hero.png" alt="Verovo 买方账单核验报告截图" width="760">
</p>

[阅读 Token 计量缺陷报告](campaigns/audit-report-2026-09.md) · [查看主张与复现](https://roy-tong.github.io/Verovo/claims.html) · [浏览器零上传校验 Proof Bundle（WASM）](https://roy-tong.github.io/ovo/verify/)

## 如何工作

1. **定义任务与验收。** 明确负责人、任务集、业务结果、适用规则和决策日期。
2. **连接执行与财务。** 关联任务、运行、工具决策、尝试、操作、费用和结果，不合并不同粒度或币种。
3. **审计资金。** 重算有依据的费用，检查异常，核验控制范围、回读和后续支出。
4. **度量工作。** 工具参与度、流程位置、响应错误和任务结果保持分离；返回响应不等于合格结果。
5. **先比较再选择。** 使用同一任务集与验收标准，先报告区间、质量变化和覆盖缺口，再推荐选项。
6. **记录实际决定。** 付款、暂缓、补证、替换或不变是业务结果；生成报告本身不是。

Verovo 不需要成为另一个模型网关。现有网关和运行时负责执行控制；Verovo 核验其范围、回读和后续证据。

## 两种开始方式

### 面向 Agent 用户

把经济问题直接交给你的 Agent，不需要构造审计契约或 JSON 模板：

> 帮我检查最近一个月的 AI 消费，找出异常支出和浪费，核验能够获取的账单，并告诉我哪些模型和工具值得继续使用，哪些可以优化。

宿主 Agent 会先发现运行时记录、复述范围与授权，再完成审计并返回已确认金额、未决事项和下一步。

### 面向开发者

30 秒安装并运行本地零上传离线样例：

```bash
pipx install verovo==2.0.2
verovo review --sample
```

生成 HTML + JSON 核验报告，或直接扫描你本机的 Claude Code / Codex 运行时日志：

```bash
verovo review --sample --html buyer-review.html --json buyer-review.json
verovo sources
verovo sources --check --out-prefix /tmp/verovo-source
```

从源码运行任务经济性示例：

```bash
git clone https://github.com/roy-tong/Verovo.git && cd Verovo
python3 healthcheck/verovo economics \
  --case examples/task-economics.json \
  --json economics.json --markdown economics.md
```

终端报告优先展示已确认经济性、未决业务事项和下一步；加 `--details` 查看计算行与审计明细。未知成本、结果和 ROI 保持未知，而不是变成零。

## 新增经济工作流（v2.0.0）

```bash
# 商业搜索/抓取 API 档位基准（含候选呈现槽位、上下文存活与配对区间）
verovo route-bench --case route-bench.json --json bench.json --html bench.html

# 编译预授权路由菜单草案（传 --activate-by NAME 由具名负责人激活）
verovo route-compile --case route-bench.json --policy routing-policy.json --out profile.json

# 面向工具商的脱敏五段漏斗分布诊断（买方原文不外泄）
verovo provider diagnostic --case diag-input.json --provider tavily --authorized-by NAME --json diag.json --html diag.html

# 内容源全量入窗普查与分层抽样同源移除核算（本地任务加 --run-removals）
verovo content-audit --case content.json --json

# 固定资金池三账本整数级试清算（仅复算，不执行打款）
verovo pool-settle --case pool.json --out settlement.json

# 第一方增长账期桥接与离线 Proof 重放（缺失成本保持未知，不填 0）
verovo family-period --case period.json --json period-report.json --proof-out proof-dir --by NAME
verovo proof replay proof-dir

# 分级证据应付区间、复核队列、控制覆盖与成对实验
verovo evidence-review --case evidence.json --json
verovo review-queue --file requests.jsonl --json
verovo control-coverage --case control.json --json
verovo experiment-pairs --case experiment.json --json
verovo decision-utility --case decision.json --json
```

这些命令读取本地记录并输出可重放投影。缺失事件或成本证据保持 `UNOBSERVABLE` 或未知（输出区间或 `cannot_estimate`），绝不填 `0%`。OpenAI / Anthropic / LiteLLM 的零依赖离线 Tool Search 适配见 [`docs/tool-search-routing.md`](docs/tool-search-routing.md) 与 [`extensions/tool_search_adapter/`](extensions/tool_search_adapter/)，真实 BEIR FiQA 144 题哈希锁定回放样本位于 `healthcheck/verovo_healthcheck/fixtures/fiqa-frozen-144/`。

*工程边界：* `pool-settle` 只做试算分账，不触发资金划转；离线 Tool Search 适配器不发起付费外部调用；第一方 `family-period` 业务证明在补齐真实 Adovo `adovo.media-spend/1`、Tier-3 订单净毛利和完整采集成本前保持 `BLOCKED`。

## 质量与信任

- 已确认、估算和未决金额保持分离；潜在节省和已实现节省是不同结果。
- 未知成本、结果和 ROI 保持未知，而不是变成零。
- 一次没有观察到节省的成功实验，也是诚实的结果。
- OTel、Langfuse、LiteLLM 和评估运行器是集成对象，不代表每个连接器都已交付。

## 度量哲学

Verovo 位于两套成熟学科的交汇处：财务审计与商业价值度量。

### 主线一 · 财务审计

| 经济活动 | 度量需求 |
| --- | --- |
| 人工商业交易 | 会计、内部控制、财务审计 |
| 企业信息化 | ERP、采购管理、电子对账 |
| 互联网交易 | 支付核验、数字广告监测 |
| 云计算消费 | 云成本管理、FinOps |
| AI 模型消费 | Token 成本、模型用量管理 |
| Agent 自主消费 | 跨供应商核验、授权与停止覆盖 |

### 主线二 · 商业化度量

| 时代 | 度量对象 | 回答的问题 |
| --- | --- | --- |
| Nielsen | 受众注意力 | 有多少人接触到了 |
| Google 搜索广告 | 需求与转化 | 主动需求是否带来转化 |
| 字节 O-5A | 人群关系 | 需求与信任如何变化 |
| 阿里 AIPL | 消费者生命周期 | 交易与长期价值如何形成 |
| OpenAI 广告 | 对话中的意图 | 商业信息如何匹配意图 |
| Verovo | 任务、操作、成本与合格结果 | Agent 做了什么、花了多少、结果值不值 |

长期愿景分两层：面向用户的 **AI 消费审计与优化服务**，以及面向 Agent 生态的 **Agent 经济度量基础设施**。两者不必采用完全相同的产品形态。

## 路线图

- **当前可用（v2.0.0）：** 本地运行时发现、持久支出监控、异常记录、建议性预算与控制回执、独立买方复核、行级支出处理、任务经济性、受控本地实验、分级证据费用复核、复核队列、控制覆盖、成对实验、决策效用、候选槽位与上下文存活漏斗（含真实 BEIR FiQA 144 题回放）、搜索/抓取 `route-bench`、槽位偏见与合并配额诊断、预授权 `verovo.routing-profile/1` 编译（`route-compile`）与 OpenAI/Anthropic/LiteLLM 离线 Tool Search 适配、脱敏 `provider diagnostic`、分层 `content-audit`（`--run-removals`）、整数级 `pool-settle` 三账本试清算（Python/Rust/WASM 字节一致）、`family-period` 账期桥接与 `proof replay`。
- **待外部证据/授权验证：** 补齐真实 Adovo `adovo.media-spend/1`、Tier-3 订单净毛利与完整采集成本的闭环第一方商业账期；带预算授权的 OpenAI/Anthropic Tool Search 真机实测；出资方与供给方的双边试清算复核签收；以及带买方处置记录的真实外部供应商账期。
- **研究方向：** 校准的增量价值、度量驱动的工具选择，以及跨账期的组合度量：复用、替换、任务扩张和供应商集中度。
- **采用目标：** 开发者、技术负责人和专业复核者的重复独立使用，而不是更多成本图表。

见[功能状态](docs/feature-status.md)、[研发计划](docs/development-plan.md)和[验证路线图](ROADMAP.md)，了解实时供应商与客户验证边界。

## OVO 产品生态

OVO Lab 是 AI 原生专业服务。我们选择能够充分利用模型能力、但仍需要专业资产、经营状态和履约责任的工作。

- **Verovo** — AI 经济核验与财务运营：把 AI 支出核到实际任务。
- **Growovo** — 收入增长与销售开发：交付合格商机，不是发送量。
- **Askovo** — 实证研究与需求验证：用一手证据验证产品决定。
- **Folovo** — 专业信息与内容运营（early preview）：把持续信息优势变成专业内容。

## 继续了解

- [产品定义](docs/product-definition.md)
- [买方复核指南](docs/buyer-review.md)
- [任务经济性](docs/task-economics.md)
- [支持的复算](examples/showcase/README.md)
- [Buyer Ledger](buyer-ledger/README.md)
- [Provider SDK](sdk/README.md)（开放测量层；未来假设，不是当前商业产品线）
- [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [AGENTS.md](AGENTS.md)

Verovo 以 MIT 开源。通过[买方任务页](https://roy-tong.github.io/Verovo/first-look.html#contact)带来一个 Agent 环境、一个供应商账期和一项决策，或加入 [Discord](https://discord.gg/UqrM8MCXb)。
