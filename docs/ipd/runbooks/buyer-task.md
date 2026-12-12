# Buyer Task Runbook — SC-AUDIT-001

**用途：** 用现有命令完成一次单供应商账期核验，不新建财务引擎。
**适用：** Verovo v1.12.0。真实账期启动前先读 [材料与授权清单](../templates/real-period-authorization.md)。

以下命令假设已安装统一 `verovo` wheel；源码检出时可用 `python3 healthcheck/verovo` 替代 `verovo`。

## 1. 合成演练

先确认工具链可用。以下命令都在仓库根目录执行，使用 `healthcheck/tests/fixtures/canonical-finance/` 合成账期：

```bash
./examples/buyer-task-e2e.sh
```

该脚本会运行 canonical finance、proof export/replay、Audit Case 逐行处置和买方 review，并断言重放一致、不执行付款、charges 与 delivery 分开。也可以手工逐步运行：

```bash
mkdir -p /tmp/sc-audit-001
python3 scripts/run_canonical_finance.py \
  healthcheck/tests/fixtures/canonical-finance \
  --out /tmp/sc-audit-001/canonical.json
python3 healthcheck/verovo proof export \
  --bundle healthcheck/tests/fixtures/canonical-finance \
  --out /tmp/sc-audit-001/proof \
  --by synthetic-reviewer \
  --classification synthetic
python3 healthcheck/verovo proof replay \
  /tmp/sc-audit-001/proof \
  --bundle healthcheck/tests/fixtures/canonical-finance
```

预期：

- `finance=complete`，`verification=complete`，`delivery=partial`，`economics=partial`；
- `roi=None`，`cost_per_verified_success=86.00`；
- Proof export 的 `proof_status` 可能是 `FAIL`，因为该夹具故意包含一个买方拒绝的交付检查；`proof replay` 应为 `PASS`，`output_match=true`。

这一步验证的是计算、证据和重放链路，不是全 PASS 演示。

再用 Audit Case 合成夹具演练逐行处置：

```bash
python3 scripts/validate_audit_case.py examples/audit-golden-case/audit-case.json
python3 healthcheck/verovo spend-actions \
  --case examples/audit-golden-case/audit-case.json \
  --json /tmp/sc-audit-001/spend-actions.json \
  --markdown /tmp/sc-audit-001/spend-actions.md
```

预期：`ready_for_payment`、`evidence_required`、`review_required`、`unreviewed`、`partially_settled`、`settled` 分开出现；`executes_payment=false`。

买方标准核验：

```bash
python3 healthcheck/verovo review --sample \
  --html /tmp/sc-audit-001/review.html \
  --json /tmp/sc-audit-001/review.json
```

预期：charges 与 delivery 分开；缺失观测为 UNPROVABLE。

## 2. 真实账期目录

建议目录：

```text
case-<supplier>-<period>/
  materials/
    invoice.*
    contract.*
    usage.*
    operations.*
    authorization.*
    payment.*
    acceptance.*
  bundle/
    manifest.json
    tasks.csv
    runs.jsonl
    usage.jsonl
    bills.csv
    outcomes.csv
  close/
  outputs/
```

原始材料与生成物分开。`close/` 与 `outputs/` 可以重建，`materials/` 不可改写。

## 3. 真实账期步骤

### 3.1 材料发现

- 确认供应商、账户、币种、账期、负责人和决策日期；
- 按六类证据逐项登记；
- 缺失项写入 open items，不填入默认值；
- 确认数据授权与对外案例授权。

### 3.2 账期导入

```bash
verovo intake --bundle ./case-<supplier>-<period>/bundle \
  --out ./case-<supplier>-<period>/outputs/intake
verovo economics \
  --case ./case-<supplier>-<period>/outputs/intake/case.json \
  --json ./case-<supplier>-<period>/outputs/economics.json \
  --markdown ./case-<supplier>-<period>/outputs/economics.md
```

或者使用 Buyer Ledger 的账期包流程（需要 `verovo.period-job/1`；没有 period job 时先用 `bill-candidate book` 生成，或使用 `intake` 路径）：

```bash
verovo close init ./case-<supplier>-<period>/close --from-job ./bundle/period-job.json
verovo close ingest ./case-<supplier>-<period>/close --bundle ./bundle
verovo close mapping ./case-<supplier>-<period>/close
verovo close mapping ./case-<supplier>-<period>/close --confirm --review-by finance \
  --control-domain usage=vendor
verovo close calculate ./case-<supplier>-<period>/close
verovo close report ./case-<supplier>-<period>/close
```

注意：

- 未确认映射不得生成 canonical；
- vendor export 保持 vendor-controlled；
- invoice/OCR 草稿不自动入账；
- 混合币种先拆分，不合并。

### 3.3 规则确认

- 为每条适用规则记录 `rule_id`、版本、确认人、确认时间和适用账期；
- 规则参数由人工确认；
- 未确认规则只生成补证请求，不用于判定。

### 3.4 买方标准核验

为每个需要判定的事项建立 `task.json`：

```bash
verovo review --init ./case-<supplier>-<period>/outputs/task.json
# 填写 scope、criteria 和相对证据路径
verovo review \
  --task ./case-<supplier>-<period>/outputs/task.json \
  --html ./case-<supplier>-<period>/outputs/review.html \
  --json ./case-<supplier>-<period>/outputs/review.json
```

交付与收费分开。一个 lane 的 FAIL 不自动决定另一个 lane。

### 3.5 证据档位与应付区间

```bash
verovo evidence-review \
  --case ./case-<supplier>-<period>/outputs/evidence.json \
  --json ./case-<supplier>-<period>/outputs/evidence-review.json \
  --markdown ./case-<supplier>-<period>/outputs/evidence-review.md
```

缺事件证据时输出区间，不生成唯一操作数或过度收费金额。补证请求必须指向具体字段或记录。

### 3.6 逐行处置

```bash
verovo spend-actions \
  --case ./case-<supplier>-<period>/outputs/audit-case.json \
  --json ./case-<supplier>-<period>/outputs/spend-actions.json \
  --markdown ./case-<supplier>-<period>/outputs/spend-actions.md
```

只有版本化 `charge_reviews` 能把行标记为可付款。付款、挂起、补证和争议由买方记录。

### 3.7 月结、复核与签核

```bash
verovo close review ./case-<supplier>-<period>/close \
  --revision r1 \
  --by finance-reviewer \
  --scope "read report and reserve on open items" \
  --reservation "<未决项>"
verovo close signoff ./case-<supplier>-<period>/close \
  --revision r1 \
  --by buyer-controller \
  --scope "accept v1 with open items" \
  --reservation "<未决项>"
```

签核不是付款授权，不关闭未决项。已签核版本只能通过 `close revise` 追加新版本。

### 3.8 重放

```bash
verovo proof export \
  --bundle ./case-<supplier>-<period>/bundle \
  --out ./case-<supplier>-<period>/outputs/proof \
  --by <reviewer> \
  --classification confidential
verovo proof replay \
  ./case-<supplier>-<period>/outputs/proof \
  --bundle ./case-<supplier>-<period>/bundle
```

预期：源文件未修改；`output_match=true`；证据不足项保持 INDETERMINATE / UNCHECKED，不写成 PASS。

### 3.9 买方处置

填写 [买方处置记录](../templates/buyer-disposition.md)：

- 决策前基线；
- 实际动作；
- 关联证据；
- 供应商反馈；
- Credit 与实际结算；
- 人工分钟数；
- 是否愿意第二账期复用。

### 3.10 人工复核

由未参与原核验的复核人填写 [独立人工复核记录](../templates/human-review-record.md)，重点检查：

- 金额与币种；
- 规则适用与版本；
- 操作归并依据；
- 应付区间；
- 补证请求；
- 报告结论；
- 重放结果。

## 4. MCP 与 Skill 入口

宿主 Agent 可以使用：

- `verovo_review`：买方标准核验；
- `verovo_period_intake`：账期 bundle → case；
- `verovo_economics_ops`：`evidence_review`、`control_coverage`、`tool_value_analyze` 等；
- `verovo_telemetry_import`：OTel / LiteLLM / ccusage 导入。

Skill 任务入口：

- `verovo-review-charge`
- `verovo-review-delivery`
- `verovo-prepare-dispute`

## 5. 禁止事项

- 不把合成数据写成真实客户结果；
- 不把 vendor export 写成 Buyer Verified；
- 不把 issued credit 写成 realized saving；
- 不把发现差异写成供应商认可或已追回；
- 不把报告生成写成买方采用；
- 不执行、不授权付款或退款；
- 不绕过未确认规则直接判定；
- 不新增第二套财务引擎或第二套身份口径。

## 6. 完成检查

- [ ] 账期、供应商、账户、币种唯一；
- [ ] 六类证据已登记，缺失项有补证请求；
- [ ] 合同规则已确认并带版本；
- [ ] 收费、交付、控制、价值结论分开；
- [ ] 应付区间可复算；
- [ ] 报告与签核绑定同一 revision；
- [ ] Proof replay 通过；
- [ ] 买方实际处置已记录；
- [ ] 独立人工复核已完成；
- [ ] 未把任何合成或未知结果写成确定事实。
