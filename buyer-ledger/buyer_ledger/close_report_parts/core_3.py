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

def build_report(case_dir: Path, *, revision_id: str=None) -> Dict[str, Any]:
    """Build the six report artifacts from a current calculation."""
    case_dir = Path(case_dir)
    if revision_id is None:
        revision_id = case_dir.name if case_dir.parent.name == 'revisions' else 'r1'
    _ensure_unsigned(case_dir)
    calculation = load_calculation(case_dir)
    expected_calculation = _fingerprint(_calculation_projection(calculation.get('outcome') or {}))
    if calculation.get('calculation_fingerprint') != expected_calculation:
        raise CloseError('STALE_SOURCE', 'calculation.json no longer matches its own fingerprint; run close calculate again instead of trusting an edited calculation')
    stored_inputs = calculation.get('input_hashes') or {}
    current_inputs = _input_hashes(case_dir)
    if not stored_inputs:
        raise CloseError('STALE_SOURCE', 'calculation.json has no input hashes; run close calculate again')
    for (key, value) in current_inputs.items():
        if stored_inputs.get(key) != value:
            raise CloseError('STALE_SOURCE', '%s changed after calculation; run close calculate again before reporting' % key)
    snapshot = _canonical_snapshot(case_dir)
    if snapshot['fingerprint'] != calculation['canonical_snapshot']['fingerprint']:
        raise CloseError('STALE_SOURCE', 'the canonical bundle changed after calculation; run close calculate again before reporting')
    review = _load_review(case_dir)
    report = _build_report_body(case_dir, calculation, review, revision_id)
    fingerprint_body = dict(report)
    fingerprint_body.pop('generated_at', None)
    fingerprint_body['replay'] = dict(fingerprint_body.get('replay') or {})
    fingerprint_body['replay'].pop('output_snapshot_fingerprint', None)
    report['replay']['output_snapshot_fingerprint'] = _fingerprint(fingerprint_body)
    report_dir = case_dir / 'report'
    report_dir.mkdir(parents=True, exist_ok=True)
    _write_text(report_dir / 'report.md', _report_markdown(report))
    _write_json(report_dir / 'report.json', report)
    line_fields = ['line_ref', 'charge_id', 'source_ref', 'usage_id', 'usage_source_ref', 'amount', 'currency', 'quantity', 'unit_price', 'classification', 'included_in_invoice_total', 'matched_amount', 'adjustment_amount', 'residual_amount', 'source_difference', 'difference', 'expected_amount', 'rule_difference', 'recalculation_status', 'invoice_reconciled', 'vendor_reconciled', 'buyer_verified', 'rule_id', 'rule_version', 'adjustment_type', 'adjustment_state', 'state', 'basis', 'finding_ids']
    line_rows = []
    for row in report['line_reconciliation']:
        copy = dict(row)
        copy['finding_ids'] = '|'.join(row.get('finding_ids') or [])
        line_rows.append(copy)
    _write_csv(report_dir / 'line-reconciliation.csv', line_fields, line_rows, money_fields=('amount', 'matched_amount', 'adjustment_amount', 'residual_amount', 'source_difference', 'difference', 'expected_amount', 'rule_difference'))
    queue_fields = ['id', 'kind', 'line_ref', 'amount', 'currency', 'state', 'owner', 'latest_action', 'action_source_ref', 'action_by', 'action_occurred_at', 'candidate_causes', 'confirmed_cause', 'next_evidence', 'detail', 'finding_id']
    queue_rows = []
    for item in report['open_items']:
        row = dict(item)
        latest = item.get('difference_action') or {}
        row['latest_action'] = latest.get('action')
        row['action_source_ref'] = latest.get('source_ref')
        row['action_by'] = latest.get('by')
        row['action_occurred_at'] = latest.get('occurred_at')
        row['candidate_causes'] = '|'.join(item.get('candidate_causes') or [])
        queue_rows.append(row)
    _write_csv(report_dir / 'review-queue.csv', queue_fields, queue_rows, money_fields=('amount',))
    canonical = _canonical_dir(case_dir)
    manifest = _read_json(canonical / 'manifest.json', 'canonical/manifest.json')
    (rule_map, rule_hash) = _read_rule_map(canonical)
    evidence = _source_evidence_index(manifest, canonical, rule_map, report['line_reconciliation'])
    _write_json(report_dir / 'evidence-index.json', evidence)
    artifacts = {}
    for name in ('report.md', 'report.json', 'line-reconciliation.csv', 'review-queue.csv', 'evidence-index.json'):
        path = report_dir / name
        artifacts[name] = {'sha256': _sha_file(path), 'bytes': path.stat().st_size}
    report_manifest = {'schema': REPORT_MANIFEST_SCHEMA, 'job_id': report['job_id'], 'revision_id': report['revision_id'], 'generated_at': report['generated_at'], 'code_version': CODE_VERSION, 'algorithm_versions': dict(ALGORITHM_VERSIONS), 'inputs': {'canonical_files': calculation['canonical_snapshot']['files'], 'canonical_fingerprint': calculation['canonical_snapshot']['fingerprint'], 'period_job_sha256': report['replay']['period_job_sha256'], 'mapping_confirmed_sha256': report['replay']['mapping_confirmed_sha256'], 'rule_map_sha256': rule_hash, 'difference_actions_sha256': _sha_file(case_dir / 'difference-actions.jsonl') if (case_dir / 'difference-actions.jsonl').is_file() else None}, 'rule_versions': report['replay']['rule_versions'], 'calculation_fingerprint': report['replay']['calculation_fingerprint'], 'output_snapshot_fingerprint': report['replay']['output_snapshot_fingerprint'], 'artifacts': artifacts}
    _write_json(report_dir / 'manifest.json', report_manifest)
    return report

def record_review(case_dir: Path, *, reviewer: str, approved_scope: str='', reservations: List[str]=None, next_review: str='', revision_id: str='') -> Dict[str, Any]:
    case_dir = Path(case_dir)
    if (case_dir / 'revision.json').is_file():
        from buyer_ledger import close_revision
        root_case = case_dir.parent.parent
        with close_revision._case_lock(root_case):
            return _record_review_unlocked(case_dir, reviewer=reviewer, approved_scope=approved_scope, reservations=reservations, next_review=next_review, revision_id=revision_id)
    return _record_review_unlocked(case_dir, reviewer=reviewer, approved_scope=approved_scope, reservations=reservations, next_review=next_review, revision_id=revision_id)

def _record_review_unlocked(case_dir: Path, *, reviewer: str, approved_scope: str='', reservations: List[str]=None, next_review: str='', revision_id: str='') -> Dict[str, Any]:
    """Record a named human review; never promote unresolved items to closed."""
    case_dir = Path(case_dir)
    _ensure_unsigned(case_dir)
    reviewer = _text(reviewer)
    if not reviewer:
        raise CloseError('INPUT_REQUIRED', 'a review needs a named reviewer; no signature is inferred')
    report_path = case_dir / 'report' / 'report.json'
    report = _read_json(report_path, 'report.json')
    revision_path = case_dir / 'revision.json'
    stored_revision = _read_json(revision_path, 'revision.json') if revision_path.is_file() else {}
    resolved_revision_id = _text(revision_id) or _text(stored_revision.get('revision_id')) or 'r1'
    if _text(next_review):
        try:
            date.fromisoformat(next_review)
        except ValueError as exc:
            raise CloseError('INPUT_REQUIRED', 'next_review must be an ISO date (YYYY-MM-DD)') from exc
    unresolved = [item for item in report.get('open_items', []) if item.get('state') not in ('resolved', 'closed', 'not_applicable')]
    review = {'schema': REVIEW_SCHEMA, 'state': 'reviewed', 'revision_id': resolved_revision_id, 'reviewer': reviewer, 'reviewed_at': _now_iso(), 'attestation': 'attested_by_declaration', 'approved_scope': _text(approved_scope), 'reservations': [item for item in reservations or [] if _text(item)], 'next_review': _text(next_review) or None, 'signoff': {'state': 'not_signed', 'by': None, 'at': None, 'revision_id': resolved_revision_id}, 'payment_authorization': False, 'unresolved_items': [{'id': item['id'], 'kind': item['kind'], 'line_ref': item['line_ref'], 'state': item['state'], 'amount': item.get('amount'), 'currency': item.get('currency'), 'owner': item.get('owner'), 'next_evidence': item.get('next_evidence'), 'detail': item['detail']} for item in unresolved], 'boundary': 'Review records a named declaration, not cryptographic identity proof; it does not close unresolved items, sign off the period, or authorize payment.'}
    _write_json(case_dir / 'review.json', review)
    try:
        refreshed = build_report(case_dir, revision_id=resolved_revision_id)
    except Exception:
        (case_dir / 'review.json').unlink()
        raise
    if revision_path.is_file():
        from buyer_ledger import close_revision
        revision = close_revision._read_json(revision_path, 'revision.json')
        revision['report_fingerprint'] = (refreshed.get('replay') or {}).get('output_snapshot_fingerprint')
        close_revision._write_json(revision_path, revision)
    return review
