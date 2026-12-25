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

def _calculation_projection(outcome: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical, timestamp-free projection used for the replay fingerprint."""

    def trim_conclusions(name: str) -> List[Dict[str, Any]]:
        rows = []
        for row in (outcome.get('evidence_conclusions') or {}).get(name, []):
            rows.append({'id': row.get('id'), 'status': row.get('status'), 'recalculation_status': row.get('recalculation_status'), 'basis': row.get('basis'), 'reason': row.get('reason'), 'independence': row.get('independence'), 'control_domain': row.get('control_domain')})
        return rows
    intake = outcome.get('intake_report') or {}
    case = outcome.get('case') or {}
    economics = outcome.get('economics')
    return {'axes': {axis: outcome.get(axis) for axis in AXES}, 'verdicts': {name: trim_conclusions(name) for name in VERDICT_NAMES}, 'intake': {'reconciliation': intake.get('reconciliation'), 'reconciliation_rows': intake.get('reconciliation_rows'), 'counts': intake.get('counts'), 'duplicates': intake.get('duplicates'), 'charge_amount_mismatches': intake.get('charge_amount_mismatches'), 'financial_status': intake.get('financial_status'), 'open_items': intake.get('open_items')}, 'case': {'tasks': case.get('tasks'), 'usage': case.get('usage'), 'cost_items': case.get('cost_items'), 'outcomes': case.get('outcomes'), 'open_items': case.get('open_items'), 'financial_status': case.get('financial_status')}, 'economics': None if economics is None else {'totals': economics.get('totals'), 'findings': economics.get('findings'), 'unallocated': economics.get('unallocated'), 'allocation_coverage': economics.get('allocation_coverage'), 'coverage': economics.get('coverage')}}

def calculate(case_dir: Path) -> Dict[str, Any]:
    """Run the existing canonical chain and persist a replayable calculation."""
    case_dir = Path(case_dir)
    _ensure_unsigned(case_dir)
    job = load_period_job(case_dir / 'period-job.json')
    confirmed = case_dir / 'intake' / 'mapping-confirmed.json'
    if not confirmed.is_file():
        raise CloseError('REVIEW_REQUIRED', 'the field mapping is not confirmed; nothing can be calculated')
    canonical = _canonical_dir(case_dir)
    manifest = _read_json(canonical / 'manifest.json', 'canonical/manifest.json')
    _verify_job_against_manifest(job, manifest)
    mapping_hash = _sha_file(confirmed)
    declared_mapping_hash = _text(manifest.get('mapping_confirmed_sha256'))
    if declared_mapping_hash and declared_mapping_hash != mapping_hash:
        raise CloseError('STALE_SOURCE', 'mapping-confirmed.json changed after the canonical bundle was generated; re-ingest and re-confirm before reporting')
    snapshot = _canonical_snapshot(case_dir)
    (rule_map, rule_hash) = _read_rule_map(canonical)
    canonical_finance = _load_canonical_finance()
    try:
        outcome = canonical_finance.run(canonical)
    except ValueError as exc:
        if not manifest.get('sources') and manifest.get('documents'):
            outcome = _blocked_outcome(job, manifest)
        else:
            raise CloseError('INPUT_REQUIRED', 'canonical calculation failed: %s' % exc) from exc
    calculation = {'schema': CALCULATION_SCHEMA, 'job_id': job['job_id'], 'calculated_at': _now_iso(), 'canonical_snapshot': snapshot, 'rule_map_hash': rule_hash, 'input_hashes': _input_hashes(case_dir), 'rule_versions': _rule_versions(rule_map), 'code_version': CODE_VERSION, 'algorithm_versions': dict(ALGORITHM_VERSIONS), 'statuses': {axis: outcome.get(axis) for axis in AXES}, 'calculation_fingerprint': _fingerprint(_calculation_projection(outcome)), 'outcome': outcome}
    _write_json(case_dir / 'calculation.json', calculation)
    return calculation

def load_calculation(case_dir: Path) -> Dict[str, Any]:
    return _read_json(Path(case_dir) / 'calculation.json', 'calculation.json')

def _manifest_sources(manifest: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    sources = manifest.get('sources') or {}
    return sources if isinstance(sources, dict) else {}

def _source_domains(manifest: Dict[str, Any]) -> Dict[str, str]:
    domains: Dict[str, str] = {}
    for (role, entries) in _manifest_sources(manifest).items():
        for entry in entries:
            if isinstance(entry, dict) and _text(entry.get('control_domain')):
                domains[role] = _text(entry.get('control_domain'))
    return domains

def _aggregate_status(rows: Iterable[Dict[str, Any]]) -> str:
    statuses = [_text(row.get('status')) for row in rows]
    if not statuses:
        return 'not_applicable'
    if 'FAIL' in statuses:
        return 'FAIL'
    if 'UNKNOWN' in statuses:
        return 'UNKNOWN'
    if 'UNPROVABLE' in statuses:
        return 'UNPROVABLE'
    if all((status == 'PASS' for status in statuses)):
        return 'PASS'
    return 'UNKNOWN'

def _verdict(name: str, conclusions: Dict[str, List[Dict[str, Any]]], *, evidence_map: Dict[str, str]=None, limitations: List[str]=None) -> Dict[str, Any]:
    rows = []
    for row in conclusions.get(name, []):
        item = {'id': row.get('id'), 'status': row.get('status'), 'recalculation_status': row.get('recalculation_status'), 'basis': row.get('basis'), 'reason': row.get('reason'), 'source_ref': row.get('source_ref'), 'control_domain': row.get('control_domain'), 'independence': row.get('independence'), 'rule_id': (row.get('rule_ref') or {}).get('rule_id') if isinstance(row.get('rule_ref'), dict) else row.get('rule_id'), 'rule_version': (row.get('rule_ref') or {}).get('version') if isinstance(row.get('rule_ref'), dict) else row.get('rule_version')}
        if name == 'Delivery Accepted':
            item['task_id'] = (evidence_map or {}).get(_text(row.get('source_ref')), None)
        rows.append(item)
    counts: Dict[str, int] = {}
    for row in rows:
        status = _text(row.get('status'))
        counts[status] = counts.get(status, 0) + 1
    return {'verdict': name, 'status': _aggregate_status(rows), 'counts': counts, 'rows': rows, 'limitations': limitations or []}

def _line_basis(raw: Dict[str, Any], row: Dict[str, Any], rule_ref: Optional[Dict[str, Any]]) -> str:
    parts = ['invoice line']
    if row.get('usage_source_ref'):
        parts.append('distinct usage source %s' % row['usage_source_ref'])
    if rule_ref:
        parts.append('approved rule %s@%s' % (_text(rule_ref.get('rule_id')), _text(rule_ref.get('version'))))
    return '; '.join(parts)

def _conclusion_status(conclusions: Dict[str, List[Dict[str, Any]]], name: str, charge_id: str) -> Optional[str]:
    for row in conclusions.get(name, []):
        if _text(row.get('id')) == charge_id:
            return _text(row.get('status')) or None
    return None

def _finding(line_ref: str, kind: str, detail: str, *, amount: Optional[Decimal], candidate_causes: List[str], next_evidence: str, owner: str, evidence_refs: List[str], state: str='unresolved') -> Dict[str, Any]:
    return {'line_ref': line_ref, 'kind': kind, 'detail': detail, 'impact_amount': _money(amount), 'impact_currency': None, 'candidate_causes': candidate_causes, 'confirmed_cause': None, 'qualification': 'unresolved', 'state': state, 'owner': owner, 'next_evidence': next_evidence, 'evidence_refs': evidence_refs}

def _source_evidence_index(manifest: Dict[str, Any], canonical: Path, rule_map: Dict[str, Any], lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    sources = []
    for (role, entries) in _manifest_sources(manifest).items():
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            source_path = canonical / _text(entry.get('path'))
            sources.append({'role': role, 'path': _text(entry.get('path')), 'sha256': _sha_file(source_path) if source_path.is_file() else None, 'rule_id': entry.get('rule_id'), 'rule_version': entry.get('rule_version'), 'control_domain': entry.get('control_domain'), 'independence': entry.get('independence')})
    rules = []
    for rule in rule_map.get('rules', []):
        if not isinstance(rule, dict):
            continue
        rules.append({'rule_id': rule.get('rule_id'), 'kind': rule.get('kind'), 'version': rule.get('version'), 'method': rule.get('method'), 'unit_price': rule.get('unit_price'), 'currency': rule.get('currency'), 'unit': rule.get('unit'), 'valid_from': rule.get('valid_from'), 'valid_to': rule.get('valid_to'), 'confirmed_by': rule.get('confirmed_by'), 'confirmed_at': rule.get('confirmed_at'), 'source_ref': rule.get('source_ref')})
    documents = []
    for document in manifest.get('documents') or []:
        if isinstance(document, dict):
            documents.append({'path': document.get('path'), 'sha256': document.get('sha256'), 'document_ref': document.get('document_ref'), 'review_status': document.get('review_status'), 'booking_status': document.get('booking_status')})
    return {'schema': EVIDENCE_SCHEMA, 'sources': sources, 'rule_map': {'rules': rules}, 'lines': [{key: line.get(key) for key in ('line_ref', 'charge_id', 'source_ref', 'usage_source_ref', 'quantity', 'unit_price', 'rule_id', 'rule_version', 'basis', 'finding_ids')} for line in lines], 'documents': documents, 'boundary': 'Evidence index is a local index of observed inputs and approved rules; it is not a cryptographic proof of supplier data.'}

def _line_reconciliation(outcome: Dict[str, Any], bills: Dict[str, Dict[str, Any]], conclusions: Dict[str, List[Dict[str, Any]]], findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    report_currency = _text((outcome.get('case') or {}).get('currency')).upper()
    for row in outcome['intake_report'].get('reconciliation_rows', []):
        charge_id = _text(row.get('charge_id'))
        raw = bills.get(charge_id, {})
        amount = _dec(row.get('bill_amount') or raw.get('amount'), 'bill %s amount' % charge_id)
        usage_amount = _dec(row.get('usage_amount'), 'usage amount for %s' % charge_id)
        (adjustment_type, adjustment_state) = _adjustment(raw)
        recalc = row.get('recalculation') or {}
        bill_recalc = recalc.get('bill') or {}
        rule_ref = bill_recalc.get('rule_ref') or {}
        expected = _dec(bill_recalc.get('expected_amount'), 'expected amount for %s' % charge_id)
        rule_difference = _dec(bill_recalc.get('difference'), 'rule difference for %s' % charge_id) if bill_recalc else None
        included = True
        matched = Decimal('0')
        adjustment = Decimal('0')
        sign_mismatch = False
        line_currency = _text(row.get('bill_currency') or raw.get('currency')).upper() or None
        if adjustment_type in ('credit', 'refund') and adjustment_state not in APPLIED_STATES:
            classification = 'excluded_pending_adjustment'
            included = False
        elif adjustment_type in ADJUSTMENT_TYPES and adjustment_state in APPLIED_STATES:
            sign_mismatch = bool(amount is not None and (adjustment_type in ('credit', 'refund') and amount > 0 or (adjustment_type in ('tax', 'discount') and amount < 0)))
            if sign_mismatch:
                classification = 'residual'
            else:
                classification = 'explained_adjustment'
                adjustment = amount or Decimal('0')
        elif adjustment_type and adjustment_type not in ADJUSTMENT_TYPES:
            classification = 'residual'
        else:
            if amount is not None and usage_amount is not None and _text(row.get('usage_id')):
                if amount >= 0 and usage_amount >= 0:
                    matched = min(amount, usage_amount)
            classification = 'matched_posting' if amount is not None and matched == amount and (amount != 0) else 'residual'
        currency_incomplete = bool(included and (not line_currency or line_currency != report_currency))
        if currency_incomplete:
            classification = 'excluded_currency_unknown'
            included = False
        residual = amount - matched - adjustment if included and amount is not None else Decimal('0') if not included else None
        line_ref = _text(row.get('source_ref')) or 'charge:%s' % charge_id
        line_findings = [finding['id'] for finding in findings if finding['line_ref'] == line_ref]
        rows.append({'line_ref': line_ref, 'charge_id': charge_id, 'source_ref': row.get('source_ref'), 'usage_id': row.get('usage_id'), 'usage_source_ref': row.get('usage_source_ref'), 'amount': _money(amount), 'currency': line_currency, 'currency_incomplete': currency_incomplete, 'quantity': _text(row.get('quantity')) or _text(raw.get('quantity')) or None, 'unit_price': _text(row.get('unit_price')) or _text(raw.get('unit_price')) or None, 'classification': classification, 'included_in_invoice_total': included, 'matched_amount': _money(matched), 'adjustment_amount': _money(adjustment), 'residual_amount': _money(residual), 'source_difference': _money(amount - matched if amount is not None else None), 'expected_amount': _money(expected), 'rule_difference': _money(rule_difference), 'difference': _money(rule_difference if rule_difference is not None else amount - matched if amount is not None else None), 'recalculation_status': row.get('recalculation_status'), 'invoice_reconciled': _conclusion_status(conclusions, 'Invoice Reconciled', charge_id), 'vendor_reconciled': _conclusion_status(conclusions, 'Vendor Reconciled', charge_id), 'buyer_verified': _conclusion_status(conclusions, 'Buyer Verified', charge_id), 'rule_id': _text(rule_ref.get('rule_id')) or _text(raw.get('rate_rule')) or None, 'rule_version': _text(rule_ref.get('version')) or None, 'adjustment_type': adjustment_type or None, 'adjustment_state': adjustment_state or None, 'adjustment_sign_mismatch': sign_mismatch, 'state': 'unresolved' if amount is None or not included or sign_mismatch or (_conclusion_status(conclusions, 'Invoice Reconciled', charge_id) == 'UNPROVABLE') or (_text(row.get('recalculation_status')) == 'unknown') else 'matched' if classification == 'matched_posting' else 'adjustment' if classification == 'explained_adjustment' else 'difference', 'basis': _line_basis(raw, row, rule_ref), 'finding_ids': line_findings})
    return rows
