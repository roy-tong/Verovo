# IPD 整改任务包

**版本：** 1.0 · 2026-12-12
**基线：** `main` @ `515ac08`（v1.12.0）
**用途：** 把 IPD 总纲转成可执行、可验收、可逐项关闭的工程任务。每个任务列出目标、文件、步骤、验收命令、依赖和状态。

## 1. 使用方式

1. 先读 [IPD 总纲](README.md)、[落地审查](IPD-LANDING-REVIEW-2026-12-12.md) 和 [SC-AUDIT-001](scenarios/SC-AUDIT-001.md)。
2. 只执行状态为 `READY` 的任务。`DONE` 不要重复做，`BLOCKED` 需要用户提供真实材料或决策。
3. 任务完成后更新本文件的状态和证据，不把“写完文档”当成“完成业务验证”。
4. 任何新任务必须回答：服务哪个 IPD 决策、哪个场景、哪个买方动作。
5. 不新增第二套 CORE、财务引擎、实验引擎或身份口径。

### 状态说明

| 状态 | 含义 |
| --- | --- |
| `DONE` | 本轮已完成并验证 |
| `READY` | 可立即执行，不依赖外部材料 |
| `BLOCKED` | 需要真实账期、真实买方、授权或外部决策 |
| `DEFERRED` | 明确不在当前周期 |

## 2. 任务总表

| ID | 任务 | 状态 | 依赖 |
| --- | --- | --- | --- |
| V-IPD-001 | 产品定义单一来源 | DONE | — |
| V-IPD-002 | 标注旧 Provider-first 文档 | DONE | V-IPD-001 |
| V-IPD-003 | 更新工程基线与测试计数 | DONE | — |
| V-IPD-004 | 冻结 SC-AUDIT-001 | DONE | V-IPD-001 |
| V-IPD-005 | 选择真实账期 | BLOCKED | 用户提供供应商、账户、账期、负责人 |
| V-IPD-006 | 数据授权与材料清单 | BLOCKED | V-IPD-005 |
| V-IPD-007 | Buyer Task runbook 与合成验证 | DONE | V-IPD-004 |
| V-IPD-008 | 独立人工复核 | BLOCKED | V-IPD-005 / V-IPD-006 |
| V-IPD-009 | 实际买方处置 | BLOCKED | V-IPD-008 |
| V-IPD-010 | 第二账期复用 | BLOCKED | V-IPD-009 |
| V-IPD-011 | 公开入口与 Skill 口径统一 | DONE | V-IPD-001 |
| V-IPD-012 | Buyer Ledger 状态与测试计数 | DONE | V-IPD-003 |
| V-IPD-013 | 真实账期启动会 | READY | V-IPD-005 |

## 3. 已完成任务

### V-IPD-001 产品定义单一来源

**目标：** 消除 README、product-definition、ROADMAP 之间的定位冲突。

**改动：**

- `docs/product-definition.md`：基线改为 2026-12-12 / v1.12.0，新增 Document authority；
- `ROADMAP.md`：产品边界更新为 2026-12-12，加入 IPD 与 SC-AUDIT-001 链接，更新实现状态；
- `docs/ipd/README.md`：新增 IPD 总纲；
- `docs/ipd/IPD-02-product-charter.md`：新增文档治理与单一来源顺序；
- `README.md`、`README.zh-CN.md`、`llms.txt`：更新入口与边界措辞。

**验收：**

```bash
grep -n "Document authority" docs/product-definition.md
grep -n "IPD baseline" ROADMAP.md README.md llms.txt
```

**结果：** 产品定义、Roadmap、README 和 llms.txt 指向同一组来源。

### V-IPD-002 标注旧 Provider-first 文档

**目标：** 保留 Provider SDK 与测量设计作为开放参考，不继续写成当前 MVP 或商业产品线。

**改动：**

- `product/PRODUCT.md`、`MVP.md`、`AUDIT.md`、`ARCHITECTURE.md`、`PROVIDER-SDK.md`、`HOSTED-ANALYTICS.md`、`DEPLOYMENT.md`：顶部加历史假设横幅；
- `product/README.md`：新增旧文档索引与当前状态；
- `buyer-ledger/README.md`：删除“Provider 侧范围不受影响”的旧表述；
- `docs/developer-guide.md`、`docs/developer-guide.zh-CN.md`：Provider 试用与 Product MVP 标注历史假设；
- `docs/provider-onboarding.md`、`sdk/README.md`、`examples/README.md`：标注开放测量层，不是当前商业产品线；
- `website/faq.html`、`skills/verovo/SKILL.md`：区分开放测量 SDK 与当前买方入口。

**验收：**

```bash
grep -n "历史假设\|Historical hypothesis\|historical hypothesis" product/*.md docs/developer-guide*.md docs/provider-onboarding.md sdk/README.md
grep -n "Provider 侧范围不受影响" buyer-ledger/README.md || true
```

**结果：** 旧文档仍可读，但不再与当前产品定义竞争。

### V-IPD-003 更新工程基线与测试计数

**目标：** 用 v1.12.0 和当前测试结果替换 11 月基线。

**改动：**

- `docs/development-plan.md`、`docs/development-plan.zh-CN.md`：基线 v1.12.0；实施状态 2026-12-12；
- `docs/feature-status.md`：新增 Current baseline 段；
- `ROADMAP.md`：实现状态 2026-12-12；
- `buyer-ledger/README.md`：测试数 173 → 453。

**验收：**

```bash
cd healthcheck && python3 -m unittest discover -s tests
cd ../buyer-ledger && python3 -m unittest discover -s tests -t .
cd .. && python3 -m unittest discover -s tests
```

**结果（2026-12-12）：**

- Healthcheck：919 项，OK（4 skipped）；
- Buyer Ledger：453 项，OK；
- 根目录：71 项，OK。

### V-IPD-004 冻结 SC-AUDIT-001

**目标：** 把首个商业场景固定为可执行合同。

**改动：**

- `docs/ipd/IPD-03-requirements-and-scenario-contracts.md`：需求分层、三种判断、功能与技术需求；
- `docs/ipd/scenarios/SC-AUDIT-001.md`：范围、输入、证据等级、步骤、输出、验收、现有能力映射、排除项与变更控制。

**验收：**

```bash
test -f docs/ipd/scenarios/SC-AUDIT-001.md
grep -n "Contract Permissibility\|Transaction Verification\|Amount Identification" docs/ipd/scenarios/SC-AUDIT-001.md
```

**结果：** 场景合同 v1.0 已冻结。

### V-IPD-007 Buyer Task runbook 与合成验证

**目标：** 用现有命令串联一次买方任务，不新建引擎。

**改动：**

- `docs/ipd/runbooks/buyer-task.md`：合成演练、真实账期目录、导入、规则确认、review、evidence-review、spend-actions、close、proof、处置与复核；
- `examples/buyer-task-e2e.sh`：一条命令跑通合成账期链，断言重放一致、不执行付款、收费与交付分开。

**验收：**

```bash
./examples/buyer-task-e2e.sh
```

预期：`synthetic chain: PASS`；proof replay `PASS`；`executes_payment=false`；buyer review charges `PASS`、delivery `FAIL`（夹具故意包含未满足的交付条件）。

```bash
# 合成账期财务与重放（手工步骤，仓库根目录执行）
mkdir -p /tmp/sc-audit-001
python3 scripts/run_canonical_finance.py healthcheck/tests/fixtures/canonical-finance --out /tmp/sc-audit-001/canonical.json
python3 healthcheck/verovo proof export --bundle healthcheck/tests/fixtures/canonical-finance --out /tmp/sc-audit-001/proof --by synthetic-reviewer --classification synthetic
python3 healthcheck/verovo proof replay /tmp/sc-audit-001/proof --bundle healthcheck/tests/fixtures/canonical-finance
```

预期：canonical 生成；proof replay `PASS`；proof export 可因夹具中的买方拒绝交付检查而显示 `FAIL`，这不是工具错误。

```bash
python3 scripts/validate_audit_case.py examples/audit-golden-case/audit-case.json
python3 healthcheck/verovo spend-actions --case examples/audit-golden-case/audit-case.json --json /tmp/sc-audit-001/spend-actions.json --markdown /tmp/sc-audit-001/spend-actions.md
```

预期：逐行工作项分开；`executes_payment=false`。

**结果：** runbook 已完成；合成链路可执行。真实账期步骤等待 V-IPD-005。

### V-IPD-011 公开入口与 Skill 口径统一

**目标：** 公开入口不再把 Provider 试用写成当前商业入口。

**改动：**

- `README.md`、`README.zh-CN.md`、`llms.txt`；
- `skills/verovo/SKILL.md`；
- `website/faq.html`；
- `examples/README.md`、`sdk/README.md`。

**验收：**

```bash
grep -rn "live-provider" README.md README.zh-CN.md llms.txt docs/feature-status.md || true
grep -n "开放测量 SDK\|open measurement layer" website/faq.html sdk/README.md README.md
```

**结果：** 公开入口已区分当前买方产品与开放测量层。

### V-IPD-012 Buyer Ledger 状态与测试计数

**目标：** 去掉 Buyer Ledger 与旧 Provider 范围的绑定，更新验证数字。

**改动：**

- `buyer-ledger/README.md`：Buyer-first 定位；453 项测试。

**验收：**

```bash
grep -n "453 项" buyer-ledger/README.md
grep -n "product/MVP.md" buyer-ledger/README.md || true
```

**结果：** 完成。

## 4. 阻塞任务

### V-IPD-005 选择真实账期

**状态：** BLOCKED。

**需要用户提供：**

| 字段 | 当前值 |
| --- | --- |
| 买方主体 | 未提供 |
| 供应商 | 未提供 |
| 账户 ID | 未提供 |
| 币种 | 未提供 |
| 账期起止 | 未提供 |
| 买方负责人 | 未提供 |
| 数据所有者 | 未提供 |
| 决策日期 | 未提供 |
| 数据分类 | 未提供 |

**可立即做的准备：**

- 使用 [真实账期材料与授权清单](templates/real-period-authorization.md) 建立候选记录；
- 优先选择团队自己的 Agent 支出，降低授权难度；
- 至少确认账单与合同可得，再启动。

**完成定义：** 上表全部填写，且至少取得账单与合同。

### V-IPD-006 数据授权与材料清单

**状态：** BLOCKED（模板已建，真实材料未取得）。

**需要完成：**

- 六类证据逐项标记存在、来源、采集方式、哈希、等级和负责人；
- 授权由数据所有者或买方负责人给出；
- 缺失项写入补证请求；
- 确定数据保留与删除方式；
- 确定对外案例授权。

**完成定义：** 清单无空白，或空白项都有明确阻塞原因与负责人。

### V-IPD-008 独立人工复核

**状态：** BLOCKED。

**前置：** V-IPD-005、V-IPD-006、第一版真实报告。

**完成定义：**

- 复核人未参与原核验；
- 覆盖金额、规则、操作归并、应付区间、补证请求、报告结论和重放；
- 差异按计算、规则、证据、身份、口径、报告分类；
- 复核结论写明是否可复算、是否可重放、是否存在无依据的确定结论。

### V-IPD-009 实际买方处置

**状态：** BLOCKED。

**前置：** V-IPD-008。

**完成定义：**

- 决策前基线已记录；
- 实际动作是付款、部分付款、挂起、补证、争议、续约、替换或未改变；
- 动作有负责人、时间和关联证据；
- 供应商反馈、Credit 和实际结算分开；
- 人工分钟数已记录；
- 是否愿意第二账期复用已记录。

### V-IPD-010 第二账期复用

**状态：** BLOCKED。

**前置：** V-IPD-009。

**完成定义：**

- 第二账期使用同一规则和映射；
- 记录复用成本、人工变化、结论差异和维护障碍；
- 第二账期有独立的报告 revision 和重放；
- 不用第一账期结论替代第二账期证据。

## 5. 可立即执行的下一步

### V-IPD-013 真实账期启动会

**状态：** READY。

**目的：** 在不写代码的情况下确定 V-IPD-005 和 V-IPD-006。

**议程：**

1. 选定一个供应商、一个账户、一个币种、一个账期；
2. 指定买方负责人、数据所有者、验收负责人和决策日期；
3. 逐项确认六类证据是否可得；
4. 确认授权范围与对外案例边界；
5. 确认第一版报告和人工复核时间；
6. 记录无法解决的问题和下次检查日期。

**输出：**

- 填好的 [真实账期材料与授权清单](templates/real-period-authorization.md)；
- 阻塞项列表；
- 第一版报告交付日期。

## 6. 本轮不做

- 不新增第二套财务引擎；
- 不新增供应商自动连接；
- 不新增公共 Benchmark；
- 不做生产自动 Router；
- 不做自动付款或退款；
- 不把 Provider-side Analytics 恢复为当前商业产品线；
- 不在没有真实账期时继续扩充功能清单。

## 7. 本轮完成定义

本轮整改在以下条件满足时视为完成：

- [x] 产品定义单一来源；
- [x] 旧 Provider-first 文档已标注；
- [x] 工程基线更新到 v1.12.0；
- [x] SC-AUDIT-001 已冻结；
- [x] Buyer Task runbook 已完成；
- [x] 公开入口与 Skill 口径统一；
- [x] 真实账期材料、处置和复核模板已建立；
- [ ] 真实账期已选定（等待用户）；
- [ ] 真实材料与授权已取得（等待用户）；
- [ ] 独立人工复核已完成（等待真实账期）；
- [ ] 实际买方处置已记录（等待真实买方）；
- [ ] 第二账期复用已验证（等待第一账期）。

前七项是工程与文档交付；后五项是业务验证，必须由真实材料驱动，不能用合成数据替代。
