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

def _build_report_body(case_dir: Path, calculation: Dict[str, Any], review: Optional[Dict[str, Any]], revision_id: str) -> Dict[str, Any]:
    case_dir = Path(case_dir)
    canonical = _canonical_dir(case_dir)
    job = load_period_job(case_dir / 'period-job.json')
    manifest = _read_json(canonical / 'manifest.json', 'canonical/manifest.json')
    (rule_map, rule_hash) = _read_rule_map(canonical)
    outcome = calculation['outcome']
    conclusions = outcome.get('evidence_conclusions') or {}
    bills = _read_bills(canonical)
    draft_path = case_dir / 'intake' / 'mapping-draft.json'
    draft = _read_json(draft_path, 'intake/mapping-draft.json') if draft_path.is_file() else None
    period_outliers = ((draft or {}).get('validation') or {}).get('period_outliers', [])
    draft_lines = _line_reconciliation(outcome, bills, conclusions, [])
    findings = _collect_findings(draft_lines, outcome)
    for (index, finding) in enumerate(findings, start=1):
        finding['id'] = 'F-%d' % index
    lines = _line_reconciliation(outcome, bills, conclusions, findings)
    included = [line for line in lines if line['included_in_invoice_total']]
    currency_incomplete = any((line.get('currency_incomplete') for line in lines))
    amount_incomplete = any((line['amount'] is None for line in included))
    has_amounts = bool(lines) and (not amount_incomplete) and (not currency_incomplete)
    case_open_kinds = {_text(item.get('kind')) for item in (outcome.get('case') or {}).get('open_items', []) if isinstance(item, dict)}
    missing_charge = 'missing_charge_id' in case_open_kinds
    duplicate_rows = bool((outcome.get('intake_report') or {}).get('duplicates'))
    invoice_notes = []
    if missing_charge:
        invoice_notes.append('invoice row(s) without charge_id were not booked')
    if duplicate_rows:
        invoice_notes.append('duplicate invoice representations were not counted twice')
    if period_outliers:
        invoice_notes.append('out-of-period rows were excluded from the period total')
    if currency_incomplete:
        invoice_notes.append('unknown-currency rows were excluded from the USD total')
    if amount_incomplete:
        invoice_notes.append('invoice rows with no amount leave the total unknown')
    if has_amounts:
        invoice_total = sum((_dec(line['amount'], 'line amount') or Decimal('0') for line in included), Decimal('0'))
        matched_postings = sum((_dec(line['matched_amount'], 'matched amount') or Decimal('0') for line in included), Decimal('0'))
        known_adjustments = sum((_dec(line['adjustment_amount'], 'adjustment amount') or Decimal('0') for line in included), Decimal('0'))
        residual = sum((_dec(line['residual_amount'], 'residual amount') or Decimal('0') for line in included), Decimal('0'))
        if invoice_total != matched_postings + known_adjustments + residual:
            raise CloseError('INTERNAL_ERROR', 'report line buckets do not close: invoice %s != matched %s + adjustments %s + residual %s' % (invoice_total, matched_postings, known_adjustments, residual))
        tax_applied = sum((_dec(line['adjustment_amount'], 'tax') or Decimal('0') for line in included if line.get('adjustment_type') == 'tax'), Decimal('0'))
        credits_applied = sum((_dec(line['adjustment_amount'], 'credit') or Decimal('0') for line in included if line.get('adjustment_type') in ('credit', 'refund', 'discount')), Decimal('0'))
        credits_pending = sum((_dec(line['amount'], 'pending credit') or Decimal('0') for line in lines if line['classification'] == 'excluded_pending_adjustment'), Decimal('0'))
        rule_lines = [line for line in included if line['classification'] != 'explained_adjustment']
        rule_missing = [line for line in rule_lines if line.get('expected_amount') in (None, '')]
        if rule_lines and (not rule_missing):
            rule_repriced = sum((_dec(line['expected_amount'], 'expected') or Decimal('0') for line in rule_lines), Decimal('0'))
            rule_difference = sum((_dec(line['rule_difference'], 'rule difference') or Decimal('0') for line in rule_lines if line.get('rule_difference') not in (None, '')), Decimal('0'))
        else:
            rule_repriced = None
            rule_difference = None
        rule_missing_lines = [line['line_ref'] for line in rule_missing]
        rule_status = 'complete' if rule_lines and (not rule_missing) else 'partial' if rule_missing else 'not_applicable'
        buyer_independent = sum((_dec(line['matched_amount'], 'buyer matched') or Decimal('0') for line in included if line.get('buyer_verified') == 'PASS'), Decimal('0'))
        negative_included = any(((_dec(line['amount'], 'line amount') or Decimal('0')) < 0 for line in included))
    else:
        invoice_total = matched_postings = known_adjustments = residual = None
        tax_applied = credits_applied = credits_pending = None
        rule_repriced = rule_difference = buyer_independent = None
        negative_included = False
        rule_missing_lines = []
        rule_status = 'unknown'
    amount_coverage = None
    coverage_status = 'comparable'
    coverage_reason = None
    if not lines:
        coverage_status = 'not_comparable'
        coverage_reason = 'no invoice/bill line is available; invoice_total and the amount denominator remain unknown, not zero'
    elif not has_amounts:
        coverage_status = 'not_comparable'
        if currency_incomplete:
            coverage_reason = 'one or more invoice lines have no known period currency; the total is unknown, not the sum of the known lines'
        else:
            coverage_reason = 'one or more invoice lines have no amount; the total is unknown, not the sum of the known lines'
    elif invoice_total <= 0 or negative_included:
        coverage_status = 'not_comparable'
        coverage_reason = 'negative credit/tax or a non-positive invoice total makes the net denominator inapplicable; gross/net are shown separately'
    else:
        amount_coverage = _ratio(matched_postings, invoice_total)
        if matched_postings > invoice_total:
            coverage_status = 'not_comparable'
            coverage_reason = 'matched postings exceed the invoice total; the ratio is refused'
            amount_coverage = None
    invoice_lines = [line for line in included if line['classification'] != 'explained_adjustment']
    matched_lines = [line for line in invoice_lines if (_dec(line['matched_amount'], 'matched') or Decimal('0')) > 0]
    gross = sum((_dec(line['amount'], 'line amount') or Decimal('0') for line in included if (_dec(line['amount'], 'line amount') or Decimal('0')) > 0), Decimal('0')) if has_amounts else None
    coverage = {'record': {'numerator': len(matched_lines), 'denominator': len(invoice_lines), 'ratio': _ratio(Decimal(len(matched_lines)), Decimal(len(invoice_lines))) if invoice_lines else None}, 'amount': {'numerator': _money(matched_postings), 'denominator': _money(invoice_total), 'ratio': amount_coverage, 'status': coverage_status, 'reason': coverage_reason, 'basis': 'matched amount jointly supported by distinct bill and usage rows'}, 'gross_net': {'gross_invoice_total': _money(gross), 'net_invoice_total': _money(invoice_total), 'credits_applied': _money(credits_applied), 'credits_pending': _money(credits_pending)}, 'boundary': 'record coverage and amount coverage have different denominators and are never combined into one percentage'}
    evidence_map: Dict[str, str] = {}
    for outcome_row in outcome.get('case', {}).get('outcomes', []):
        if isinstance(outcome_row, dict):
            ref = _text(outcome_row.get('source_ref'))
            if ref:
                evidence_map[ref] = _text(outcome_row.get('task_id')) or None
    verdicts = {'Rule Repriced': _verdict('Rule Repriced', conclusions, limitations=['approved-rule recalculation only; not cross-source reconciliation']), 'Invoice Reconciled': _verdict('Invoice Reconciled', conclusions, limitations=['distinct source comparison only; equal amounts do not prove correctness']), 'Vendor Reconciled': _verdict('Vendor Reconciled', conclusions, limitations=['same-vendor comparison only; not buyer verification']), 'Buyer Verified': _verdict('Buyer Verified', conclusions, limitations=['procedural provenance only; not cryptographic identity proof; vendor-only sources cannot qualify']), 'Delivery Accepted': _verdict('Delivery Accepted', conclusions, evidence_map=evidence_map, limitations=['buyer acceptance evidence only; a FAIL is a decision, not an incomplete axis'])}
    open_items = _open_items(lines, findings, outcome, manifest, draft)
    from buyer_ledger import close_actions
    (open_items, difference_actions) = close_actions.project_open_items(case_dir, open_items)
    open_item_groups = _group_open_items(open_items)
    signoff_path = case_dir / 'signoff.json'
    signoff = _read_json(signoff_path, 'signoff.json') if signoff_path.is_file() else None
    review_projection = _review_projection(review, open_items, signoff=signoff, revision_id=revision_id)
    economics = outcome.get('economics')
    if economics is None:
        task_economics = {'status': 'not_applicable', 'reason': 'no outcomes source was ingested; Task Economics is not applicable to this finance-only period', 'outcome_source_present': False, 'fully_loaded_cost': None, 'attributed_cost_subtotal': None, 'cost_status': None, 'cost_per_verified_success': None, 'roi': None, 'unallocated': [], 'findings': [], 'tasks': []}
    else:
        totals = economics.get('totals') or {}
        economics_axis = outcome.get('economics_status')
        task_economics = {'status': economics_axis if economics_axis in ('not_applicable', 'partial', 'complete') else 'partial', 'fully_loaded_cost': totals.get('fully_loaded_cost'), 'attributed_cost_subtotal': totals.get('attributed_cost_subtotal'), 'cost_status': totals.get('cost_status'), 'cost_per_verified_success': totals.get('cost_per_verified_success'), 'roi': totals.get('roi'), 'reason': totals.get('cost_per_verified_success_reason'), 'roi_reason': totals.get('roi_reason'), 'outcome_source_present': True, 'unallocated': economics.get('unallocated') or [], 'findings': economics.get('findings') or [], 'tasks': economics.get('tasks') or []}
    authority_raw = outcome.get('acceptance_authority') or {}
    authority_observed = authority_raw.get('observed') or []
    qualified_signers = sorted({_text(row.get('accepted_by')) for row in authority_observed if row.get('qualified') and _text(row.get('accepted_by'))})
    authority_org = _text(authority_raw.get('org_id'))
    if qualified_signers:
        headline = '%s（受控组织 %s；来源：manifest.buyer.acceptance_signers）' % ('、'.join(qualified_signers), authority_org)
    elif authority_org:
        headline = '未识别（受控组织 %s 下无合格验收记录；本次不认定任何验收）' % authority_org
    else:
        headline = '未识别（未配置受控买方组织；本次不认定任何验收）'
    acceptance_authority = {'configured': bool(authority_raw.get('configured')), 'org_id': authority_org or None, 'org_name': _text(authority_raw.get('org_name')) or None, 'source': authority_raw.get('source'), 'qualified_signers': qualified_signers, 'authorized_signers': [_text(item) for item in authority_raw.get('signers') or [] if _text(item)], 'display': '、'.join(qualified_signers) if qualified_signers else '未识别', 'headline': headline, 'observed': authority_observed}
    limitations = ['single currency; no FX conversion and no cross-currency summation', 'unreviewed invoice/OCR documents are not booked as cost', 'credits/refunds are open exposure until applied and independently evidenced; no realized savings are claimed', 'tax lines are not re-derived; tax treatment requires human review', 'canonical finance slice covers one vendor/account/currency', 'rule applicability is human-confirmed; this report does not re-sign rules', 'this report is not a payment authorization']
    if outcome.get('delivery_status') != 'not_applicable' and (not qualified_signers):
        limitations.append('no qualified controlled-buyer acceptance record; Delivery Accepted stays UNPROVABLE and this report does not confirm delivery')
    domains = _source_domains(manifest)
    if not any((domain == 'buyer' for domain in domains.values())):
        limitations.append('no buyer-controlled ledger source; Buyer Verified remains UNPROVABLE')
    pending_documents = [item for item in manifest.get('documents') or [] if item.get('review_status') != 'reviewed' or item.get('booking_status') != 'booked']
    if pending_documents:
        limitations.append('%d invoice/OCR document(s) remain unreviewed' % len(pending_documents))
    report = {'schema': REPORT_SCHEMA, 'job_id': job['job_id'], 'revision_id': revision_id, 'generated_at': _now_iso(), 'scope': {'buyer': job.get('buyer') or None, 'vendor': job['vendor'], 'account': job['account'], 'period': {'start': job['period']['from'], 'end': job['period']['to'], 'to_exclusive': True, 'timezone': job['period']['timezone']}, 'currency': job['currency']}, **{axis: outcome.get(axis) for axis in AXES}, 'acceptance_authority': acceptance_authority, 'axes_semantics': {'finance_status': 'financial records, reconciliation gaps and cost allocation are closed as an operating state; it does not mean the difference is zero, the supplier is correct, or payment is authorized', 'verification_status': 'task outcomes have buyer-procedural verification', 'delivery_status': 'every task has a decisive Delivery Accepted PASS/FAIL', 'economics_status': 'applicable outcome economics are complete'}, 'verdicts': verdicts, 'amounts': {'currency': job['currency'], 'invoice_total': _money(invoice_total), 'invoice_total_status': 'unknown' if not has_amounts else 'partial' if invoice_notes else 'complete', 'invoice_total_notes': invoice_notes, 'rule_repriced': _money(rule_repriced), 'rule_repriced_subtotal': _money(rule_repriced), 'rule_repricing_status': rule_status, 'rule_repricing_missing_lines': rule_missing_lines, 'rule_repricing_difference': _money(rule_difference), 'matched_postings': _money(matched_postings), 'distinct_source_reconciled': _money(matched_postings), 'buyer_independent_attributable': _money(buyer_independent), 'known_adjustments': _money(known_adjustments), 'tax_applied': _money(tax_applied), 'credits_applied': _money(credits_applied), 'credits_pending': _money(credits_pending), 'open_difference': _money(residual), 'realized_savings': '0.00', 'amount_basis_note': 'Different calibers are not summed. invoice_total = matched_postings + known_adjustments + open_difference, using mutually exclusive invoice lines; findings never add a second amount.', 'identity': {'invoice_total': _money(invoice_total), 'matched_postings': _money(matched_postings), 'known_adjustments': _money(known_adjustments), 'open_difference': _money(residual), 'holds': invoice_total == matched_postings + known_adjustments + residual if has_amounts else None}}, 'realized_savings': {'amount': '0.00', 'claims': [], 'basis': 'Applied credits reduce the amount due but are not claimed as realized savings; issued/unapplied credits and refunds are open exposure only.'}, 'coverage': coverage, 'line_reconciliation': lines, 'findings': findings, 'findings_policy': {'findings_never_summed': True, 'basis': 'line_reconciliation is the only amount denominator; multiple findings on one line share the same line and never create a second amount'}, 'open_items': open_items, 'open_item_groups': open_item_groups, 'difference_actions': difference_actions, 'signoff': dict(review_projection.get('signoff') or {'state': 'not_signed', 'by': None, 'at': None}), 'source_hashes': ['sha256:%s' % item['sha256'] for item in calculation['canonical_snapshot']['files']], 'rule_map_hash': 'sha256:%s' % rule_hash, 'review': review_projection, 'task_economics': task_economics, 'limitations': limitations, 'disclaimer': 'This report is a buyer-side review artifact: it is not an accounting voucher, not a payment authorization, not a supplier dispute, and not a statement that the supplier overcharged. Whether to settle, adjust or pay remains a human buyer decision.', 'replay': {'canonical_files': calculation['canonical_snapshot']['files'], 'canonical_fingerprint': calculation['canonical_snapshot']['fingerprint'], 'period_job_sha256': _sha_file(case_dir / 'period-job.json'), 'mapping_confirmed_sha256': _sha_file(case_dir / 'intake' / 'mapping-confirmed.json'), 'rule_map_sha256': rule_hash, 'rule_versions': calculation.get('rule_versions') or _rule_versions(rule_map), 'code_version': CODE_VERSION, 'algorithm_versions': dict(ALGORITHM_VERSIONS), 'calculation_fingerprint': calculation.get('calculation_fingerprint'), 'output_snapshot_fingerprint': None, 'lineage': [{'line_ref': line['line_ref'], 'source_ref': line['source_ref'], 'usage_source_ref': line['usage_source_ref'], 'rule_id': line['rule_id'], 'rule_version': line['rule_version'], 'basis': line['basis']} for line in lines]}}
    report['amount_layers'] = _money_layers(report)
    return report

def _is_persistent(item: Dict[str, Any]) -> bool:
    text = ' '.join([_text(item.get('detail')), ' '.join(item.get('candidate_causes') or [])]).lower()
    return bool(item.get('recurring') or item.get('persistent') or any((word in text for word in ('recurring', 'persistent', '持续', '反复'))))

def _confidence_rank(item: Dict[str, Any]) -> int:
    value = _text(item.get('confidence') or item.get('qualification') or 'unresolved').lower()
    return {'low': 0, 'unresolved': 0, 'inferred': 1, 'medium': 1, 'confirmed': 2, 'high': 2}.get(value, 0)
