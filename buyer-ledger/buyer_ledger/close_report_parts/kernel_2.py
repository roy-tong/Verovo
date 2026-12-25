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

def _collect_findings(lines: List[Dict[str, Any]], outcome: Dict[str, Any]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    def add(line: Dict[str, Any], kind: str, detail: str, amount: Optional[Decimal], candidates: List[str], next_evidence: str, owner: str) -> None:
        if any((item['line_ref'] == line['line_ref'] and item['kind'] == kind for item in findings)):
            return
        findings.append(_finding(line['line_ref'], kind, detail, amount=amount, candidate_causes=candidates, next_evidence=next_evidence, owner=owner, evidence_refs=[ref for ref in (line.get('source_ref'), line.get('usage_source_ref')) if ref]))
    for line in lines:
        amount = _dec(line.get('amount'), 'line amount')
        if line.get('currency_incomplete'):
            add(line, 'currency_unknown', 'the invoice line has no known period currency; it is excluded from USD totals instead of being assumed to be USD', amount, ['unexplained'], 'currency evidence for the invoice line', 'finance')
            line['state'] = 'unresolved'
            continue
        if amount is None:
            add(line, 'missing_invoice_amount', 'the invoice line has no amount; invoice total and open difference remain unknown, never zero', None, ['unexplained'], 'invoice line amount with source evidence', 'finance')
            line['state'] = 'unresolved'
            continue
        if not line['included_in_invoice_total']:
            add(line, 'credit_or_refund_not_applied', 'credit/refund is issued or pending and is excluded from invoice total; it is open exposure, not a realized saving', amount, ['credit_or_commitment'], 'credit application record + period revision', 'finance')
            line['state'] = 'unresolved'
            continue
        if line.get('adjustment_sign_mismatch'):
            add(line, 'adjustment_sign_mismatch', 'the adjustment sign contradicts its type; it stays in the residual bucket instead of becoming a known adjustment', amount, ['unexplained'], 'signed credit/tax line with source evidence', 'finance')
        if line['classification'] == 'explained_adjustment':
            continue
        invoice_status = line.get('invoice_reconciled')
        rule_status = line.get('recalculation_status')
        if invoice_status == 'UNPROVABLE':
            add(line, 'invoice_reconciled_unprovable', 'no distinct second ledger record; invoice reconciliation stays UNPROVABLE even if rule repricing is possible', amount, ['unexplained'], 'independent usage/cost export for the same charge', 'finance')
        elif invoice_status == 'FAIL':
            add(line, 'invoice_reconciled_fail', 'the distinct ledger records disagree; neither amount is selected as truth', _dec(line.get('residual_amount'), 'residual') or amount, ['usage_mismatch', 'price_rule_mismatch'], 'line-level bill/usage source evidence', 'finance')
        if rule_status == 'difference' or line.get('rule_difference') not in (None, '', '0', '0.00'):
            add(line, 'rule_repriced_fail', 'the bill or usage amount differs from the approved rule recalculation; the difference is retained, not reclassified as a vendor error', _dec(line.get('rule_difference'), 'rule difference'), ['price_rule_mismatch', 'rounding_or_precision'], 'approved contract price, unit and precision evidence', 'procurement')
        elif rule_status == 'unknown':
            add(line, 'rule_repriced_unknown', 'the approved rule could not decide this line', None, ['unexplained'], 'applicable price rule and measured quantity', 'procurement')
        if line.get('adjustment_type') and line.get('adjustment_type') not in ADJUSTMENT_TYPES:
            add(line, 'unsupported_adjustment_type', 'adjustment type %r is not supported; it stays in the residual bucket' % line.get('adjustment_type'), amount, ['unexplained'], 'explicit tax/credit/refund line classification', 'finance')
    return findings

def _open_items(lines: List[Dict[str, Any]], findings: List[Dict[str, Any]], outcome: Dict[str, Any], manifest: Dict[str, Any], draft: Optional[Dict[str, Any]]=None) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen = set()

    def add(kind: str, detail: str, *, line_ref: str='', amount: Any=None, currency: Any=None, owner: str='finance', candidates: Optional[List[str]]=None, next_evidence: str='', state: str='unresolved', evidence_refs: Optional[List[str]]=None, finding_id: Optional[str]=None) -> None:
        key = (kind, line_ref)
        if key in seen:
            return
        seen.add(key)
        items.append({'id': 'D-%d' % (len(items) + 1), 'kind': kind, 'detail': detail, 'line_ref': line_ref or None, 'amount': _money(_dec(amount, 'open item amount')) if amount not in (None, '') else None, 'currency': _text(currency) or None, 'state': state, 'candidate_causes': candidates or [], 'confirmed_cause': None, 'owner': owner, 'next_evidence': next_evidence, 'evidence_refs': evidence_refs or [], 'finding_id': finding_id})
    if not lines:
        add('missing_invoice_lines', 'no invoice/bill line is available; invoice_total, matched postings and the open difference remain unknown rather than zero', owner='finance', next_evidence='invoice or bill export for this period')
    for row in ((draft or {}).get('validation') or {}).get('period_outliers', []):
        if not isinstance(row, dict):
            continue
        row_id = _text(row.get('id')) or 'outlier'
        add('period_outlier', 'charge %s is outside the half-open period and was excluded from invoice_total: %s' % (row_id, _text(row.get('reason'))), line_ref='period:%s' % row_id, amount=row.get('amount'), currency=row.get('currency'), owner='finance', next_evidence='move the row to the correct period or correct its service date; do not book it in this period', evidence_refs=[_text(row.get('source'))])
    for finding in findings:
        add(finding['kind'], finding['detail'], line_ref=finding['line_ref'], amount=finding['impact_amount'], owner=finding['owner'], candidates=finding['candidate_causes'], next_evidence=finding['next_evidence'], evidence_refs=finding['evidence_refs'], finding_id=finding['id'])
    for item in outcome.get('case', {}).get('open_items', []):
        if not isinstance(item, dict):
            continue
        if _text(item.get('status')) in ('resolved', 'closed'):
            continue
        add(_text(item.get('kind')) or 'open_item', _text(item.get('detail')) or 'open item', line_ref=_text(item.get('source')) or '', amount=item.get('amount'), owner='finance', next_evidence='review the named source and record the resolution', state='unresolved')
    economics = outcome.get('economics') or {}
    decisive_failure_tasks = {_text(row.get('task_id')) for row in economics.get('outcomes', []) if isinstance(row, dict) and row.get('verified') is True and (_text(row.get('status')).lower() in ('failure', 'failed', 'rejected', 'cancelled'))}
    for item in economics.get('findings', []):
        if not isinstance(item, dict):
            continue
        code = _text(item.get('code')) or 'economics_finding'
        task_id = _text(item.get('task_id'))
        if code == 'unverified_outcome' and task_id and (task_id in decisive_failure_tasks):
            continue
        add(code, _text(item.get('message')) or 'economics finding', line_ref=task_id or _text(item.get('id')) or '', amount=item.get('amount'), owner='operations', next_evidence='task/run/outcome evidence', state='unresolved')
    for item in economics.get('unallocated', []):
        if not isinstance(item, dict):
            continue
        add(_text(item.get('kind')) or 'unallocated', _text(item.get('reason')) or 'unallocated cost', line_ref=_text(item.get('id')) or '', amount=item.get('amount'), currency=item.get('currency'), owner='operations', next_evidence='task mapping or approved allocation driver', state='unresolved')
    for document in manifest.get('documents') or []:
        if not isinstance(document, dict):
            continue
        if document.get('review_status') == 'reviewed' and document.get('booking_status') == 'booked':
            continue
        add('invoice_draft', 'invoice/OCR document is unreviewed and unbooked: %s' % _text(document.get('path')), state='unresolved', owner='finance', next_evidence='human review of the invoice document', evidence_refs=[_text(document.get('document_ref'))])
    domains = _source_domains(manifest)
    if not any((domain == 'buyer' for domain in domains.values())):
        add('buyer_verified_unprovable', 'all ledger sources are vendor-controlled; amount agreement is not buyer-independent verification', state='unresolved', owner='finance', next_evidence='buyer-controlled usage or cost record')
    return items

def _open_item_source(item: Dict[str, Any]) -> str:
    refs = [item.get('line_ref')] + list(item.get('evidence_refs') or [])
    for ref in refs:
        text = _text(ref)
        if not text or text.startswith(('period:', 'charge:')):
            continue
        if '#' in text:
            return text.split('#', 1)[0]
        if text.endswith(('.csv', '.jsonl', '.json')):
            return text
    return 'general'

def _group_open_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group identical causes so a 20-row gap is one request, not 20.

    The detail list keeps every item; the group only names the shared root
    cause, the affected count, two representative item ids and one action.
    """
    groups: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for item in items:
        kind = _text(item.get('kind')) or 'open_item'
        source = _open_item_source(item)
        missing_field = _OPEN_ITEM_MISSING_FIELDS.get(kind, '')
        key = (kind, source, missing_field)
        group = groups.get(key)
        if group is None:
            group = {'root_cause': _OPEN_ITEM_ROOT_CAUSES.get(kind, kind), 'kind': kind, 'source': source, 'missing_field': missing_field or None, 'count': 0, 'samples': [], 'action': _text(item.get('next_evidence')) or '人工复核'}
            groups[key] = group
        group['count'] += 1
        if len(group['samples']) < 2:
            group['samples'].append(item.get('id'))
    return list(groups.values())
