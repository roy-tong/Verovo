"""V-03 buyer-close report: replayable month-end report over the V-02 bundle.

This module is a projection/orchestrator over the existing canonical chain
(``verovo_healthcheck.canonical_finance`` -> ``period_intake`` /
``task_economics``).  It deliberately does not implement a second financial
engine:

    canonical/  --calculate-->  calculation.json
                --report---->  report.json / report.md / line-reconciliation.csv
                               review-queue.csv / evidence-index.json / manifest.json
                --review---->  review.json (named reviewer, scope, reservations)

Every amount is a Decimal string.  The report keeps the four completion axes
(``finance_status`` / ``verification_status`` / ``delivery_status`` /
``economics_status``) separate from the PASS/FAIL/UNKNOWN/UNPROVABLE evidence
verdicts.  Line classification is mutually exclusive, so one charge can be
referenced by several findings without being counted twice.  Credits, tax and
refunds are never reported as realized savings.
"""
from __future__ import annotations
from dataclasses import MISSING as _LAZY_DEFAULT

import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import __version__
from .close import CloseError, load_period_job

REPORT_SCHEMA = "verovo.buyer-close-report/1"
CALCULATION_SCHEMA = "verovo.close-calculation/1"
REVIEW_SCHEMA = "verovo.close-review/1"
REPORT_MANIFEST_SCHEMA = "verovo.close-report-manifest/1"
EVIDENCE_SCHEMA = "verovo.close-evidence-index/1"
CODE_VERSION = "buyer-ledger/%s close-report/1" % __version__
ALGORITHM_VERSIONS = {
    "canonical_finance": "1.0",
    "period_intake": "1.0",
    "task_economics": "1.0",
}
AXES = ("finance_status", "verification_status", "delivery_status",
        "economics_status")
VERDICT_NAMES = ("Rule Repriced", "Invoice Reconciled", "Vendor Reconciled",
                 "Buyer Verified", "Delivery Accepted")
AXIS_LABELS_ZH = {
    "finance_status": "财务",
    "verification_status": "验证",
    "delivery_status": "交付",
    "economics_status": "经济",
}
VERDICT_LABELS_ZH = {
    "Rule Repriced": "规则重算",
    "Invoice Reconciled": "发票对账",
    "Vendor Reconciled": "供应商对账",
    "Buyer Verified": "买方独立核验",
    "Delivery Accepted": "交付验收",
}
ADJUSTMENT_TYPES = ("tax", "credit", "refund", "discount")
APPLIED_STATES = {"applied", "posted", "realized"}
PENDING_STATES = {"issued", "pending", "unapplied", "void", "unknown", ""}
UNRESOLVED_STATES = {"unresolved", "open", "pending", "needs_input",
                     "needs_review"}


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# calculation
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# report projection
# ---------------------------------------------------------------------------


_OPEN_ITEM_ROOT_CAUSES = {
    "missing_invoice_lines": "账单行缺失",
    "missing_charge_id": "账单行缺少 charge_id",
    "missing_invoice_amount": "账单行缺少金额",
    "currency_unknown": "账单行币种未知",
    "period_outlier": "行落在账期之外",
    "credit_or_refund_not_applied": "信用/退款未实际应用",
    "invoice_reconciled_unprovable": "缺少第二来源，无法跨源对账",
    "invoice_reconciled_fail": "两个来源的金额不一致",
    "rule_repriced_fail": "与合同规则重算不一致",
    "rule_repriced_unknown": "规则无法判定该行",
    "adjustment_sign_mismatch": "调整项符号与其类型矛盾",
    "unsupported_adjustment_type": "不支持的调整类型",
    "invoice_draft": "发票/OCR 文档未审阅",
    "buyer_verified_unprovable": "缺少买方控制的来源",
    "unverified_outcome": "任务结果未验证",
}

_OPEN_ITEM_MISSING_FIELDS = {
    "missing_invoice_lines": "账单行",
    "missing_charge_id": "charge_id",
    "missing_invoice_amount": "金额",
    "currency_unknown": "币种",
    "period_outlier": "服务日期与账期",
    "credit_or_refund_not_applied": "信用应用记录",
    "invoice_reconciled_unprovable": "独立用量或成本来源",
    "invoice_reconciled_fail": "一致的行金额",
    "rule_repriced_fail": "合同价格与数量证据",
    "rule_repriced_unknown": "适用价格规则",
    "adjustment_sign_mismatch": "带符号的调整凭据",
    "unsupported_adjustment_type": "调整类型分类",
    "invoice_draft": "人工审阅结果",
    "buyer_verified_unprovable": "买方控制的用量或成本记录",
    "unverified_outcome": "任务/运行/结果证据",
}


_BUSINESS_ROOT_CAUSES = {
    "charge_amount_mismatch": "账单金额与来源记录不一致",
    "usage": "费用尚未归集到具体任务",
    "unverified_value": "任务价值尚未核验",
}

_BUSINESS_ACTIONS = {
    "missing_invoice_lines": "由财务补齐账单行",
    "missing_charge_id": "由财务补齐账单行标识",
    "missing_invoice_amount": "由财务补齐账单金额",
    "currency_unknown": "由财务确认币种",
    "period_outlier": "由财务核对服务日期与账期",
    "credit_or_refund_not_applied": "由财务核对信用或退款的应用记录",
    "invoice_reconciled_unprovable": "补充独立的用量或成本来源",
    "invoice_reconciled_fail": "核对账单与用量来源，确认差额原因",
    "rule_repriced_fail": "核对合同价格、数量和计算精度",
    "rule_repriced_unknown": "由采购确认适用的价格规则",
    "adjustment_sign_mismatch": "由财务核对调整凭据与金额符号",
    "unsupported_adjustment_type": "由财务确认调整类型",
    "invoice_draft": "由财务完成账单或 OCR 文档审阅",
    "buyer_verified_unprovable": "补充买方控制的用量或成本记录",
    "unverified_outcome": "由运营补齐任务结果证据",
    "unverified_value": "由运营补齐任务价值记录",
    "charge_amount_mismatch": "由财务核对来源金额并登记处理结果",
    "usage": "由运营补齐任务映射或已批准的费用分摊依据",
}

_PART_MODULES = {0: 'buyer_ledger.close_report_parts.core_1', 1: 'buyer_ledger.close_report_parts.core_2', 2: 'buyer_ledger.close_report_parts.core_3', 3: 'buyer_ledger.close_report_parts.kernel_1', 4: 'buyer_ledger.close_report_parts.kernel_2', 5: 'buyer_ledger.close_report_parts.render_1', 6: 'buyer_ledger.close_report_parts.render_2'}
_PART_NAMES = {0: ['_text', '_display', '_now_iso', '_sha_bytes', '_sha_file', '_fingerprint', '_write_json', '_write_text', '_dec', '_money', '_ratio', '_csv_safe', '_read_json', '_canonical_dir', '_canonical_snapshot', '_ensure_unsigned', '_input_hashes', '_verify_job_against_manifest', '_load_canonical_finance', '_read_rule_map', '_rule_versions', '_blocked_outcome', '_read_bills', '_adjustment', '_load_review', '_review_projection'], 1: ['_build_report_body', '_is_persistent', '_confidence_rank'], 2: ['build_report', 'record_review', '_record_review_unlocked'], 3: ['_calculation_projection', 'calculate', 'load_calculation', '_manifest_sources', '_source_domains', '_aggregate_status', '_verdict', '_line_basis', '_conclusion_status', '_finding', '_source_evidence_index', '_line_reconciliation'], 4: ['_collect_findings', '_open_items', '_open_item_source', '_group_open_items'], 5: ['_money_layers', '_needs_money_layers', '_unresolved_items', '_priority_amount', '_open_item_priority', '_business_group_view', '_business_authority', '_business_report_main', '_priority_summary', '_signoff_summary', '_report_markdown'], 6: ['_write_csv']}
_PART_LOADED = set()
import types as _types
import importlib as _importlib

def _rebind_facade_function(value, g):
    if not isinstance(value, _types.FunctionType):
        return value
    bound = _types.FunctionType(value.__code__, g, value.__name__, value.__defaults__, value.__closure__)
    bound.__kwdefaults__ = value.__kwdefaults__
    bound.__annotations__ = dict(getattr(value, '__annotations__', {}))
    bound.__dict__.update(getattr(value, '__dict__', {}))
    return bound

def _load_part(_idx):
    if _idx not in _PART_LOADED:
        _mod = _importlib.import_module(_PART_MODULES[_idx])
        _g = globals()
        for _name in _PART_NAMES[_idx]:
            _value = getattr(_mod, _name, None)
            if _value is not None:
                _value = _rebind_facade_function(_value, _g)
                setattr(_mod, _name, _value)
                _g[_name] = _value
        _PART_LOADED.add(_idx)
    return _idx

def _lazy_export(_idx, _name):
    def _proxy(*args, **kwargs):
        _load_part(_idx)
        return globals()[_name](*args, **kwargs)
    _proxy.__name__ = _name
    _proxy.__qualname__ = _name
    return _proxy

_g = globals()
for _idx, _names in _PART_NAMES.items():
    for _name in _names:
        _g[_name] = _lazy_export(_idx, _name)
del _idx, _names, _name
