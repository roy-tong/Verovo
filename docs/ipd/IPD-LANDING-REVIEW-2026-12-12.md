# Verovo 全仓库 IPD 落地审查

**日期：** 2026-12-12
**基线：** `main` @ `515ac08`（v1.12.0）
**审查范围：** 文件、模块、CLI、MCP、Skill、测试、研发工单、网站与公开入口
**审查标准：** [IPD 总纲](README.md)、[IPD-02](IPD-02-product-charter.md)、[IPD-03](IPD-03-requirements-and-scenario-contracts.md)、[IPD-04](IPD-04-technical-architecture.md)
**结论：** 工程能力完整度高于产品验证完整度。当前主要问题不是缺模块，而是产品定义漂移、旧 Provider-first 文档未清理、真实账期缺失和工程基线过期。

## 1. 审查方法

1. 读取产品定义、Roadmap、研发计划、功能状态、README、llms.txt、Skill 和旧 `product/` 文档；
2. 读取 CLI、MCP、Buyer Ledger、C-01 合同、测试和示例夹具；
3. 按 IPD 决策 D01–D06 逐项比对；
4. 区分四类问题：战略漂移、重复建设、文档过期、真实证据缺口；
5. 不把合成夹具、发布记录或本地测试写成客户验证。

## 2. 仓库表面清单

### 2.1 顶层目录与职责

| 路径 | 当前职责 | IPD 判断 |
| --- | --- | --- |
| `healthcheck/verovo_healthcheck/` | 计量、核验、财务、监控、实验、MCP、CLI | 核心实现 |
| `buyer-ledger/buyer_ledger/` | 多平台账本、月结、revision、签核、重放、采集 | 核心实现 |
| `standard/` | CORE、METRICS、CORR、QUALITY、DATA 等语义 | 技术正本 |
| `schemas/`、`registry/` | 机器可读 schema 与受管枚举 | 技术正本 |
| `conformance/` | 协议向量与运行器 | 验证基础 |
| `examples/` | 合成账期、Audit Case、任务经济性、Provider Manifest | 合成验证 |
| `lab/` | 研究期实验引擎 | 只留源码，不进 wheel |
| `benchmark/` | 诊断与基准材料 | 只留源码，不进 wheel |
| `skills/verovo/` | Agent Skill 入口 | 用户入口 |
| `website/` | 对外静态站 | 对外叙事 |
| `product/` | Provider-first 旧产品文档 | 历史假设，需标注 |
| `docs/` | 产品定义、研发计划、功能状态、方法 | 主要文档区 |
| `docs/superpowers/plans/` | 已执行工程计划 | 历史工单 |
| `archive/`、`proposals/`、`experiments/` | 历史与实验材料 | 非当前承诺 |

### 2.2 CLI

`healthcheck` CLI 有 62 个顶层命令。与买方任务直接相关的命令：

```text
review
intake
economics
evidence-review
spend-actions
proof
monitor
budget
tool-value
tool-value-export
experiment
experiment-pairs
decision-utility
control-coverage
review-queue
human-baseline
optimize
optimize-verify
optimize-loop
telemetry-import
invoice-intake
provider
```

其余命令属于诊断、历史分析、标准验证、网站/运营辅助或研究投影。当前问题是命令数量多、用户入口分散，不是缺少能力。

`buyer-ledger` 有 25 个顶层命令，其中与账期直接相关：

```text
close
bill-candidate
reproduce
contract
handoff
usage
alloc
acceptance
catalog
import
reconcile
report
run
```

### 2.3 MCP

`mcp_server.py` 暴露 8 个 MCP 工具：

| 工具 | 用途 |
| --- | --- |
| `verovo_invoice_intake` | 本地发票草稿，不入账 |
| `verovo_period_intake` | 账期 bundle → 任务经济性 case |
| `verovo_telemetry_import` | OTel / LiteLLM / ccusage 导入与身份映射 |
| `verovo_optimize` | 成本驱动与优化建议 |
| `verovo_economics_ops` | 监控、预算、实验、工具价值、证据审核、复核队列、控制覆盖、配对实验、决策效用等 25 个 action |
| `verovo_review` | 买方 charges / delivery 核验 |
| `verovo_review_template` | 买方任务模板 |
| `verovo_recount` | 支持格式的账单复算 |

MCP 与 CLI 共用实现，没有发现单独的 MCP 业务逻辑分叉。

### 2.4 Skill

`skills/verovo/SKILL.md` 定义一个 Skill，包含三个任务入口：

- `verovo-review-charge`
- `verovo-review-delivery`
- `verovo-prepare-dispute`

Skill 的产品定位已经是 buyer-first，但末尾仍保留 Provider-side usage 检查入口。该入口应标注为历史测量能力，不作为当前商业产品线。

### 2.5 测试

2026-12-12 实际运行：

| 套件 | 结果 |
| --- | --- |
| Healthcheck | 919 项，OK（4 skipped） |
| Buyer Ledger | 453 项，OK |
| 根目录测试 | 71 项，OK |

发布记录 v1.12.0 写的是 918 / 452；当前 `main` 已多出 1 / 1 项。文档应写“当前运行结果”，并注明与发布记录的差异。

### 2.6 研发工单

| 工单 | 位置 | 状态 |
| --- | --- | --- |
| 16 周 M0–M6 计划 | `docs/development-plan.md`、`docs/development-plan.zh-CN.md` | 已执行到本地投影；M6 阻塞 |
| 架构重构 | `docs/superpowers/plans/2026-11-23-architecture-refactor.md` | 已完成 |
| Spend Action / Provider 合同 | `docs/superpowers/plans/2026-11-23-spend-action-provider-contract.md` | 已完成 |
| C-01 四合同 | `healthcheck/verovo_healthcheck/contracts.py` | v1.12.0 已加入 |
| SC-AUDIT-001 | 本次新增 | 已冻结 |

## 3. 战略漂移

### F1：`product/` 仍是 Provider-first 产品定义

涉及文件：

- `product/PRODUCT.md`：把 Remote Capability Analytics 写成 MVP；
- `product/MVP.md`：Provider-observed Capability Usage；
- `product/AUDIT.md`：7 天 Provider 流量审计；
- `product/ARCHITECTURE.md`：Provider SDK → Hosted Ingestion；
- `product/PROVIDER-SDK.md`：Provider 侧观测库；
- `product/HOSTED-ANALYTICS.md`：托管分析；
- `product/DEPLOYMENT.md`：Provider 部署。

这与 `docs/product-definition.md`、`ROADMAP.md` 和 README 的 Buyer-first 定位冲突。

**判断：** 这些文件描述的是 2026 年中的历史假设。SDK 与测量设计仍有参考价值，但不能继续写成当前 MVP 或商业产品线。

**处理：** 文件顶部加历史假设横幅，保留内容；README 和产品入口不再把 Provider 试用写成当前商业入口。

### F2：Buyer Ledger README 引用旧 Provider 范围

`buyer-ledger/README.md` 第 4 行仍写：

> 本目录是买方侧统一费用账本与月结产品线；`product/MVP.md` 的 Provider 侧范围不受影响。

**判断：** 该句让 Buyer Ledger 看起来是 Provider 产品线的附属。实际 Buyer Ledger 是买方账期核心。

**处理：** 改为 Buyer-first 定位，并说明 Provider 侧仅保留为未来研究假设。

### F3：Developer Guide 把 Provider Trial 写成 Product Gate A

`docs/developer-guide.md` 与 `docs/developer-guide.zh-CN.md` 仍把外部 Provider 试用写成 Product Gate A，并链接 `product/MVP.md`、`product/PROVIDER-SDK.md`、`product/DEPLOYMENT.md`。

**判断：** 该文档已标注“上一版 README 的技术参考”，但读者仍可能把它当作当前产品路径。

**处理：** 在 Provider 试用段落和仓库地图处加历史假设说明，指向 `docs/ipd/README.md` 与 `docs/product-definition.md`。

### F4：公开入口仍有“live-provider”措辞

`README.md`、`llms.txt` 把功能状态描述为 “live-provider and customer-validation boundaries”，Continue 区仍直接列 “Provider SDK”。

**判断：** Provider SDK 可以作为开源测量层保留，但不应与当前买方核验产品并列成主要入口。

**处理：** 改为 “customer-validation boundaries”；Provider SDK 标注为可选测量基础设施或未来假设。

### F5：工程基线过期

| 文件 | 当前写法 | 实际 |
| --- | --- | --- |
| `docs/development-plan.md` | 2026-11-29 · Baseline v1.0.0 | 2026-12-12 · v1.12.0 |
| `docs/development-plan.zh-CN.md` | 2026-11-29 · 当前基线 v1.0.0 | 2026-12-12 · v1.12.0 |
| `docs/feature-status.md` | 多段 “working tree, 2026-11-29”；测试数 71 / 829 | 当前 919 / 453 / 71 |
| `buyer-ledger/README.md` | 173 项测试 | 453 项测试 |
| `ROADMAP.md` | Implementation status 2026-11-29 | 需补 v1.12.0 状态 |

**判断：** 文档不能再用 11 月的基线指导 12 月的研发。

### F6：网站 FAQ 把 Provider SDK 写成当前开源入口

`website/faq.html` 多处把 “CLI 工具、Provider SDK、供应商计费规则” 作为免费入口。Provider SDK 确实开源，但它服务的是 Provider 侧测量，不是当前买方核验主链。

**判断：** 措辞需要区分“开源测量组件”与“当前产品入口”。

## 4. 重复建设风险

### D1：`product/local-analytics.py` 与现有计量/合规层

`product/local-analytics.py` 是 Provider 侧本地分析脚本，仍被 `examples/demo-e2e.sh`、SDK 示例和开发者文档引用。

**判断：** 它是历史 Provider 测量演示，不是买方核验引擎。保留可用，但不再扩展；新分析需求进入 `healthcheck` 或 `lab`，不另写脚本。

### D2：`product/HOSTED-ANALYTICS.md` 与现有遥测导入

Hosted Analytics 计划与 `telemetry-import`、`telemetry_adapter.py`、`monitor` 有重叠。

**判断：** 不建设 Hosted Analytics。现有本地导入与监控足够验证买方任务；托管服务需要真实客户和明确数据授权后再讨论。

### D3：Canonical Finance 与 Buyer Ledger

`canonical_finance.py` 与 `buyer-ledger` 都处理账期金额，但边界不同：

- Canonical Finance：账期财务主链、规则复算、证据结论、完成轴；
- Buyer Ledger：多平台账本、文档导入、月结、revision、签核、重放、采集。

**判断：** 不是重复建设，但必须保持边界。任何新金额逻辑只能进入其中一个，并说明与另一个的关系。

### D4：`review`、`evidence-review`、`spend-actions`、`close`

四者分别处理：

- `review`：买方显式标准 vs 本地观测；
- `evidence-review`：证据档位、应付区间、补证；
- `spend-actions`：Audit Case → 逐行工作项；
- `close`：账期月结、签核、revision。

**判断：** 分层合理。风险是报告口径不统一，而不是功能重复。

### D5：Provider SDK 与买方遥测导入

SDK 从 Provider 侧产生观测；`telemetry-import` 从买方可见的 OTel / LiteLLM / ccusage 导入。两者都产生候选观测，但来源和独立性不同。

**判断：** 不能把 Provider SDK 观测写成买方独立证据。保留为不同来源。

### D6：实验与优化命令群

`experiment`、`experiment-pairs`、`decision-utility`、`tool-value`、`incrementality`、`optimize-verify`、`optimize-loop`、`human-baseline` 都有统计或比较逻辑。

**判断：** 当前分工可以接受，但必须共用同一套任务、成本、验收和区间口径。新增比较功能前先检查是否只是现有投影的展示包装。

## 5. 真正缺失

| 缺口 | 影响 | 当前状态 |
| --- | --- | --- |
| 真实供应商账期 | 无法证明核验能改变买方决策 | 未开始 |
| 六类证据与授权 | 无法判断能得出什么结论 | 只有模板 |
| 买方决策人与决策日期 | 无法记录实际处置 | 未指定 |
| 独立人工复核 | 无法证明结果可复现 | 未开始 |
| 第二账期复用 | 无法证明维护成本与持续价值 | 未开始 |
| 真实授权停止 | 无法证明控制回执与后续费用 | 未开始 |
| 两个工具的真实比较 | 无法证明任务经济性影响采购 | 未开始 |
| 客户访谈与材料包 | 市场判断仍是桌面研究 | 未开始 |
| 真实付费 | 商业模式未验证 | 未开始 |

这些缺口不能通过增加代码或合成夹具解决。

## 6. 模块与 IPD 决策对照

| IPD 决策 | 现有支撑 | 缺口 |
| --- | --- | --- |
| D01 Buyer-first | README、product-definition、ROADMAP、Skill | `product/` 旧文档、Developer Guide、FAQ |
| D02 从买方任务进入 | `review --task`、Buyer Ledger close、MCP review | 缺真实任务与统一 runbook |
| D03 单供应商单账期 | `intake`、`canonical_finance`、`close`、`evidence-review` | 缺真实账期 |
| D04 复用现有技术基础 | CORE、Financial Case、Buyer Ledger、C-01 | 无第二套引擎，需防止新增 |
| D05 Local-first / Agent-first | CLI、MCP、Skill、本地文件 | 命令分散，入口需要收拢 |
| D06 长期度量基础设施 | 标准、Proof、重放、数据身份 | 缺真实数据积累 |

## 7. 建议的整改顺序

1. **文档统一**：产品定义、旧 Provider 文档、README、llms.txt、Skill、FAQ、研发计划、功能状态。
2. **场景冻结**：SC-AUDIT-001 已冻结，后续需求必须挂到场景。
3. **真实账期**：指定供应商、账户、币种、账期、负责人和决策日期。
4. **材料与授权**：按六类证据清单逐项确认；缺失项保持缺失。
5. **完整买方任务**：按 runbook 使用现有命令，不新建引擎。
6. **人工复核**：独立复核金额、差异、补证和报告。
7. **买方处置**：记录付款、挂起、补证或争议。
8. **第二账期**：验证复用成本与结论差异。
9. **再评估扩展**：只有前八步产生真实证据，才进入多供应商、工具比较或企业平台。

## 8. 本轮已完成的整改

- 新增 IPD 总纲与 IPD-01 至 IPD-05；
- 冻结 SC-AUDIT-001；
- 新增全仓库审查与整改任务包；
- 统一产品定义入口；
- 标注旧 Provider-first 文档；
- 更新工程基线、测试计数与功能状态；
- 新增真实账期材料清单、买方处置记录和人工复核模板。

## 9. 审查结论

Verovo 当前不是“功能不够”，而是“真实业务证据不够”。

工程侧已经具备：

- 任务、运行、尝试、操作和结果的对象语义；
- 账单、合同、用量、授权和验收的核验入口；
- 账期月结、逐行处置、签核和重放；
- 证据等级、应付区间和补证请求；
- 控制回执、实验比较和决策效用投影；
- CLI、MCP、Skill 和本地文件工作流。

商业侧仍缺：

- 一个真实买方；
- 一个真实账期；
- 一套可独立复核的原始材料；
- 一次实际买方决策；
- 第二次重复使用。

下一阶段的唯一优先事项是补齐这五项。任何新模块、新命令、新接入或新报告，都必须说明它如何服务这五项之一；否则不进入当前研发计划。
