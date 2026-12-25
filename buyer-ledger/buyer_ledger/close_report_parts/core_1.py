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

def _text(value: Any) -> str:
    return str(value if value is not None else '').strip()

def _display(value: Any) -> str:
    return '—' if value in (None, '') else str(value)

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def _sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def _sha_file(path: Path) -> str:
    return _sha_bytes(path.read_bytes())

def _fingerprint(payload: Any) -> str:
    return _sha_bytes(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8'))

def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)

def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(text, encoding='utf-8')
    temp.replace(path)

def _dec(value: Any, label: str) -> Optional[Decimal]:
    if value in (None, ''):
        return None
    if isinstance(value, bool):
        raise CloseError('INPUT_REQUIRED', '%s must be a decimal amount' % label)
    try:
        number = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError) as exc:
        raise CloseError('INPUT_REQUIRED', '%s is not a decimal amount: %r' % (label, value)) from exc
    if not number.is_finite():
        raise CloseError('INPUT_REQUIRED', '%s is not finite: %r' % (label, value))
    return number

def _money(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    if value == 0:
        value = abs(value)
    text = format(value, 'f')
    return text

def _ratio(numerator: Decimal, denominator: Decimal) -> Optional[str]:
    if denominator == 0:
        return None
    return format((numerator / denominator).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP), 'f')

def _csv_safe(value: Any, *, money: bool=False) -> str:
    """Prevent spreadsheet formula injection in external text cells.

    Numeric amount columns stay untouched so a real negative amount is not
    turned into text; text starting with a formula trigger is prefixed with an
    apostrophe.
    """
    text = _text(value)
    if money:
        return text
    if text and text[0] in ('=', '+', '@'):
        return "'" + text
    return text

def _read_json(path: Path, label: str) -> Dict[str, Any]:
    if not path.is_file():
        raise CloseError('INPUT_REQUIRED', '%s not found: %s' % (label, path))
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise CloseError('INPUT_REQUIRED', '%s is not valid JSON: %s' % (label, exc)) from exc
    if not isinstance(data, dict):
        raise CloseError('INPUT_REQUIRED', '%s must be a JSON object' % label)
    return data

def _canonical_dir(case_dir: Path) -> Path:
    path = Path(case_dir) / 'canonical'
    if not (path / 'manifest.json').is_file():
        raise CloseError('INPUT_REQUIRED', 'canonical bundle not found; run close mapping --confirm first (%s)' % path)
    return path

def _canonical_snapshot(case_dir: Path) -> Dict[str, Any]:
    canonical = _canonical_dir(case_dir)
    files = []
    for path in sorted(canonical.rglob('*')):
        if path.is_file():
            files.append({'path': path.relative_to(canonical).as_posix(), 'sha256': _sha_file(path), 'bytes': path.stat().st_size})
    return {'files': files, 'fingerprint': _fingerprint(files)}

def _ensure_unsigned(case_dir: Path) -> None:
    if (Path(case_dir) / 'signoff.json').is_file():
        raise CloseError('REVIEW_REQUIRED', 'this period is already signed; report/calculation/review must not be rebuilt in place — create a new revision with close revise')

def _input_hashes(case_dir: Path) -> Dict[str, Any]:
    canonical = _canonical_dir(case_dir)
    return {'period_job_sha256': _sha_file(Path(case_dir) / 'period-job.json'), 'mapping_confirmed_sha256': _sha_file(Path(case_dir) / 'intake' / 'mapping-confirmed.json'), 'rule_map_sha256': _sha_file(canonical / 'rule-map.json')}

def _verify_job_against_manifest(job: Dict[str, Any], manifest: Dict[str, Any]) -> None:
    checks = (('job_id', job.get('job_id'), manifest.get('case_id')), ('vendor', job.get('vendor'), manifest.get('vendor')), ('account', job.get('account'), manifest.get('account_ref')), ('currency', job.get('currency'), manifest.get('currency')), ('period.from', job['period'].get('from'), (manifest.get('period') or {}).get('start')), ('period.to', job['period'].get('to'), (manifest.get('period') or {}).get('end')))
    for (label, job_value, manifest_value) in checks:
        if _text(job_value) != _text(manifest_value):
            raise CloseError('STALE_SOURCE', 'period-job %s (%r) no longer matches canonical (%r); re-ingest and re-confirm before reporting' % (label, job_value, manifest_value))
    buyer = manifest.get('buyer')
    manifest_buyer = _text(buyer.get('org_id')) if isinstance(buyer, dict) else ''
    if manifest_buyer and _text(job.get('buyer')) != manifest_buyer:
        raise CloseError('STALE_SOURCE', 'period-job buyer (%r) no longer matches the controlled canonical buyer organization (%r); re-ingest and re-confirm before reporting' % (job.get('buyer'), manifest_buyer))

def _load_canonical_finance():
    try:
        from verovo_healthcheck import canonical_finance
        return canonical_finance
    except ImportError:
        root = Path(__file__).resolve().parents[2]
        healthcheck = root / 'healthcheck'
        if healthcheck.is_dir() and str(healthcheck) not in sys.path:
            sys.path.insert(0, str(healthcheck))
        from verovo_healthcheck import canonical_finance
        return canonical_finance

def _read_rule_map(canonical: Path) -> Tuple[Dict[str, Any], str]:
    path = canonical / 'rule-map.json'
    if not path.is_file():
        raise CloseError('INPUT_REQUIRED', 'canonical/rule-map.json is missing')
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CloseError('INPUT_REQUIRED', 'canonical rule map is invalid: %s' % exc)
    if not isinstance(data, dict) or not isinstance(data.get('rules'), list):
        raise CloseError('INPUT_REQUIRED', 'canonical rule map needs a rules array')
    return (data, _sha_bytes(raw))

def _rule_versions(rule_map: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for rule in rule_map.get('rules', []):
        if not isinstance(rule, dict):
            continue
        out.append({'rule_id': _text(rule.get('rule_id')), 'kind': _text(rule.get('kind')), 'version': _text(rule.get('version')), 'method': _text(rule.get('method')) or None, 'unit_price': _text(rule.get('unit_price')) or None, 'currency': _text(rule.get('currency')).upper() or None, 'unit': _text(rule.get('unit')) or None, 'valid_from': _text(rule.get('valid_from')) or None, 'valid_to': _text(rule.get('valid_to')) or None, 'confirmed_by': _text(rule.get('confirmed_by')) or None, 'confirmed_at': _text(rule.get('confirmed_at')) or None, 'source_ref': _text(rule.get('source_ref')) or None})
    return out

def _blocked_outcome(job: Dict[str, Any], manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Explicit cannot-calculate outcome for an invoice-only bundle.

    A single invoice document is a valid input, but it is not a ledger and no
    amount may be invented.  The report still lists the gap and keeps every
    axis blocked.
    """
    documents = [item for item in manifest.get('documents') or [] if isinstance(item, dict)]
    open_items = [{'kind': 'missing_invoice_lines', 'detail': 'no table invoice/bill line is available; no amount is booked', 'source': '', 'status': 'open', 'domain': 'finance'}]
    return {'schema_version': '1.0', 'kind': 'verovo.canonical-finance', 'case_id': job['job_id'], 'status': 'blocked', 'finance_status': 'blocked', 'verification_status': 'blocked', 'delivery_status': 'blocked', 'economics_status': 'blocked', 'intake_report': {'status': 'blocked', 'counts': {}, 'reconciliation': {'status': 'unknown', 'billed_total': None, 'billed_subtotal': None, 'reconciled_charges': [], 'counts': {}}, 'reconciliation_rows': [], 'open_items': open_items, 'duplicates': [], 'charge_amount_mismatches': [], 'financial_status': 'open'}, 'case': {'schema_version': '1.0', 'case_id': job['job_id'], 'currency': job['currency'], 'period': {'start': job['period']['from'], 'end': job['period']['to']}, 'scope': {'vendor': job['vendor'], 'account_ref': job['account'], 'currency': job['currency']}, 'financial_status': 'open', 'open_items': open_items, 'tasks': [], 'runs': [], 'usage': [], 'cost_items': [], 'outcomes': [], 'documents': documents, 'allocation_rules': []}, 'economics': None, 'evidence_conclusions': {name: [] for name in VERDICT_NAMES}, 'boundary': 'invoice-only input: no canonical ledger table exists, so no amount, reconciliation or verdict is produced'}

def _read_bills(canonical: Path) -> Dict[str, Dict[str, Any]]:
    path = canonical / 'bills.csv'
    if not path.is_file():
        return {}
    rows: Dict[str, Dict[str, Any]] = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise CloseError('INPUT_REQUIRED', 'canonical/bills.csv has no header')
        for (line_no, row) in enumerate(reader, start=2):
            clean = {_text(key).lower(): _text(value) for (key, value) in row.items()}
            charge_id = clean.get('charge_id') or ''
            if charge_id:
                clean['__line__'] = str(line_no)
                rows.setdefault(charge_id, clean)
    return rows

def _adjustment(raw: Dict[str, Any]) -> Tuple[str, str]:
    return (_text(raw.get('adjustment_type')).lower(), _text(raw.get('adjustment_state')).lower())

def _load_review(case_dir: Path) -> Optional[Dict[str, Any]]:
    path = Path(case_dir) / 'review.json'
    if not path.is_file():
        return None
    review = _read_json(path, 'review.json')
    return review

def _review_projection(review: Optional[Dict[str, Any]], open_items: List[Dict[str, Any]], signoff: Optional[Dict[str, Any]]=None, revision_id: str='r1') -> Dict[str, Any]:
    unresolved = [item for item in open_items if item.get('state') not in ('resolved', 'closed', 'not_applicable')]
    if not review:
        return {'state': 'not_signed', 'by': None, 'at': None, 'approved_scope': None, 'reservations': [], 'next_review': None, 'signoff': {'state': 'not_signed', 'by': None, 'at': None}, 'unresolved_items': [item['id'] for item in unresolved], 'payment_authorization': False}
    if signoff:
        return {'state': _text(signoff.get('state')), 'by': signoff.get('reviewer'), 'at': signoff.get('decided_at'), 'approved_scope': signoff.get('approved_scope'), 'reservations': list(signoff.get('reservations') or []), 'next_review': (review or {}).get('next_review'), 'signoff': {'state': _text(signoff.get('state')), 'by': signoff.get('reviewer'), 'at': signoff.get('decided_at'), 'revision_id': signoff.get('revision_id') or revision_id}, 'unresolved_items': [item['id'] for item in signoff.get('unresolved_items') or []], 'payment_authorization': False, 'attestation': signoff.get('attestation')}
    return {'state': 'reviewed_not_signed' if _text((review.get('signoff') or {}).get('state')) in ('', 'not_signed') else _text(review.get('state')) or 'reviewed', 'by': review.get('reviewer'), 'at': review.get('reviewed_at'), 'approved_scope': review.get('approved_scope'), 'reservations': list(review.get('reservations') or []), 'next_review': review.get('next_review'), 'signoff': dict(review.get('signoff') or {'state': 'not_signed', 'by': None, 'at': None}), 'unresolved_items': [item['id'] for item in unresolved], 'payment_authorization': False, 'attestation': review.get('attestation')}
