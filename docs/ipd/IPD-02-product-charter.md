# IPD-02 产品战略与组合（Product Charter）

**版本：** 1.0 · 2026-12-12
**状态：** 已冻结。产品定位、能力组合、北极星指标和非目标以本文为准。

## 1. 产品定位

**Verovo 是 AI Agent 经济活动的独立买方核验与价值度量基础设施。**

Buyer-first Independent Measurement & Audit Layer for the Agent Economy。

核心承诺：

- 每笔费用都有可追溯的依据；
- 每项收费都能核对合同与实际操作；
- 每项交付都有明确的验收标准；
- 每个经济结论都能说明证据边界；
- 每项采购建议都能复算。

Verovo 不替买方付款，不替供应商确认收入，不成为模型网关，也不出售排名。

## 2. 产品边界

### 2.1 三层能力

| 层 | 回答的问题 | 买方决定 | 当前优先级 |
| --- | --- | --- | --- |
| **Audit the Money** | 费用是否真实、正确、经过授权并得到处置？ | 付款、挂起、补证、供应商复核 | P0 |
| **Measure the Behavior** | 任务与费用之间发生了什么？ | 先复核谁、如何归集成本、如何减少浪费 | P1 |
| **Attribute the Value** | 哪个工具、Agent 或工作流值得下一个可比任务？ | 保留、替换、采购 | P2 |

三层能力共用证据，不合并成一个综合评分。

### 2.2 能力依赖

```text
Audit the Money
  建立可信的费用、合同与操作事实
        ↓
Measure the Behavior
  建立任务、决策、尝试、操作、成本与结果的关联
        ↓
Attribute the Value
  在可比任务与有效干预下比较工具和方案
```

顺序是能力依赖，不要求每个客户使用全部三层。

### 2.3 首个商业交付

**单供应商、单账户、单币种、单账期的独立核验。**

买方提供账单、合同或计价规则、用量记录和可得的执行记录。Verovo 交付：

- 账单复算与合同规则核验；
- 用量与账单匹配；
- 操作真实性核验；
- 应付区间；
- 差异与证据缺口清单；
- 补证请求；
- 买方处置建议；
- 可重放的 Proof Bundle。

## 3. 产品组合

### Layer 1：Audit the Money（P0）

解决：费用是否真实发生、收费是否符合合同、金额是否正确、操作是否经过授权、账单是否能够独立复核、差异是否得到处置。

主要能力：

- Invoice Reconciliation；
- Contract Rule Review；
- Evidence-conditioned Payable Range；
- Discrepancy Report；
- Evidence Request；
- Spend Actions；
- Buyer Period Close。

### Layer 2：Measure the Behavior（P1）

解决：Agent 做了什么、工具如何被选择、实际执行了多少次、重试和回退发生了什么、成本如何归属到任务、多少执行结果可以验证。

主要能力：

- Task / Run Linkage；
- Candidate / Selection Measurement；
- Attempt / Operation Resolution；
- Retry Analysis；
- Cost Attribution；
- Cost per Verified Success。

### Layer 3：Attribute the Value（P2）

解决：哪个工具值得保留、哪个模型更适合任务、替换是否改善结果、成本下降是否伴随质量变化、采购组合是否合理。

主要能力：

- Comparable Task Economics；
- Controlled Tool Experiments；
- Incrementality；
- Decision Utility；
- Procurement Intelligence。

第三层的增量结论必须有有效干预或实验支持。描述性比较不升级为增量价值。

## 4. 商业模式

**Open Source Core + Professional Assurance Service + Enterprise Intelligence。**

| 层 | 对象 | 内容 | 目的 |
| --- | --- | --- | --- |
| 开源核心 | 开发者、Agent 用户 | 本地核验、数据标准、核验规则、Conformance、CLI / MCP / SDK、Proof Bundle | 采用、复核与公信力 |
| 专业服务 | 企业买方 | 单账期独立审计、合同规则复核、账单与操作匹配、证据缺口处理、财务报告、争议支持 | 验证真实付费需求 |
| 企业平台 | 企业 AI 管理与采购团队 | 多供应商核验、任务经济性、工具比较、采购组合、长期基准、治理与审计 | 长期高价值业务 |

### 4.1 收费模式

| 模式 | 计价依据 | 适用场景 |
| --- | --- | --- |
| 按账期 | 供应商 × 账户 × 账期 | 独立账单审计 |
| 按审计项目 | 范围、复杂度、人工复核 | 复杂合同与争议 |
| 企业年费 | 多供应商、数据接入、持续核验 | 长期企业管理 |

当前不发布固定企业价格。先统计单账期处理时间、人工复核分钟数、数据清洗成本、证据补充成本、报告修改成本、用户实际节约的工作量和客户愿意支付的金额。

### 4.2 收入口径

以下四项分别记录，不合并：

1. 潜在差异金额；
2. 客户认可的差异；
3. 供应商更正的金额；
4. 实际到账或实际少付的金额。

发现差异不等于追回。issued credit 不等于 realized saving。

## 5. 北极星指标

**Decision Change Rate / Verified Decision Impact：有多少真实买方经济决策受到可复核核验结果的实质影响。**

决策包括：

- 账单被确认、挂起或拒绝；
- 供应商被要求补充证据；
- 收费差异得到纠正；
- 预算或授权策略调整；
- Agent、工具或供应商被保留或替换；
- 采购或续约决策发生变化。

记录方式：

- 决策前预期动作；
- 核验后的实际动作；
- 关联证据；
- 决策人与时间。

没有决策前基线时，只能报告 Decision Supported / Confirmed，不能声称决策被改变。

### 5.1 配套指标

| 指标 | 目的 |
| --- | --- |
| Audit Coverage | 多少账单金额进入有效核验 |
| Evidence Completeness | 重要经济主张有多少具备充分证据 |
| Verification Accuracy | 核验结果是否正确 |
| Unsupported Definitive Verdict Rate | 缺少证据却给出确定结论的比例 |
| Human Minutes per Audit | 每次审计所需人工时间 |
| Second Period Reuse | 客户是否持续使用 |
| Evidence Request Closure | 补证是否真正完成 |
| Commercial Conversion | 是否愿意为服务付费 |

`Unsupported Definitive Verdict Rate` 是工程质量硬约束，不能通过提高覆盖率来牺牲。

## 6. 长期壁垒

长期壁垒按建设顺序排列：

```text
Economic Event Infrastructure
  统一经济事件、账单、合同、操作和结果的数据基础
        ↓
Independent Verification Protocol
  可复算、可复现、可争议、可验证的方法与标准
        ↓
Verified Economic Data
  跨供应商、Agent、工具和业务结果的真实数据
        ↓
Economic Decision Authority
  成为付款、续约和工具选择的可信依据
```

四层不是并行建设。先有数据基础，再有核验方法，再积累真实数据，最后才可能成为经济决策依据。

Verovo 不因为建立了 Schema 就宣称建立了行业度量。真正的壁垒是持续获得真实经济活动数据、独立验证这些数据，并让市场愿意依据结果做决策。

## 7. 非目标

| 暂缓事项 | 原因 |
| --- | --- |
| 自建完整 Agent Gateway | 与独立度量定位冲突，已有成熟竞争产品 |
| 通用云 FinOps | 市场竞争成熟，容易偏离 Agent 经济核验 |
| 全量供应商自动接入 | 适配工作大，缺少真实业务反馈 |
| 大规模公共 Benchmark | 缺少真实、独立验证的样本 |
| 复杂实时自动控制 | 先证明监控与核验结果可靠 |
| 支付、结算、钱包 | 不属于当前核心能力 |
| Token / Web3 网络 | 先建立真实交易与独立核验需求 |
| 保险与风险定价 | 需要更成熟的损失数据与精算基础 |
| Provider-side 商业分析产品线 | 与买方独立核验存在利益冲突风险 |
| 公共 Agent 排名与忠诚度分数 | 证据不足，容易误导采购 |

这些不是永远不做，而是不能占用当前研发资源。

## 8. 文档治理

### 8.1 产品定义单一来源

产品定义的权威顺序：

1. `docs/product-definition.md`：产品边界与当前能力；
2. `docs/ipd/README.md`：IPD 战略与决策；
3. `docs/ipd/IPD-02-product-charter.md`：定位、组合与商业模式；
4. `ROADMAP.md`：当前重点与验证路线；
5. `docs/development-plan.md` / `docs/development-plan.zh-CN.md`：研发计划；
6. `docs/feature-status.md`：实现状态与边界。

README、llms.txt、网站和 Skill 只引用上述来源，不另立产品定义。

### 8.2 旧文档处理

`product/PRODUCT.md`、`product/MVP.md`、`product/AUDIT.md`、`product/ARCHITECTURE.md`、`product/PROVIDER-SDK.md`、`product/HOSTED-ANALYTICS.md`、`product/DEPLOYMENT.md` 描述的是 Provider-first 历史假设，不再是当前 MVP 或商业产品线。

处理原则：

1. 保留 SDK、采集与测量设计作为开源基础设施参考；
2. 文件顶部标注“历史假设，非当前产品线”；
3. 不再从 README 或产品入口把 Provider 试用写成当前商业入口；
4. 需要恢复 Provider 商业研究时，另立研究假设和验证计划。

### 8.3 变更控制

改变产品定位、首个商业场景、三层能力边界或北极星指标，必须同时更新：

- 本文；
- `docs/product-definition.md`；
- `ROADMAP.md`；
- README / llms.txt 的定位段落；
- 相关评测与验收口径。

只改一处视为文档漂移。

## 9. 停止规则

- 产品定位回到“通用成本管理”且无法说明独立核验差异：暂停扩展，回到买方任务。
- 首个商业场景无法取得真实材料：只发布方法与合成样例，不宣称市场价值。
- 报告无法影响任何真实买方动作：暂停价值评分与采购建议，回修证据与交付。
- 客户只购买“追回金额”且 Verovo 无法证明追回：不做追回承诺。
- Provider 付费与买方核验结论发生利益冲突：暂停 Provider 商业研究，保持独立核验。
