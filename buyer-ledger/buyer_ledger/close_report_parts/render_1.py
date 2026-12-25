from __future__ import annotations
import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from buyer_ledger import __version__
from buyer_ledger.close import CloseError, load_period_job

def _money_layers(report: Dict[str, Any]) -> Dict[str, Any]:
    """Name what is known, unknown and who must supply the missing input.

    A missing economics source or incomplete invoice is not a row of dashes:
    each layer says why the number is absent and what changes that.
    """
    amounts = report['amounts']
    economics = report.get('task_economics') or {}
    open_items = report.get('open_items') or []
    currency = report['scope']['currency']
    confirmed = ['%s %s %s' % (label, amounts[key], currency) for (label, key) in (('供应商账单总额', 'invoice_total'), ('按已批准规则重新计价', 'rule_repriced_subtotal'), ('来自独立来源的可归属金额', 'distinct_source_reconciled'), ('已解释调整项', 'known_adjustments'), ('未解释差额', 'open_difference')) if amounts.get(key) not in (None, '')]
    unallocated = [row for row in economics.get('unallocated') or [] if isinstance(row, dict)]
    if unallocated:
        samples = []
        for row in unallocated[:2]:
            samples.append('%s %s %s' % (_text(row.get('kind')) or '未归属', _text(row.get('amount')) or '金额未知', _text(row.get('currency')) or currency))
        unattributed = '%d 笔未归属成本：%s' % (len(unallocated), '；'.join(samples))
    elif economics.get('status') == 'not_applicable':
        unattributed = '不适用：本期未纳入 outcomes 来源，没有任务成本需要归因（不是 0）'
    else:
        unattributed = '无：没有登记未归属成本'
    if open_items:
        samples = ['%s（%s）' % (item.get('id'), _OPEN_ITEM_ROOT_CAUSES.get(_text(item.get('kind')), _text(item.get('kind')))) for item in open_items[:2]]
        missing_records = '%d 条待处理项，例如 %s' % (len(open_items), '、'.join(samples))
    else:
        missing_records = '无'
    unknown_fields = []
    if amounts.get('invoice_total') in (None, ''):
        unknown_fields.append('供应商账单总额（缺完整的账单行或金额）')
    for (label, key) in (('完全加载成本', 'fully_loaded_cost'), ('cost per verified success', 'cost_per_verified_success'), ('ROI', 'roi')):
        if economics.get(key) in (None, ''):
            unknown_fields.append(label)
    if unknown_fields:
        if economics.get('status') == 'not_applicable':
            reason = '缺 outcomes 来源与已验证成功数'
        else:
            reason = '；'.join((value for value in (_text(economics.get('reason')), _text(economics.get('roi_reason'))) if value)) or '缺已验证结果或成本归因'
        not_computable = '%s（%s）' % ('、'.join(unknown_fields), reason)
    else:
        not_computable = '无：核心经济指标均已计算'
    inputs = []
    if amounts.get('invoice_total') in (None, ''):
        inputs.append('财务补齐账单行（charge_id、金额、币种）')
    if economics.get('status') == 'not_applicable':
        inputs.append('运营提供 outcomes 导出（task_id、status、verified、value）')
    elif economics.get('cost_per_verified_success') in (None, ''):
        inputs.append('运营补齐 outcomes 的验收人、验收时间、verified 或来源字段')
    if economics.get('fully_loaded_cost') in (None, ''):
        inputs.append('财务与运营确认完全加载成本口径')
    if economics.get('roi') in (None, '') and economics.get('outcome_source_present'):
        inputs.append('运营补充 outcomes.value 与对应币种；缺失不是 0，也不等于文件未提供')
    needed_inputs = '；'.join(inputs) or '无：指标已完整，无需补充'
    return {'confirmed': {'items': confirmed, 'text': '；'.join(confirmed) or '无：账单行或金额缺失，总额是未知而不是 0'}, 'unattributed': {'count': len(unallocated), 'text': unattributed}, 'missing_records': {'count': len(open_items), 'text': missing_records}, 'not_computable': {'text': not_computable}, 'needed_inputs': {'items': inputs, 'text': needed_inputs}}

def _needs_money_layers(report: Dict[str, Any]) -> bool:
    economics = report.get('task_economics') or {}
    return economics.get('status') == 'not_applicable' or report['amounts'].get('invoice_total') in (None, '') or economics.get('cost_per_verified_success') in (None, '') or (economics.get('roi') in (None, ''))

def _unresolved_items(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in report.get('open_items') or [] if item.get('state') not in ('resolved', 'closed', 'not_applicable')]

def _priority_amount(item: Dict[str, Any], report_currency: str):
    value = item.get('amount')
    if value in (None, ''):
        return (None, False)
    amount = _dec(value, 'open item amount')
    currency = _text(item.get('currency')).upper()
    known = not currency or not report_currency or currency == report_currency
    return (amount, known)

def _open_item_priority(report: Dict[str, Any]) -> Dict[str, Any]:
    unresolved = _unresolved_items(report)
    if not unresolved:
        return {'items': [], 'gross': None, 'deduped': None, 'currency': None, 'unknown_currency': 0, 'lines': 0}
    currency = _text((report.get('scope') or {}).get('currency')).upper() or None
    counts: Dict[str, int] = {}
    for item in unresolved:
        kind = _text(item.get('kind')) or 'open_item'
        counts[kind] = counts.get(kind, 0) + 1

    def key(item):
        (amount, known) = _priority_amount(item, currency)
        due = _text(item.get('due_at') or item.get('due_date') or item.get('payment_due') or item.get('deadline'))
        return (0 if known else 1, -abs(amount) if amount is not None and known else 0, due or '9999', _confidence_rank(item), 0 if _is_persistent(item) else 1, 0 if item.get('systemic') or counts.get(_text(item.get('kind')), 0) >= 3 else 1, _text(item.get('id')))
    ordered = sorted(unresolved, key=key)
    groups: Dict[str, Dict[str, Any]] = {}
    gross = Decimal('0')
    unknown = 0
    for item in unresolved:
        (amount, known) = _priority_amount(item, currency)
        if amount is None:
            continue
        if not known:
            unknown += 1
            continue
        gross += abs(amount)
        line = _text(item.get('line_ref')) or _text(item.get('id'))
        group = groups.setdefault(line, {'amount': Decimal('0'), 'items': []})
        group['amount'] = max(group['amount'], abs(amount))
        group['items'].append(item.get('id'))
    deduped = sum((group['amount'] for group in groups.values())) if groups else Decimal('0')
    return {'items': ordered, 'gross': _money(gross) if groups else None, 'deduped': _money(deduped) if groups else None, 'currency': currency, 'unknown_currency': unknown, 'lines': len(groups)}

def _business_group_view(group: Dict[str, Any]) -> Tuple[str, str]:
    kind = _text(group.get('kind'))
    cause = _BUSINESS_ROOT_CAUSES.get(kind) or _OPEN_ITEM_ROOT_CAUSES.get(kind) or _text(group.get('root_cause')) or '待处理差异'
    action = _BUSINESS_ACTIONS.get(kind)
    if not action:
        candidate = _text(group.get('action'))
        action = candidate if any(('一' <= char <= '\u9fff' for char in candidate)) else '由负责人补齐处理材料并登记结果'
    return (cause, action)

def _business_authority(authority: Dict[str, Any]) -> str:
    signers = [str(value) for value in authority.get('qualified_signers') or []]
    if not signers:
        return '未识别'
    return '%s（买方 %s）' % ('、'.join(signers), authority.get('org_id') or '未识别')

def _business_report_main(report: Dict[str, Any]) -> List[str]:
    amounts = report['amounts']
    currency = report['scope']['currency']
    unresolved = _unresolved_items(report)
    economics = report.get('task_economics') or {}
    delivery = report['verdicts'].get('Delivery Accepted') or {}
    accepted_count = len(delivery.get('rows') or []) if delivery.get('status') == 'PASS' else 0
    if unresolved:
        decision = '当前不建议直接付款或续约：还有 %d 项未决事项。' % len(unresolved)
    else:
        decision = '当前没有未决事项；是否付款或续约仍由买方负责人决定。'
    lines = ['## 本期业务结论', '', f'- **{decision}**', '- 供应商账单 %s %s；按已批准规则重算 %s %s；未解释差额 %s %s。' % (_display(amounts['invoice_total']), currency, _display(amounts['rule_repriced_subtotal']), currency, _display(amounts['open_difference']), currency), '- 买方验收：%s。' % ('已有 %d 条任务验收记录通过' % accepted_count if accepted_count else '任务交付尚不能确认'), '- 每个已验证成功任务成本：%s；投资回报：%s。' % (_display(economics.get('cost_per_verified_success')) if economics.get('cost_per_verified_success') not in (None, '') else '暂时无法计算', _display(economics.get('roi')) if economics.get('roi') not in (None, '') else '暂时无法计算'), '', '## 怎么判断这笔支出是否划算', '']
    if not economics.get('outcome_source_present'):
        lines.append('- 本期未接入任务结果，不能把费用与业务成效关联起来。')
    elif economics.get('roi') not in (None, ''):
        lines.append('- 当前投资回报按已登记的任务价值计算，只反映本期账本，不证明新增收益由该工具造成。')
    else:
        lines.append('- 任务价值或成本口径仍不完整，当前不能判断这笔支出是否划算；缺失不按 0 处理。')
    groups = report.get('open_item_groups') or []
    if groups:
        lines.extend(['', '## 需要先处理什么', ''])
        for group in groups[:3]:
            (cause, action) = _business_group_view(group)
            lines.append('- %s：影响 %d 条；%s' % (cause, group.get('count', 0), action))
    lines.append('')
    return lines

def _priority_summary(report: Dict[str, Any]) -> str:
    priority = _open_item_priority(report)
    unresolved = priority['items']
    if not unresolved:
        return '> 优先处置：无未决项'
    causes = [_business_group_view(group)[0] for group in report.get('open_item_groups') or []]
    if not causes:
        causes = list(dict.fromkeys((_OPEN_ITEM_ROOT_CAUSES.get(_text(item.get('kind')), _text(item.get('kind')) or '待处理差异') for item in unresolved)))
    difference = _display(report['amounts'].get('open_difference'))
    currency = report['scope'].get('currency') or '币种未明'
    exposure = ''
    if priority['deduped'] is not None:
        exposure = '；去重后敞口 %s %s（毛额 %s，%d 行）' % (priority['deduped'], priority['currency'] or '币种未明', priority['gross'], priority['lines'])
        if priority['unknown_currency']:
            exposure += '；另有 %d 项币种不同/未知，未计入' % priority['unknown_currency']
    return '> 优先处置：%d 项未决；未解释差额 %s %s；主要原因：%s%s' % (len(unresolved), difference, currency, '；'.join(causes[:3]) or '待确认', exposure)

def _signoff_summary(report: Dict[str, Any]) -> str:
    signoff = report.get('signoff') or {}
    if _text(signoff.get('state')) in ('', 'not_signed'):
        return ''
    return '- 签核状态：%s；签核版本：%s；签核人：%s' % (signoff.get('state'), signoff.get('revision_id') or report.get('revision_id') or 'r1', signoff.get('reviewer') or '—')

def _report_markdown(report: Dict[str, Any]) -> str:
    amounts = report['amounts']
    authority = report.get('acceptance_authority') or {}
    lines = ['# 买方可签核月结报告 · %s' % report['job_id'], '', '> 实际验收方：%s' % _business_authority(authority), '> 本报告用于买方复核，不是付款授权；是否结算、调整或续约由买方负责人决定。', *_business_report_main(report), _priority_summary(report), '', '## 附录：核验与逐行明细', '', '## 一、核验范围', '', '- 买方：%s' % (report['scope']['buyer'] or '—'), '- 供应商：%s' % report['scope']['vendor'], '- 账户：%s' % report['scope']['account'], '- 账期：%s → %s（半开区间 [from, to)，%s）' % (report['scope']['period']['start'], report['scope']['period']['end'], report['scope']['period']['timezone']), '- 币种：%s' % report['scope']['currency'], '', '## 二、五个核心金额（口径独立，不可简单相加）', '', '| 项目 | 金额 | 说明 |', '|---|---:|---|', '| 供应商账单总额 | %s | 账单行互斥分类后的合计 |' % _display(amounts['invoice_total']), '| 按已批准规则重新计价 | %s | 独立重算，不是跨源对账 |' % _display(amounts['rule_repriced_subtotal']), '| 来自独立来源的可归属金额 | %s | 账单与用量共同支持的金额 |' % _display(amounts['distinct_source_reconciled']), '| 已解释调整项 | %s | 已应用的 tax/credit/discount |' % _display(amounts['known_adjustments']), '| 未解释差额 | %s | 账单总额 − 共同支持金额 − 已解释调整 |' % _display(amounts['open_difference']), '', '> %s' % amounts['amount_basis_note'], '', '## 三、完成轴与证据裁决（两个维度，不互相覆盖）', '', '| 完成轴 | 状态 |', '|---|---|']
    for axis in AXES:
        lines.append('| %s（%s） | %s |' % (axis, AXIS_LABELS_ZH.get(axis, ''), report[axis]))
    lines.extend(['', '| 裁决 | 状态 | 行数 | 限制 |', '|---|---|---:|---|'])
    for name in VERDICT_NAMES:
        verdict = report['verdicts'][name]
        label = VERDICT_LABELS_ZH.get(name)
        display = '%s（%s）' % (name, label) if label else name
        lines.append('| %s | %s | %d | %s |' % (display, verdict['status'], len(verdict['rows']), '；'.join(verdict['limitations'])))
    lines.extend(['', '## 四、覆盖（记录口径与金额口径分开）', '', '- 记录覆盖：%s/%s（%s）' % (report['coverage']['record']['numerator'], report['coverage']['record']['denominator'], report['coverage']['record']['ratio']), '- 金额覆盖：%s/%s（%s，%s）' % (_display(report['coverage']['amount']['numerator']), _display(report['coverage']['amount']['denominator']), _display(report['coverage']['amount']['ratio']), report['coverage']['amount']['status']), '- 总额口径：gross %s / net %s' % (_display(report['coverage']['gross_net']['gross_invoice_total']), _display(report['coverage']['gross_net']['net_invoice_total'])), '', '## 五、逐行差异', '', '| 行 | 账单金额 | 共同支持 | 未解释 | 分类 | 裁决依据 |', '|---|---:|---:|---:|---|---|'])
    for line in report['line_reconciliation']:
        lines.append('| %s | %s | %s | %s | %s | %s |' % (line['line_ref'], line['amount'], line['matched_amount'], line['residual_amount'], line['classification'], line['basis']))
    lines.extend(['', '## 六、处理清单', ''])
    action_summary = report.get('difference_actions') or {}
    lines.append('- 已登记处置：%d；显式解决：%d；仍未解决：%d' % (action_summary.get('total', 0), len(action_summary.get('resolved_item_refs') or []), len(action_summary.get('unresolved_item_refs') or [])))
    lines.append('- 处置记录不是供应商回执核验，也不是付款授权；只有显式 resolved 才关闭该项。')
    lines.append('')
    if report.get('open_item_groups'):
        lines.append('**根因分组（同一原因只处理一次）**')
        lines.append('')
        lines.append('| 根因 | 影响条数 | 代表样例 | 处理动作 |')
        lines.append('|---|---:|---|---|')
        for group in report['open_item_groups']:
            lines.append('| %s | %d | %s | %s |' % (group['root_cause'], group['count'], '、'.join((str(sample) for sample in group['samples'])), group['action']))
        lines.append('')
        lines.append('**逐条明细**')
        lines.append('')
    if report['open_items']:
        lines.append('| ID | 类型 | 状态 | 最新处置 | 来源凭据 | 行 | 金额 | 责任方 |')
        lines.append('|---|---|---|---|---|---|---:|---|')
        for item in report['open_items']:
            latest = item.get('difference_action') or {}
            lines.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (item['id'], item['kind'], item['state'], latest.get('action') or '—', latest.get('source_ref') or '—', item['line_ref'] or '—', item['amount'] or '—', item['owner']))
    else:
        lines.append('（无 open items）')
    layers = report.get('amount_layers') or {}
    lines.extend(['', '## 七、Task Economics', ''])
    if _needs_money_layers(report) and layers:
        lines.extend(['- 状态：%s' % report['task_economics']['status'], '- 已确认金额：%s' % layers['confirmed']['text'], '- 未归属金额：%s' % layers['unattributed']['text'], '- 缺失记录：%s' % layers['missing_records']['text'], '- 无法计算：%s' % layers['not_computable']['text'], '- 需要补充：%s' % layers['needed_inputs']['text']])
    else:
        lines.extend(['- 状态：%s' % report['task_economics']['status'], '- fully loaded cost：%s' % _display(report['task_economics']['fully_loaded_cost']), '- cost per verified success：%s' % _display(report['task_economics']['cost_per_verified_success']), '- ROI：%s' % _display(report['task_economics']['roi'])])
    tasks = report['task_economics'].get('tasks') or []
    if tasks:
        lines.extend(['', '**按任务归集（成本与结果分别列示，不等于付款授权）**', '', '| Task | 直接成本 | 分摊成本 | 完全成本 | 已验证成功 | 已验证价值 |', '|---|---:|---:|---:|---|---:|'])
        for task in tasks:
            success = task.get('verified_success')
            lines.append('| %s | %s | %s | %s | %s | %s |' % (task.get('task_id'), _display(task.get('direct_cost')), _display(task.get('allocated_cost')), _display(task.get('fully_loaded_cost')), '未知' if success is None else success, _display(task.get('verified_value'))))
    lines.extend(['', '## 八、审核区', '', '- 审阅状态：%s' % report['review']['state'], _signoff_summary(report), '- 说明：审阅状态只表示复核进度，不等于签核；已签核也不等于所有差异已解决。', '- 复核人：%s（%s）' % (report['review']['by'] or '—', report['review']['at'] or '—'), '- 批准范围：%s' % (report['review']['approved_scope'] or '—'), '- 保留意见：%s' % ('；'.join(report['review']['reservations']) or '—'), '- 下次复核：%s' % (report['review']['next_review'] or '—'), '- 未闭合项：%d；付款授权：%s' % (len(report['review']['unresolved_items']), report['review']['payment_authorization']), '', '## 九、重放元数据与限制', '', '- 输入快照指纹：`%s`' % report['replay']['canonical_fingerprint'], '- 规则表 hash：`%s`' % report['replay']['rule_map_sha256'], '- 代码版本：`%s`' % report['replay']['code_version'], '- 输出快照指纹：%s' % ('`%s`' % report['replay']['output_snapshot_fingerprint'] if report['replay']['output_snapshot_fingerprint'] else '未生成（calculate 未写入输出快照）'), ''])
    lines.extend(('- %s' % item for item in report['limitations']))
    lines.append('')
    return '\n'.join(lines)
