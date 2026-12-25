from __future__ import annotations
import hashlib
import json
import os
from collections import Counter, defaultdict
import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List
from verovo_healthcheck import jsonl as jsonl_mod
from dataclasses import MISSING as _LAZY_DEFAULT

def settlement_statement(bundle: dict, price_per_unit: float=None, audit_cost: float=None) -> str:
    """Produce the negotiable statement: two lines, both directions, netted.

    Structure follows COMMERCIAL 5.1 (D-1 remove-what-you-cannot-evidence,
    D-2 symmetric disclosure, D-3 two lines never blended).

    Tier 1 is what the provider's own counting would bill: every effect it
    recorded as resolved, including the ones only its own system attested.
    Tier 2 is what Verovo will settle: an outcome the affected party
    attested. The gap is the disputed class, and it is not presented as one
    blended number.

    This bundle cannot detect under-billing, because it only carries the
    provider's effect records. That limitation is stated in the output rather
    than silently omitted: an audit that never looks in the audited party's
    favour is an advocacy document (D-2).
    """
    summary = bundle.get('metering_summary', {})
    by_class = summary.get('by_outcome_class', {})
    by_grade = summary.get('by_observer_grade', {})
    _W = 50
    lines_in = bundle.get('outcome_lines', [])
    resolved = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved'))
    assumed = sum((1 for r in lines_in if r.get('outcome_class') == 'assumed_resolved'))
    settled = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party'))
    self_attested = sum((1 for r in lines_in if r.get('observer_grade') == 'self_attested'))
    total = summary.get('total_billable_events', len(lines_in))
    tier1 = resolved + assumed
    tier2 = settled
    disputed = max(tier1 - tier2, 0)
    lines = []
    lines.append('Settlement Statement (Advisory)')
    lines.append('=' * _W)
    lines.append('Provider:  %s' % (bundle.get('provider_id') or '(unspecified)'))
    lines.append('Offering:  %s' % (bundle.get('offering_id') or '(unspecified)'))
    lines.append('Evidence:  %s' % bundle.get('evidence_level', 'none'))
    lines.append('')
    lines.append('The claim, two ways')
    lines.append('-' * _W)
    lines.append("Tier 1  provider's own count (resolved + assumed)   %d of %d" % (tier1, total))
    lines.append('Tier 2  Verovo settlement-grade (affected party) %d of %d' % (tier2, total))
    lines.append('Disputed class (Tier 1 minus Tier 2)                %d' % disputed)
    lines.append('')
    lines.append('Tier 1 leads the negotiation: every finding cites a rule the')
    lines.append('provider itself published. The data can be disputed — it is')
    lines.append('yours — and each rule citation is checkable. Tier 2 is')
    lines.append('renewal leverage, not a dispute line.')
    lines.append('')
    if price_per_unit is not None:
        lines.append('Dollars (at %s per unit)' % price_per_unit)
        lines.append('-' * _W)
        t1_amt = round(tier1 * price_per_unit, 2)
        t2_amt = round(tier2 * price_per_unit, 2)
        var_amt = round(disputed * price_per_unit, 2)
        lines.append('Claimed by provider (Tier 1)     $%.2f' % t1_amt)
        lines.append('Settlement-grade (Tier 2)        $%.2f' % t2_amt)
        lines.append('Variance                         $%.2f' % var_amt)
        lines.append('')
        if audit_cost is not None and var_amt > 0:
            months = audit_cost / var_amt
            lines.append('Payback at this rate: $%.2f / $%.2f = %.1f month(s)' % (audit_cost, var_amt, months))
            breakeven = audit_cost / price_per_unit if price_per_unit else None
            if breakeven:
                lines.append('Breakeven: %.0f disputed resolutions cover the audit.' % breakeven)
            lines.append('')
    lines.append('Both directions (required, D-2)')
    lines.append('-' * _W)
    lines.append('Billed but not settlement-grade    %d' % disputed)
    lines.append('  of which self-attested only      %d' % self_attested)
    lines.append('Billable but not billed            cannot determine from this input')
    lines.append('')
    lines.append("This bundle carries only the provider's effect records, so it")
    lines.append('cannot search for charges the provider failed to bill. A complete')
    lines.append("audit needs the provider's counts-only export alongside these")
    lines.append('records. Stated here rather than omitted: a statement that never')
    lines.append("looks in the audited party's favour is an advocacy document.")
    lines.append('')
    lines.append('Cannot settle (D-1)')
    lines.append('-' * _W)
    unprovable = summary.get('unprovable_count', 0)
    lines.append('%d of %d lines carry no incrementality evidence and are' % (unprovable, total))
    lines.append('removed from any outcome claim. They are listed with what is')
    lines.append('missing so the provider can supply it or credit them.')
    lines.append('')
    lines.append('Coverage (S-2 companion)')
    lines.append('-' * _W)
    t2_pct = 100.0 * tier2 / total if total else 0.0
    unprov_pct = 100.0 * unprovable / total if total else 0.0
    lines.append('Lines in evidence file          %d' % total)
    lines.append('Entered judgment                %d (100.0%%) — every line is' % total)
    lines.append('                                 crossed on class x grade')
    lines.append('Settlement-grade (Tier 2)       %d (%.1f%%)' % (tier2, t2_pct))
    lines.append('Removed as UNPROVABLE           %d (%.1f%%)' % (unprovable, unprov_pct))
    lines.append('Provenance: provider=%s period=%s..%s rules=VSS-1 Draft 0.1' % (bundle.get('provider_id') or '(unspecified)', (bundle.get('billing_period') or {}).get('start', '?'), (bundle.get('billing_period') or {}).get('end', '?')))
    lines.append("(tier 1 = provider's own count; tier 2 = affected-party confirmed)")
    lines.append('Coverage note: this statement judges only lines present in')
    lines.append('the evidence file. Rows the provider billed but did not')
    lines.append('export are invisible to it (D-2).')
    lines.append('')
    lines.append('=' * _W)
    return '\n'.join(lines)

def _conversation_id_of(line: dict) -> str:
    ext = line.get('external_ids') or {}
    if isinstance(ext, dict):
        for key in _CONVERSATION_ID_KEYS:
            if ext.get(key):
                return str(ext[key])
    return ''

def _csv_safe(value) -> str:
    """Guard against spreadsheet formula injection: a cell that starts with
    = + - @ or a tab gets a leading apostrophe. Data unchanged, risk removed."""
    s = '' if value is None else str(value)
    if s and s[0] in '=+-@\t':
        return "'" + s
    return s

def settlement_csv(bundle: dict, price_per_unit: float=None) -> str:
    """Render the settlement bundle as a line-level CSV a finance team can
    consume directly: one row per outcome line, Tier 1/Tier 2 membership as
    0/1 flags, per-row verdict, and per-row dollar amounts at the given unit
    price. Row order follows the bundle; sums are left to the reader because
    a totals row inside the data breaks re-import.
    """
    price = price_per_unit
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(_CSV_COLUMNS)
    for r in bundle.get('outcome_lines', []):
        t1 = 1 if r.get('outcome_class') in ('resolved', 'assumed_resolved') else 0
        t2 = 1 if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party' else 0
        verdict = 'SUPPORTED' if t1 and t2 else 'DISPUTED' if t1 else 'NOT_BILLED'
        unit = '%.2f' % price if price is not None else ''
        amt_billed = '%.2f' % round(t1 * price, 2) if price is not None else ''
        amt_supported = '%.2f' % round(t2 * price, 2) if price is not None else ''
        amt_disputed = '%.2f' % round((t1 - t2) * price, 2) if price is not None else ''
        writer.writerow([_csv_safe(r.get('line_id')), _csv_safe(_conversation_id_of(r)), _csv_safe(r.get('task_id')), _csv_safe(r.get('outcome_class')), _csv_safe(r.get('observer_grade')), _csv_safe(r.get('incrementality_evidence')), t1, t2, verdict, unit, amt_billed, amt_supported, amt_disputed, _csv_safe(r.get('confirmed_at')), round((r.get('stability_window_seconds') or 0) / 86400.0, 2)])
    return buf.getvalue()

def _sha256_of(path: str) -> str:
    """sha256 of the input evidence file; the statement must be self-verifying."""
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda : fh.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()
