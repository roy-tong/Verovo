# Verovo 后续研发计划

2026-12-12 · 当前基线 v1.12.0 · 规划窗口 16 周 · [English](development-plan.md)

性质：研发执行计划，不是对外发布承诺。周期为资源规划假设；每个阶段以可复跑证据过门，未过门不进入下一阶段。产品边界以[产品定义](product-definition.md)为准，工程约束以 [AGENTS.md](../AGENTS.md) 为准。

## 0. 研发要交付什么

把「让每一项 Agent 任务都有可复核的经济记录」落成一条产品链：

```text
Task / Acceptance / Owner
  → Decision / Candidate Set / Selection
  → Operation / Attempt / Result
  → Charge / Authorization / Control Receipt
  → Accepted Outcome / Complete Cost
  → Pay / Hold / Supplement / Replace / Keep
```

三层能力共用这条链，但结论分开：

| 层 | 买方决定 | 已有基础 | 本轮补齐 |
| --- | --- | --- | --- |
| Audit the Money | 付款、挂起、补证、供应商复核 | `review`、`canonical_finance`、`spend-actions`、`budget verify`、Buyer Ledger | 证据档位、应付区间、补证影响、真实账期 |
| Measure the Behavior | 先复核谁、工作如何发生、成本如何归集 | `discover`、`monitor`、CORE、METRICS、`task_economics` | 候选呈现、口径敏感性、多步任务、统一报告 |
| Attribute the Value | 保留、替换、选择下一套方案 | `tool-value`、`incrementality`、`experiment run`、Lab | 盲法替换、代理—实验对照、决策效用 |

**北星指标是决策改变率**：度量结果导致一次真实付款、挂起、补证、换工具或采购选择改变。报告数量、命令数量和接入平台数都不是替代指标。

## 1. 工程原则

1. **复用现有对象，不另起模型。** 技术正本仍是 CORE 的 `Task → Decision Opportunity → Candidate Set / Tool Presentation → Selection → Operation → Attempt → Outcome`。研究中的 Exposure 对应 Tool Presentation；Charge 在 Financial Case；Incremental Value 是派生分析。
2. **不制造同义字段。** `cost_per_verified_success` 继续是每验收成功任务成本的正本；研究材料中的 CAT 不进入 schema。Operation 身份继续由 CORR 的 `operation_resolution` 与证据规则表达。
3. **事实、口径、因果分开。** 证据不足保持 `UNPROVABLE`；候选呈现不可见保持 `UNOBSERVABLE`；描述性比较不得升级为增量价值。
4. **本地、确定性、可重放优先。** 金额、身份、去重、统计和报告由确定性代码执行；LLM 只做明确隔离的适配与解释候选。
5. **适配器由真实阻塞触发。** 没有真实任务需要，不新增 OTel、FOCUS、LiteLLM、Langfuse 或 Inspect 连接器。
6. **Stable 与研究实验分轨。** 未通过关口的能力只进入 Preview、Lab 或 `experiments/`，不进入 Stable 承诺。
7. **行为状态只用于诊断。** ADSEVO 是内部工作名，映射到现有 CORE 对象；不新建标准，不把状态流转直接解释为原因。复用可能是默认配置、缓存、锁定或缺少替代方案。

## 2. 模块地图

| 工作流 | 现有模块 | 新增或修改重点 |
| --- | --- | --- |
| 计量契约 | `standard/CORE.md`、`standard/METRICS.md`、`standard/CORR.md`、`registry/vocabularies.yaml`、`schemas/`、`healthcheck/schemas/` | 候选呈现与选择来源、证据档位、口径敏感性和代理—实验指标 |
| 消费核验 | `review.py`、`audit.py`、`canonical_finance.py`、`period_intake.py`、`spend_action.py`、`buyer-ledger/` | 应付区间、证据请求、供应商披露覆盖、真实账期与买方处置 |
| 行为度量 | `discover.py`、`claude.py`、`codex.py`、`monitor.py`、`task_economics.py`、`tool_value.py` | 决策级记录、工具复核名单、并列与聚类区间、多步任务包 |
| 支出控制 | `budget_control.py`、`control_receipt.py`、`control_adapter.py`、`monitor_state.py` | 控制路径清单、真实授权停止、后续费用与旁路覆盖；不重写现有回执逻辑 |
| 价值与决策 | `tool_value.py`、`incrementality.py`、`experiment_runner.py`、`experiment_export.py`、`lab/`、`optimization_review.py` | 盲法替换、配对检验、代理—实验对照、留出任务上的决策效用 |

### 2.1 研究覆盖地图

这张表管理研究覆盖，不代表六套产品子系统：

| 层 | 研究对象 | 本周期工程交付 | 长期保留 |
| --- | --- | --- | --- |
| Discovery & Presentation | 适用、召回、呈现、排序、选择来源 | 一个 Harness 的可观察字段、缺失状态与发现链诊断 | 跨 Harness 可比性与分发偏差 |
| Behavior | 任务渗透、尝试、操作、重试、回退 | 统一粒度、复核名单、口径敏感性 | 跨任务类别的行为基准 |
| Consumption | 用量、应付、账单、授权、停止 | 证据档位、真实账期与控制回执 | 跨供应商对账口径 |
| Outcome | 验收、质量、返工、完整成本 | 同批任务的验收与 Cost per Verified Success | 业务价值与风险货币化 |
| Incremental Value | 可用性、替换、组合、呈现干预 | Availability / Replacement Lift 最小 pilot | Presentation / Complementarity Lift |
| L6 Portfolio | 复用、替换、任务扩张、长期成本、依赖集中 | 第二账期开始积累纵向基线 | 工具组合采购与供给侧 Adoption Analytics 假设 |

ADSEVO 的 A/D/S/E/V/O 只作为上述记录的诊断视图：Availability 对应适用与授权，Discovery 分 Retrieved 与 Presented，Selection 记录决策方，Execution 沿用 Operation/Attempt，Verification 沿用财务与控制证据，Outcome 沿用独立验收。任何状态缺失都保留 `UNOBSERVABLE` 或 `UNPROVABLE`，不倒推。

## 3. 16 周里程碑

| 里程碑 | 周 | 工作包 | 出口 |
| --- | --- | --- | --- |
| M0 统一计量口径 | 1–2 | WP0 | G0：schema、指标、fixture、replay 全部通过 |
| M1 消费核验闭环 | 3–5 | WP1 | G1：构造案例可判定，报告可重放，补证影响可解释 |
| M2 行为度量闭环 | 3–6，与 M1 并行 | WP2 | G2：一个 Harness 的决策记录可用，口径结果可复算 |
| M3 控制证据闭环 | 6–8 | WP3 | G1/G3：一次真实授权停止，后续费用与旁路分列 |
| M4 工具增量 pilot | 7–12 | WP4 | G3：最小干预全链路贯通，或明确不可判定 |
| M5 决策效用验证 | 13–16，条件触发 | WP5 | G4：度量改变一个真实选择，否则回修指标 |
| M6 真实账期 dogfood | 1–16，并行 | WP6 | G1/G4：真实处置 + 第二账期复用 |

M4 必须等 M2 的决策级观测与多步任务集就绪；M5 必须等 M4 产出可用的增量估计。M6 不阻塞工程迭代，但它是唯一能够证明真实付费与续用价值的路径。

## 4. 工作包与验收

### WP0 — 统一计量口径（M0）

**交付**

- 在 CORE/METRICS 中补齐，而不是替换现有对象：`eligible_task_set_ref`、`retrieved_candidate_ids`、`presented_candidate_ids`、`presentation_order`、`selection_source`、`abstained`、`prompt_version`、`harness_version`。召回与呈现分别留证，顺序与选择来源不得合并。
- 为 ADSEVO 建一张到 CORE/CORR/METRICS 的覆盖矩阵，只引用已有对象；确需新增枚举时先证明现有词汇无法表达。
- 证据档位使用研究已冻结的 `invoice_only / contract / events / state_version`；每档保存投影清单与内容哈希。
- 新增两个指标合同：
  - `decision_reversal_rate`：分母为可排名任务队列；输出必然更换、取决于并列、名单相同三类；固定并列规则与任务聚类 bootstrap。
  - `proxy_experiment_disagreement`：分母为代理侧与实验侧均能给出方向的队列；分母为零输出 `cannot_estimate`，不得写 0%。
- 将研究资产转为小型公开回归 fixture：GS-02 的账单、合同与事件投影、τ² 的逐任务聚合结果、FiQA 的逐题结果与哈希。原始上游数据继续按各自许可外置，不把大数据集复制进产品仓库。
- 在 `docs/` 更新字段与口径说明；需要改枚举时只改 `registry/vocabularies.yaml`，再运行生成器，不手改下游消费者。

**验收**

- 正常、边界、fail-closed 三类向量齐全；现有 schema 和协议测试不回归。
- 同一 fixture 从原始输入到报告可重复生成，哈希一致。
- `python3 registry/validate_metrics.py` 与 `python3 scripts/gen_vocab.py --check` 通过。

### WP1 — 消费核验闭环（M1）

**交付**

- 在 `review.py`、`canonical_finance.py`、`spend_action.py` 增加证据档位投影、`payable_range` 和 `evidence_request`：缺哪条记录、它可能把结论改成什么。
- 操作身份只有显式 ID、结构关联或业务回执才能归并；证据不足时保留未归属尝试，不生成唯一操作数。
- 在供应商目录中增加计费规则披露覆盖：重试会话、人工接管、无应答等条款按已披露、未披露、不适用记录；未披露只生成补证动作，不判错账。
- 买方报告先给付款/挂起/补证建议，再给差额、证据和缺项；异质风险不合并为一个损失总额。

**验收**

- GS-02 在账单与合同层输出不可判定，在事件层区分 400 个操作应付 360 美元与 100 个操作应付 90 美元；差额 270 美元可复算。
- 每个补证请求都能落到具体缺失字段或记录；移除该记录后结论按预期降级。
- `spend-actions` 仍不执行或授权付款；`proof replay` 对同输入返回一致结果。

### WP2 — 行为度量闭环（M2）

**交付**

- 扩展一个真实 Harness 适配器（优先已有 Claude Code 路径）记录适用任务集合引用、召回候选、实际呈现、顺序、选择方和弃选；源格式不支持时标 `UNOBSERVABLE`，不从调用日志倒推。
- 输出「可用 → 召回 → 呈现 → 选择 → 执行 → 验收」的断点诊断；它只定位需要进一步核验的环节，不把差值自动解释为检索、排序、质量或偏好原因。
- 新增纯函数模块 `healthcheck/verovo_healthcheck/tool_metrics.py`（规划名），统一计算参与运行数、末轮运行数、尝试数、操作数和复核首位集合。
- 不新增独立公共命令：先把「工具复核名单与口径敏感性」接入现有买方报告和 `tool-value` 的结构化输出，保持 CLI 入口稳定。
- 建立多步任务包：每个任务至少有两次工具决策，并带独立验收；单步任务只报告「代理不可分」。

**验收**

- τ² 回归能复算主比较：23/114 必然更换、91 个取决于并列，以及按模型分层结果；区间使用任务聚类重抽。
- 无候选呈现时，产品不输出呈现率或条件选择率。
- 同一输入更换口径只改变指定指标与排序，不改原始事件、金额或验收。

### WP3 — 控制证据闭环（M3）

**交付**

- 复用 `budget_control.py`、`control_receipt.py`、`control_adapter.py` 已有的预算、停止回读和后续费用逻辑，不重建控制引擎。
- 新增控制路径清单：账户、密钥、Runtime、旁路和执行点；输出受控、未受控、未知覆盖。
- 在一个明确授权的付费路径完成一次停止：保存决定、适配器回执、运行时回读、后续完整观察窗、迟入账费用与停止后新增费用。
- 报告分别列出检测、警告、停止生效和实际避免支出；没有完整后续账单时不计算实际止损。

**验收**

- 停止后正向费用不能被抵扣掩盖；覆盖不完整或顺序不明保持 `UNPROVABLE`。
- 至少一份真实授权停止证据包可重放；无法取得授权时本项保持未执行。
- 不把本地 fake runtime 测试写成生产控制证明。

### WP4 — 工具增量 pilot（M4）

**交付**

- 扩展 `tool-value` 接受预注册的配对实验输入（规划参数 `--experiment-case`）：按 `task_id`、`condition`、`presentation_hash` 配对，固定菜单文字、位置和顺序，只改变后台实现。
- 在 `incrementality.py` 增加配对差、精确 McNemar 与任务聚类 bootstrap；沿用现有 Wilson/Newcombe，不另造不一致的统计口径。
- 在 `experiment_export.py` 增加代理—实验对照：同一批运行同时包含参与、调用量、末轮、成本与干预结果；无方向或零分母时输出 `INCONCLUSIVE` / `cannot_estimate`。
- 执行最小 E4：30–50 个多步任务、2 种 Agent 配置、3 种工具方案、每条件至少 3 次重复。该规模用于开发性实验，正式样本量另按方差和功效计算。
- 第一轮分别执行 **Availability Lift**（是否提供能力）与 **Replacement Lift**（固定呈现、替换实现）；**Presentation Lift**（改变呈现/排序）与 **Complementarity Lift**（工具组合）需要独立的呈现控制和依赖设计，本周期不启动。多工具的边际贡献不得直接加总，Shapley/收益分配另立研究。

**验收 / go-no-go**

- 技术贯通：随机分配 → 完整执行 → 独立验收 → 成本可归因，全链路可复查。
- 信息贯通：同批运行同时产出代理指标与增量估计。
- 决策贯通：能计算不一致率，或明确证明当前分母不可估计。
- 任一条件不满足，RQ3/增量能力只保留在 Lab 或实验目录，不进入 Stable。

### WP5 — 决策效用验证（M5，条件触发）

**交付**

- 在留出任务上评估五种选择策略：LLM 自主选择、语义相关性、单次成本最低、历史成功率和任务级价值与完整成本。
- 复用 `optimization_review.py` 和 Lab 记录任务、版本、分配、验收、成本与 guardrail；输出通过率、完整成本、返工、延迟、超预算比例和决策改变率。
- 只做离线评估和采购建议复核，不实现生产自动 Router，不自动修改路由。

**验收**

- 至少一个真实选择因度量结果改变，且质量 guardrail 未破坏；否则回修指标，不发布路由建议。
- 留出任务未参与指标拟合；样本不足、任务不可比或结果覆盖不足时保持 `INCONCLUSIVE`。

### WP6 — 真实账期 dogfood（M6，并行）

**交付**

- 选择一个真实供应商、账户、账期和负责人；优先使用团队自己的 Agent 支出。
- 收齐可得的六源：供应商账单、供应商用量、买方执行记录、合同与授权、财务支付、交付与验收；缺失单列。
- 用 Buyer Ledger、`canonical_finance`、`spend-actions` 和 `proof` 产出逐行处置，并记录实际付款、挂起、补证或供应商复核。
- 第二账期复用同一口径，记录人工变化、结论差异和复用障碍。
- 从第二账期起保留 L6 纵向基线：可比任务上的 Repeat Selection、Replacement Rate、Task Category Expansion、Longitudinal Cost 与 Dependency Concentration；每项标明任务分布和账期，不合成组合价值分，也不把复用解释为忠诚。

**验收**

- 一个真实账期可从原始输入重放；至少一条实际买方处置；第二账期完成同口径复核。
- 原始客户数据、凭证和登录态不进入公开仓库；公开案例只放经过审查的最小证据。

## 5. 计划发布列车

以下只是规划中的 minor release，实际版本与日期以 CHANGELOG 和发布验收为准。

| 计划版本 | 内容 | 进入条件 |
| --- | --- | --- |
| v1.1 | 计量字段、证据档位、应付区间、补证请求与披露覆盖 | G0 + WP1 验收 |
| v1.2 | 决策级观测、工具复核名单、口径敏感性与真实控制证据包 | G2 + WP3 验收 |
| v1.3 | 盲法替换、代理—实验对照与决策效用报告 | G3；生产路由不进入本版本 |

每次发布必须验证 wheel 元数据和 `verovo --version` 一致；发版合并后按 AGENTS.md 快进主工作树，不把研究目录中的未冻结结果写成 Stable 功能。

## 6. 工程质量与验收命令

```bash
cd healthcheck && python3 -m unittest discover -s tests
cd .. && python3 healthcheck/verovo selftest
python3 registry/validate_metrics.py
python3 scripts/gen_vocab.py --check
python3 conformance/runners/run_metrics.py
python3 conformance/runners/run_outcome_audit.py
python3 conformance/runners/run_delegation.py
python3 conformance/runners/run_sse_usage.py
python3 -m unittest discover -s tests
python3 scripts/seo_check.py
```

新增指标必须有正常、边界和 fail-closed 向量；新增实验必须保存预注册、分配、输入/代码哈希、原始结果和 replay；新增适配器必须有准入、资源限制、清理状态和覆盖记录。CI 红不合并。

## 7. 指标与复盘

| 类别 | 指标 | 口径 |
| --- | --- | --- |
| 工程质量 | 测试与协议向量通过率、replay 一致率 | 同输入、规则、版本重复运行一致 |
| 证据质量 | 证据覆盖率、操作归属覆盖率、决策观测覆盖率 | 分别按金额、尝试和决策机会报告分母 |
| 证据质量 | 发现链观测覆盖率 | 可用、召回、呈现、选择、执行、验收分别给出分母；不可见单列 |
| 产品能力 | 决策可判定率、补证闭环率 | 明确建议数 ÷ 适用任务或行；补证后结论改变或维持 |
| 研究 | 决策反转率、代理—增量不一致率 | 零分母写 `cannot_estimate`；零结果照报 |
| 长期研究 | Repeat Selection、Replacement、Dependency Concentration | 只在可比任务与多账期上报告；不生成忠诚度或组合价值分 |
| 业务 | **决策改变率**、真实账期处置、第二账期复用 | 记录实际动作，不把报告生成当作采用 |
| 开源采用 | 第二次独立使用、第三方贡献 | 不以 Star 或下载量替代深度案例 |

每两周复盘一次阻塞与证据，每四周做一次范围审查。新增任务必须回答：是否服务消费审计、行为度量或价值归因；是否提供现有证据无法回答的信息；是否改变一个决定；是否存在更便宜的方法。

## 8. 风险与停止规则

| 风险 | 停止或降级条件 |
| --- | --- |
| 真实数据不可得 | 只发布构造样例和方法，不宣称真实错账率、节省或市场价值 |
| 候选呈现不可观察 | 标 `UNOBSERVABLE`，停止呈现率/条件选择率功能，不从调用倒推 |
| 单步任务使代理恒等 | 停止不一致率计算，先建立多步任务集 |
| 样本或干预不足 | 保持开发实验，不进入 Stable，不做自动选型 |
| 控制证据不完整 | 不扩大真实阻断，不计算实际避免支出 |
| 指标没有改变任何决定 | 暂停价值评分和路由，回修口径或回到成本事实 |
| 把呈现或复用误读为偏好 | 呈现只证明可见机会；复用必须同时报告选择来源、默认配置、缓存、锁定和替代可用性 |
| 买方与卖方度量发生冲突 | 暂停供给侧 Adoption Analytics，不把独立测量与付费分发或供应商优惠绑定 |
| 集成维护高于收益 | 移除主路径，保留文件制输入 |

## 9. 前两周执行清单

1. 为 WP0 建一个 schema/指标设计评审，确认复用 CORE、CORR 和现有字段，完成 ADSEVO 覆盖矩阵，不引入平行命名。
2. 固定 GS-02、τ²、FiQA 三个最小回归 fixture 的公开范围、许可与哈希。
3. 冻结 `decision_reversal_rate` 和 `proxy_experiment_disagreement` 的分母、并列与零分母规则。
4. 为一个 Harness 写出适用集合、召回候选、实际呈现、顺序和选择来源的源格式映射；不可见字段列出 `UNOBSERVABLE` 原因。
5. 为 GS-02 写出应付区间与补证请求的报告样例，先人工复核，再进入代码。
6. 选定 M6 的真实供应商、账户、账期、负责人和决策日期；没有真实对象就明确记录阻塞。
7. 建立 CI 基线与发布前命令记录，后续每个工作包只增测、不改判词掩盖失败。

## 10. 实施状态（2026-12-12，v1.12.0）

| 里程碑 | 状态 | 当前实现 |
| --- | --- | --- |
| M0 计量契约 | 已实现 | M7.1 Decision Reversal Rate、M7.2 Proxy-Experiment Decision Disagreement 已入 registry；DATA 增加 retrieval/presentation/selection 可选字段 |
| M1 消费核验 | 已实现（合成证据） | `verovo evidence-review`：证据层级、应付区间、操作归属、补证请求；GS-02 两世界回归 |
| M2 行为度量 | 已实现（本地记录） | `verovo review-queue`：参与/末轮/调用量、并列保留、任务聚类 bootstrap |
| M3 控制证据 | 已实现（本地回执） | `verovo control-coverage`：受控/未受控/未知覆盖、停止回执、停止后费用；实际避免支出保持 null |
| M4 工具增量 | 已实现（配对评估） | `verovo experiment-pairs`：精确 McNemar、配对 bootstrap、成本/质量、代理不一致率 |
| M5 决策效用 | 已实现（离线） | `verovo decision-utility`：Pareto 前沿、Cost per Verified Success、决策改变；不执行路由 |
| M6 真实账期 | **阻塞** | 需要真实供应商账户、账期、六源记录、负责人和决定日期；未提供前不用合成数据冒充 |

五个投影同时通过 MCP `verovo_economics_ops` 暴露，均为本地只读。M6 解锁后，先跑一个真实账期的逐行处置和实际买方动作，再讨论第二账期复用。M4/M5 的真实数据 pilot 同样等待 M6 的任务与账期；当前只有合成/开发规模验证。2026-12-12 当前验证：919 项 healthcheck 测试（4 skipped）、453 项 Buyer Ledger 测试和 71 项根目录测试通过；v1.12.0 增加顶层遥测身份字段与 C-01 买方任务合同构造器。

## 11. 本周期不做

- 不新建第二套 CORE、财务引擎或实验引擎。
- 不做通用 Agent 价值分、公开排行榜、支付结算或全市场价值指数。
- 不做生产自动 Router、通用 Gateway 或通用 Trace Dashboard。
- 不做供给侧付费分发、工具忠诚分、Presentation/Complementarity Lift 或 Shapley 收益分配；Tool Adoption Analytics 只保留为后续独立假设。
- 不逐工具开展昂贵随机实验；不在真实任务出现前批量引入依赖。
- 不把构造数据、本地小样例或 0.5B 模型选择写成生产偏好、真实错账率或实际节省。
