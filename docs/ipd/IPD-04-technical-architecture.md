# IPD-04 技术架构与平台规划

**版本：** 1.0 · 2026-12-12
**状态：** 已冻结。技术正本是现有 CORE、Financial Case、Canonical Finance 与 Buyer Ledger；本文件不授权新建第二套经济账本。

## 1. 架构原则

1. **复用现有对象。** 对象链保持 `Task → Decision Opportunity → Candidate Set / Tool Presentation → Selection → Operation → Attempt → Outcome`。Charge 在 Financial Case；Incremental Value 是派生分析。
2. **不制造同义字段。** `cost_per_verified_success` 是每验收成功任务成本的正本。研究材料中的别名不进入 schema。
3. **事实、口径与因果分开。** 证据不足保持 `UNPROVABLE`；不可观察保持 `UNOBSERVABLE`；描述性比较不升级为增量价值。
4. **本地、确定性、可重放优先。** 金额、身份、去重、统计和报告由确定性代码执行；LLM 只做隔离的解析候选与解释。
5. **适配器由真实阻塞触发。** 没有真实任务需要，不新增 OTel、FOCUS、LiteLLM、Langfuse 或 Inspect 连接器。
6. **Stable 与研究实验分轨。** 未通过关口的能力只进入 Preview、Lab 或 `experiments/`。
7. **行为状态只用于诊断。** ADSEVO 是内部工作名，映射到现有 CORE 对象；不新建标准，不把状态流转解释为原因。

## 2. 数据与对象链

```text
Task
  → Decision Opportunity
  → Candidate Set / Tool Presentation
  → Selection
  → Operation
  → Attempt
  → Result / Effect
  → Outcome
  → Charge / Authorization / Control Receipt
  → Buyer Decision
```

### 2.1 核心数据对象

| 对象 | 含义 | 边界 |
| --- | --- | --- |
| Task | 用户委托的业务目标 | 不是供应商账单行 |
| Run | 一次 Agent 执行 | 不是 Operation |
| Candidate / Selection | 候选工具与选择 | 呈现不等于模型注意，选择不等于偏好 |
| Attempt | 一次执行尝试 | 协议 ID 放 `external_ids`，`attempt_id` 是 Verovo 自己的身份 |
| Operation | 逻辑操作 | 派生分组；没有证据不归并 |
| Usage | 资源消费 | 不等于 Charge |
| Charge | 供应商收费 | 不等于应付金额 |
| Outcome | 业务结果 | 声明的结果不等于已验证结果 |
| Evidence | 来源、合同、授权、时间、哈希、规则版本 | 哈希不证明来源真实 |
| Verification | 核验结论 | 不合并成一个分数 |

### 2.2 必须保持的区别

- Attempt ≠ Operation
- Operation ≠ Successful Outcome
- Returned ≠ Consumed ≠ Useful
- Usage ≠ Charge
- Charge ≠ Payable Amount
- Outcome Claimed ≠ Outcome Verified
- Delegation ≠ Operation
- Vendor Export ≠ Buyer Evidence

### 2.3 身份字段

跨系统关联至少保留：

- `source_record_id`
- `trace_id`
- `span_id`
- `request_id`
- `attempt_id`
- `economic_operation_id`
- `task_id`
- `run_id`
- `evidence_id`
- `contract_version`
- `rule_version`
- `revision_id`

`economic_operation_id` 与 `run_id` 已经分离。不得用 `run_id` 代替经济操作身份，也不得用调用次数代替操作次数。

收费身份默认按来源隔离；同一原始 ID 来自不同来源时保持分开。只有显式 `charge_mappings` 才能建立跨来源对账。

## 3. 逻辑架构

```text
                 User / Host Agent
                        |
                  CLI / MCP / Skill
                        |
                 Buyer Task Contract
                        |
          +-------------+-------------+
          |             |             |
      Discovery       Review       Decision
          |             |             |
          +-------------+-------------+
                        |
              Evidence & Source Layer
                        |
             Canonical Data / Identity
                        |
         +--------------+--------------+
         |              |              |
      Financial      Behavior       Outcome
       Engine         Engine         Engine
         |              |              |
         +--------------+--------------+
                        |
              Verification / Replay
                        |
                 Buyer Action
                        |
              Follow-up / Revision
```

### 3.1 分层职责

| 层 | 职责 | 不负责 |
| --- | --- | --- |
| 输入与发现 | 发现本地账单、合同、用量、执行与验收材料 | 猜测缺失文件 |
| 标准化 | 字段映射、币种、账户、身份、去重 | 自动解释通用合同 |
| 财务引擎 | 金额复算、分摊、对账、账期报告 | 判断业务价值 |
| 行为引擎 | 任务、决策、尝试、操作、重试与结果关联 | 把调用倒推成呈现或偏好 |
| 证据层 | 来源、哈希、规则版本、证据等级、应付区间 | 证明外部记录真实 |
| 决策层 | 买方工作项、处置记录、签核与续约建议 | 执行付款或退款 |
| 重放层 | 输入哈希、输出指纹、Proof Bundle、revision | 改写历史结论 |

## 4. 现有模块映射

| 模块 | 主要职责 | 处理原则 |
| --- | --- | --- |
| `standard/CORE.md`、`METRICS.md`、`CORR.md` | 对象、指标、身份与关联语义 | 单一标准；不另立平行命名 |
| `registry/vocabularies.yaml`、`schemas/` | 受管枚举与机器可读 schema | 改 YAML 后运行生成器，不手改消费者 |
| `review.py` | 买方条件核验，charges / delivery 分开 | 本地 JSON 观测，不是通用合同解析 |
| `canonical_finance.py` | 账期财务主链 | 不重复建设 |
| `period_intake.py` | 账期 bundle → case | 未知格式拒绝 |
| `spend_action.py` | Audit Case → 逐行工作项 | 不执行、不授权付款 |
| `buyer-ledger/buyer_ledger/` | 多平台账本、月结、revision、签核、重放 | 与 canonical finance 分工，不互相替代 |
| `task_economics.py` | 任务成本与验收关联 | 不把未知成本写成 0 |
| `telemetry_adapter.py`、`telemetry_identity.py` | OTel、LiteLLM、ccusage 导入与身份映射 | 候选遥测不是已验证账单 |
| `budget_control.py`、`control_receipt.py`、`control_adapter.py` | 预算建议、停止回执、后续费用 | 不重建控制引擎 |
| `evidence_review.py` | 证据等级、操作归属、应付区间、补证请求 | 缺证据扩大区间，不猜操作数 |
| `tool_value.py`、`incrementality.py` | 工具比较与增量分析 | 描述性比较不升级为因果 |
| `experiment_pairs.py`、`decision_utility.py` | 配对统计与留出策略比较 | 不做生产路由 |
| `experiment_runner.py`、`human_baseline.py`、`optimization_review.py`、`optimization_loop.py` | 本地实验、人工对照、优化复核 | 不自动应用、不声称实现节省 |
| `contracts.py` | C-01 四合同投影 | 只投影，不改业务状态 |
| `mcp_server.py` | MCP 工具入口 | 与 CLI 共用实现，不另写逻辑 |
| `ledger_bridge.py` | 统一 wheel 的 Buyer Ledger 命令分发 | 不复制 `buyer_ledger` 源码 |
| `money.py` | 显示舍入与特殊币种小数位 | 不改变计算精度 |
| `provider_contract.py` | Provider Manifest 准入 | 不联系上游引擎，不证明生产覆盖 |
| `lab/` | 研究期实验引擎 | 只留源码，不进入生产 wheel |
| `benchmark/` | 诊断与基准材料 | 只留源码，不进入生产 wheel |

## 5. Agent 与 LLM 的职责边界

应充分利用宿主 Agent，而不是所有能力都由 Verovo 自己实现。

| 工作 | 执行主体 | 约束 |
| --- | --- | --- |
| 文件发现与材料整理 | 宿主 Agent + Verovo | 不越过授权目录 |
| 账单候选解析 | LLM + 确定性校验 + 人工确认 | LLM 不生成金额常量 |
| 合同条款提取 | LLM 生成候选，人工确认适用性 | 未确认规则不得判定 |
| 金额复算 | Verovo 确定性引擎 | Decimal，不使用浮点 |
| 身份关联 | Verovo Correlation | 无证据不归并 |
| 证据充分性判断 | Verovo 规则 + 独立证据 | 缺证据保持区间或 UNPROVABLE |
| 业务解释 | 宿主 Agent | 不改变计算与裁决 |
| 付款与退款 | 外部财务系统及授权人员 | Verovo 不执行 |
| 供应商争议 | 人工授权的外部流程 | Verovo 不代发争议 |

### 5.1 LLM 红线

- 不向 LLM 发送不必要的原始数据行、凭据、联系人、Cookie 或登录态；
- 不让 LLM 直接生成金额、数量、税额、汇率或合同条款常量；
- LLM 输出必须先落为候选，再经过 schema、样例 dry-run 和人工确认；
- 同一版式后续重放不调用 LLM；
- LLM 解释不得进入金额计算或裁决字段。

## 6. 复用与自研边界

| 领域 | 处理方式 | 说明 |
| --- | --- | --- |
| Trace 采集 | 复用 OpenTelemetry | 不自造协议 |
| AI 成本与用量标准 | 兼容 FOCUS | 不另造通用账单标准 |
| Observability | 适配 Langfuse、Helicone、LiteLLM 等 | 作为数据来源，不作为产品核心依赖 |
| 账单解析 | 复用成熟解析工具，按真实格式补适配 | 不维护全供应商解析器 |
| 财务计算 | 自研核心 | 金额、分摊、对账、重放 |
| 合同规则引擎 | 自研核心 | 人工确认规则与版本 |
| 证据与 Proof | 自研核心 | 来源、哈希、版本、区间 |
| 经济价值度量 | 自研核心 | 任务成本、增量分析 |
| 供应商连接 | 插件式适配 | 由真实客户材料触发 |

最重要的原则：**不重复建设已经成熟的基础设施，把研发投入集中在经济语义、独立核验、证据责任和价值度量上。**

## 7. 技术建设优先级

### 第一优先级：数据接入与语义统一

- FOCUS 字段映射；
- OpenTelemetry GenAI 映射；
- 模型服务账单与用量导出；
- Agent CLI 日志；
- MCP 调用记录；
- 结构化 CSV / JSONL。

先支持已知格式、单供应商、单账户、单币种和已确认规则。未知格式拒绝处理，不猜字段。

### 第二优先级：确定性核验引擎

- 金额使用 Decimal；
- 原始数据不可变；
- 规则版本化；
- 每笔分摊可重放；
- 结果可追溯到原始证据；
- 证据不足保留 UNKNOWN / UNPROVABLE；
- AI 只帮助解析和解释，不替代财务计算。

### 第三优先级：独立证据体系

统一 Source ID、Event ID、Operation ID、Economic Operation ID、Task ID、Run ID、Evidence ID、Contract Version、Rule Version、Revision ID。

防止报告、原始证据和签核结果绑定不同版本。

### 第四优先级：经济价值计算

等前三层稳定后再研究：

- 工具增量价值；
- 模型替换实验；
- Harness 对任务成本的影响；
- 任务成功率与成本分布；
- 采购组合优化。

## 8. 技术评审清单（TR）

每个版本检查：

- [ ] 是否复用了现有对象和模块；
- [ ] 是否新增了同义字段或第二套口径；
- [ ] 金额是否使用 Decimal 并可复算；
- [ ] 重复导入、重试和恢复是否幂等；
- [ ] 未知金额、币种、数量是否保持 unknown；
- [ ] 同一数据集在不同输入顺序下是否产生相同归因；
- [ ] 证据、规则和报告是否绑定版本与哈希；
- [ ] 报告与签核是否绑定同一 revision；
- [ ] 是否执行或授权了付款、退款或外部控制；
- [ ] 是否把合成数据写成真实客户结果；
- [ ] 是否新增了没有真实阻塞的适配器；
- [ ] 测试、协议向量和重放是否通过。

## 9. 明确不做

- 第二套 CORE；
- 第二套 Financial Ledger；
- 通用 LLMOps Dashboard；
- 通用 Agent Gateway；
- 全供应商自动连接；
- 生产自动 Router；
- 自动支付和退款；
- 未经验证的公共 Agent 排名；
- Shapley 工具价值分配；
- 把 Provider SDK 写成当前商业产品线。

## 10. 分裂与重复建设识别

出现以下信号时，停止开发并回到架构评审：

1. 新模块与现有模块计算同一金额；
2. 新 schema 与现有 schema 表达同一对象；
3. 新报告绕过 Canonical Finance 或 Buyer Ledger；
4. 新身份字段与 `economic_operation_id` 或 `run_id` 重叠；
5. 新适配器没有真实客户材料；
6. 新指标无法追溯到 CORE / METRICS；
7. 新命令只是现有命令的展示包装；
8. 新文档重新定义产品定位。
