# SC-AUDIT-001 单供应商 AI 服务账期独立核验

**版本：** 1.0
**状态：** 冻结（2026-12-12）
**场景负责人：** 买方财务或采购负责人（真实案例待指定）
**产品负责人：** Verovo 产品负责人
**适用基线：** Verovo v1.12.0
**上游：** [IPD-03 需求与场景合同](../IPD-03-requirements-and-scenario-contracts.md)

## 1. 用户目标

确认某个供应商、某个账户、某个账期的费用是否有充分依据，并形成可执行的买方处理建议。

买方最终需要作出一个决定：

- 接受并付款；
- 挂起部分金额；
- 要求供应商补证；
- 提出争议；
- 续约、缩减或替换供应商。

## 2. 范围

| 维度 | 约束 |
| --- | --- |
| 供应商 | 一个 |
| 账户 | 一个 |
| 币种 | 一个 |
| 账期 | 一个自然月或合同定义的账期 |
| 买方负责人 | 一个具名负责人 |
| 决策日期 | 一个明确日期 |
| 数据来源 | 买方授权或买方合法持有的本地材料 |

跨供应商、跨账户、跨币种或跨账期的比较不在本场景内。需要比较时另立场景合同。

## 3. 输入材料

| 输入 | 来源 | 必须 | 用途 | 证据等级 |
| --- | --- | --- | --- | --- |
| Invoice | 供应商 | 是 | 供应商申报金额与行项目 | `invoice_only` |
| Contract / Pricing Rules | 买方或供应商 | 是 | 计费单位、单价、阶梯、折扣、承诺、退款 | `contract` |
| Usage Export | 供应商或平台 | 视场景 | 供应商计量数据 | `invoice_only` 或 `contract` |
| Agent Trace / Operation Log | 买方或运行时 | 视场景 | 实际执行的操作、尝试、重试和结果 | `events` |
| Authorization | 买方 | 视场景 | 预算、审批、授权范围和停止指令 | `state_version` |
| Payment / Credit | 买方财务 | 否 | 实际支付、Credit、退款和结算 | `state_version` |
| Delivery Acceptance | 业务负责人 | 否 | 任务是否通过验收 | `events` 或 `state_version` |

缺少某项材料时允许继续处理，但必须降低结论确定性，并生成补证请求。不得用默认值填补缺失字段。

### 3.1 证据等级

| 等级 | 含义 | 能支持 | 不能支持 |
| --- | --- | --- | --- |
| `invoice_only` | 只有供应商账单或申报 | 账单金额、行项目、供应商声明 | 收费是否合规、操作是否真实 |
| `contract` | 有合同或已确认计价规则 | 合同允许范围、单价与计费单位 | 实际操作数量、交付验收 |
| `events` | 有执行事件或业务回执 | 操作、尝试、重试、结果 | 合同条款自动解释、金额唯一确定 |
| `state_version` | 有授权、预算、停止或签核状态 | 授权范围、控制回执、版本一致性 | 外部记录真实性、完整覆盖 |

每一档都必须保留原始来源、内容哈希、采集方式、规则版本和证据责任主体。

## 4. 执行步骤

1. **Scope Definition**
   确定买方、供应商、账户、币种、账期、负责人和决策日期。

2. **Evidence Discovery**
   发现本地账单、合同、用量、执行记录、授权、支付和验收材料。缺失项登记为 open item。

3. **Source Mapping**
   建立字段映射、收费身份、账户身份和任务身份。重复记录与冲突记录分别标记。

4. **Rule Review**
   人工确认适用合同与计价规则，记录 `rule_id`、版本、确认人、确认时间和适用账期。

5. **Reconciliation**
   执行确定性复算：账单金额、合同规则复算金额、用量与账单匹配、重复收费、折扣、Credit、退款和币种差异。

6. **Evidence Verification**
   检查每条结论的证据充分性。证据不足时扩大应付区间或输出 UNPROVABLE。

7. **Difference Analysis**
   区分已解释差异、未解释差异、潜在差异和证据不足金额。不同类别不相加。

8. **Buyer Decision**
   生成 ready / evidence / review / unreviewed / partially settled / settled 工作项，形成付款、挂起、补证或争议建议。

9. **Follow-up**
   记录供应商反馈、Credit Note、实际支付、争议结果和版本修订。

10. **Period Reuse**
    下一账期复用规则、映射和报告结构，记录复用成本与结论差异。

## 5. 三种独立判断

### 5.1 Contract Permissibility

回答：合同允许收取什么？

输出：

- 适用规则与版本；
- 计费单位与单价；
- 阶梯、折扣、承诺和最低消费；
- 重试、取消、人工接管、无响应等条款；
- 合同允许的金额范围；
- 未披露或无法解释的条款。

不能从合同单独推出实际操作发生。

### 5.2 Transaction Verification

回答：实际发生了什么经济操作？

输出：

- 已观察尝试与操作；
- 操作归并依据；
- 重试、取消、超时和无响应；
- 人工接管与转交；
- 未归属尝试；
- 证据覆盖与缺口。

不能从调用次数直接推出操作次数，也不能从供应商记录单独推出买方独立证据。

### 5.3 Amount Identification

回答：现有证据能否确定唯一应付金额？

输出：

- 证据支持的应付区间；
- 已复算金额；
- 已解释差异；
- 未解释差异；
- 证据不足金额；
- 补证请求；
- 是否能够确定唯一金额。

如果证据只能支持区间，输出区间。不得把区间中点、最大值或经验比例写成确定金额。

## 6. 输出

一份完整账期核验至少包含：

1. Executive Summary：买方决定、账单金额、应付区间、待处理差异、证据不足金额；
2. Invoice Reconciliation：账单行、复算金额、匹配状态和差异；
3. Contract Compliance Review：规则、版本、允许范围和不符合项；
4. Transaction Verification：操作、尝试、归并依据和覆盖；
5. Payable Range：证据支持的应付区间；
6. Evidence Gap Report：缺失材料、影响和补证请求；
7. Delivery Acceptance Review：任务验收状态（如有）；
8. Task Economics：任务成本与每验收成功任务成本（如有）；
9. Buyer Action List：逐行处置工作项；
10. Replayable Proof Bundle：输入哈希、规则版本、计算版本和重放结果。

### 6.1 金额口径

必须严格区分：

- 账单金额；
- 已核对金额；
- 合同允许金额；
- 证据支持的应付金额；
- 已解释差异；
- 未解释差异；
- 证据不足金额；
- 已应用 Credit；
- 实际支付金额。

这些金额不能简单相加，也不能把未知金额当作确定差异。

## 7. 验收标准

财务人员能够：

1. 从原始材料复算应付区间与差异；
2. 检查每条结论的规则版本、来源和证据等级；
3. 识别哪些金额已核对、哪些待补证、哪些无法判断；
4. 据此作出接受、补证、争议或付款决定；
5. 在下一账期复用同一规则和映射；
6. 重放同一输入并得到一致结果。

### 7.1 工程验收

- 金额使用 `Decimal`，序列化为定点字符串；
- 重复导入幂等；
- 账期、账户、币种和供应商不混用；
- 未知字段保持 null / unknown；
- 报告、计算和签核绑定同一 revision；
- Proof Bundle 重放通过，源文件未被修改；
- 合成数据明确标注 `synthetic`。

### 7.2 业务验收

- 至少一条实际买方处置被记录；
- 处置记录包含决策前预期、实际动作、证据和负责人；
- 供应商反馈与 Credit 单独记录；
- 报告生成不作为业务验收；
- 发现差异不作为追回金额。

## 8. 现有能力映射

| 步骤 | 现有能力 | 边界 |
| --- | --- | --- |
| 账期材料导入 | `verovo intake`、Buyer Ledger `close init/ingest/mapping` | 已知 CSV / JSONL；未知格式拒绝 |
| 账单候选 | `verovo bill-candidate`、`verovo invoice-intake` | OCR 草稿不自动入账 |
| 合同规则复算 | Canonical Finance、`verovo recount`、Audit Case builder | 规则必须人工确认 |
| 买方标准核验 | `verovo review --task` | 本地 JSON 观测，不解析通用合同 |
| 证据档位与应付区间 | `verovo evidence-review` | 合成证据已验证，真实账期待验证 |
| 逐行处置 | `verovo spend-actions` | 不执行、不授权付款 |
| 月结与签核 | Buyer Ledger `close calculate/report/review/signoff` | 签核不是付款授权 |
| 重放 | `verovo proof export/replay`、Buyer Ledger `reproduce` | 本地一致性，不证明外部记录真实 |

## 9. 合成样例

`examples/audit-golden-case/` 是当前最完整的合成账期夹具，覆盖：

- 重复收费与已应用 Credit；
- 缺失任务归属；
- 币种不匹配；
- 折扣未应用；
- 退款缺失；
- 共享成本分摊；
- 未验证业务结果；
- 费率不匹配。

运行：

```bash
python3 scripts/validate_audit_case.py examples/audit-golden-case/audit-case.json
python3 healthcheck/verovo spend-actions \
  --case examples/audit-golden-case/audit-case.json \
  --json /tmp/verovo-spend-actions.json \
  --markdown /tmp/verovo-spend-actions.md
python3 -m unittest discover -s tests
```

该样例是合成数据，不代表真实供应商、真实错账率或客户结果。

## 10. 不在本场景内

- 跨供应商或跨账户合并；
- 多币种换算；
- 通用合同文本解析；
- 自动付款、退款或结算；
- 供应商收入确认；
- 生产路由或预算控制执行；
- 公共 Benchmark 或行业排名；
- 保险与风险定价。

## 11. 变更控制

改变以下内容必须发布新版本并更新 IPD-03：

- 输入材料清单；
- 证据等级定义；
- 三种判断的语义；
- 金额口径；
- 验收标准；
- 场景边界。

版本变化后，旧报告仍保留原版本号，不用新规则改写历史结论。
