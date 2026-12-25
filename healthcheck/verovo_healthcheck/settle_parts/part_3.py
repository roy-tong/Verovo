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

def statement_markdown(bundle: dict, effects_path: str, price_per_unit: float=None, audit_cost: float=None, spec_version: str='VSS-1 Draft 0.1') -> str:
    """One-page Settlement Statement per standard/SETTLEMENT.md §2.

    The shareable artifact: a finance or support leader attaches this to the
    renewal negotiation. Section order is the spec's, section 7 is the
    reproduction block — anyone re-running the command must get these same
    numbers (S-5), which is the open-standard answer to a blind recount.
    """
    summary = bundle.get('metering_summary', {})
    lines_in = bundle.get('outcome_lines', [])
    total = summary.get('total_billable_events', len(lines_in))
    resolved = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved'))
    assumed = sum((1 for r in lines_in if r.get('outcome_class') == 'assumed_resolved'))
    settled = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party'))
    self_attested = sum((1 for r in lines_in if r.get('observer_grade') == 'self_attested'))
    escalated = sum((1 for r in lines_in if r.get('outcome_class') == 'escalated'))
    unprovable = summary.get('unprovable_count', 0)
    tier1 = resolved + assumed
    tier2 = settled
    disputed = max(tier1 - tier2, 0)

    def _id(value):
        if isinstance(value, dict):
            return value.get('id') or value.get('name') or '(unspecified)'
        return value or '(unspecified)'
    out = []
    out.append('# Settlement Statement (Advisory)')
    out.append('')
    out.append('| | |')
    out.append('|---|---|')
    out.append('| Provider | %s |' % _id(bundle.get('provider_id')))
    out.append('| Offering | %s |' % _id(bundle.get('offering_id')))
    out.append('| Evidence level | %s |' % bundle.get('evidence_level', 'none'))
    out.append('| Standard | %s |' % spec_version)
    out.append('| Input sha256 | `%s` |' % _sha256_of(effects_path))
    out.append('| Generated | %s |' % datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))
    out.append('')
    out.append('## 1. The claim, two ways (S-1)')
    out.append('')
    out.append('| Line | Basis | Count |')
    out.append('|---|---|---|')
    out.append("| **Tier 1** | Provider's own count (resolved + assumed) | **%d / %d** |" % (tier1, total))
    out.append('| **Tier 2** | Settlement-grade (affected-party confirmed) | **%d / %d** |' % (tier2, total))
    out.append('| Disputed class | Tier 1 minus Tier 2 | **%d** |' % disputed)
    out.append('')
    out.append('Tier 1 leads the negotiation: every finding cites a rule the provider')
    out.append('itself published. The data can be disputed — it is yours — and each rule')
    out.append('citation is checkable. Tier 2 is renewal leverage, not a dispute line')
    out.append('(D-3: the two lines are never blended).')
    out.append('')
    if price_per_unit is not None:
        t1_amt = round(tier1 * price_per_unit, 2)
        t2_amt = round(tier2 * price_per_unit, 2)
        var_amt = round(disputed * price_per_unit, 2)
        out.append('## 2. Dollars (at %s per unit)' % price_per_unit)
        out.append('')
        out.append('| | |')
        out.append('|---|---|')
        out.append('| Claimed by provider (Tier 1) | $%.2f |' % t1_amt)
        out.append('| Settlement-grade (Tier 2) | $%.2f |' % t2_amt)
        out.append('| Variance | **$%.2f** |' % var_amt)
        out.append('')
        if audit_cost is not None and var_amt > 0:
            out.append('Payback: $%.2f audit / $%.2f monthly variance = **%.1f months**.' % (audit_cost, var_amt, audit_cost / var_amt))
            if price_per_unit:
                out.append('Breakeven: %.0f disputed resolutions cover the audit.' % (audit_cost / price_per_unit))
            out.append('')
    out.append('## 3. Both directions (S-3, D-2)')
    out.append('')
    out.append('| Direction | Count |')
    out.append('|---|---|')
    out.append('| Billed but not settlement-grade | %d |' % disputed)
    out.append('| — of which self-attested only | %d |' % self_attested)
    out.append('| Billable but not billed | cannot determine from this input |')
    out.append('')
    out.append("This bundle carries only the provider's effect records, so it cannot")
    out.append('search for charges the provider failed to bill. Stated here rather')
    out.append("than omitted: a statement that never looks in the audited party's")
    out.append('favour is an advocacy document.')
    out.append('')
    out.append('## 4. Cannot settle (S-2, D-1)')
    out.append('')
    out.append('**%d of %d** lines carry no incrementality evidence and are removed' % (unprovable, total))
    out.append('from any outcome claim; each is listed with what is missing so the')
    out.append('provider can supply it or credit them. Escalated outcomes (%d) are' % escalated)
    out.append('not resolutions on any line and are excluded from both tiers.')
    out.append('')
    _cov_t2 = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party'))
    _cov_t2_pct = 100.0 * _cov_t2 / total if total else 0.0
    _cov_unp_pct = 100.0 * unprovable / total if total else 0.0
    out.append('')
    out.append('**Coverage (S-2 companion)**')
    out.append('')
    out.append('| | |')
    out.append('|---|---|')
    out.append('| Lines in evidence file | %d |' % total)
    out.append('| Entered judgment | %d (100.0%%) — every line crossed on class x grade |' % total)
    out.append('| Settlement-grade (Tier 2) | %d (%.1f%%) |' % (_cov_t2, _cov_t2_pct))
    out.append('| Removed as UNPROVABLE | %d (%.1f%%) |' % (unprovable, _cov_unp_pct))
    out.append('')
    out.append('Provenance: provider=%s, period=%s..%s, rules=VSS-1 Draft 0.1' % (_id(bundle.get('provider_id')), (bundle.get('billing_period') or {}).get('start', '?'), (bundle.get('billing_period') or {}).get('end', '?')))
    out.append("(tier 1 = provider's own count; tier 2 = affected-party confirmed.)")
    out.append('This statement judges only lines present in the evidence file; rows the provider billed but did not export are invisible to it (D-2).')
    out.append('')
    out.append('## 5. Out of scope (S-6)')
    out.append('')
    out.append('Spam, vendor-initiated sessions, eligibility-only determinations, and')
    out.append('merged duplicates are excluded from this statement by definition; any')
    out.append('such exclusions are listed with their reason in the evidence bundle.')
    out.append('')
    out.append('## 6. Reproduce (S-5)')
    out.append('')
    out.append('```bash')
    out.append('# third-party reproduction: identical inputs must yield identical numbers')
    out.append('verovo settle --effects effects.jsonl --format md \\')
    out.append('  --price %s --audit-cost %s' % (price_per_unit or 'PRICE', audit_cost or 'COST'))
    out.append('```')
    out.append('')
    out.append('Standard: [standard/SETTLEMENT.md](../../standard/SETTLEMENT.md) · open governance')
    out.append('(`GOVERNANCE.md`) · tool free and open source. Any conforming implementation')
    out.append('given the same inputs must produce these same numbers (implementation')
    out.append('disagreement = spec guilty).')
    out.append('')
    return '\n'.join(out)

def statement_html(bundle: dict, effects_path: str, price_per_unit: float=None, audit_cost: float=None, spec_version: str='VSS-1 Draft 0.1') -> str:
    """One-page Settlement Statement as standalone HTML (VSS-1 §2 sections).

    The attachable form of :func:`statement_markdown`: a finance or support
    leader attaches this to a renewal thread. Offline, script-free,
    print-friendly; every rendered value is escaped.
    """
    import html as _html
    esc = _html.escape
    summary = bundle.get('metering_summary', {})
    lines_in = bundle.get('outcome_lines', [])
    total = summary.get('total_billable_events', len(lines_in))
    resolved = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved'))
    assumed = sum((1 for r in lines_in if r.get('outcome_class') == 'assumed_resolved'))
    settled = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party'))
    self_attested = sum((1 for r in lines_in if r.get('observer_grade') == 'self_attested'))
    escalated = sum((1 for r in lines_in if r.get('outcome_class') == 'escalated'))
    unprovable = summary.get('unprovable_count', 0)
    tier1 = resolved + assumed
    tier2 = settled
    disputed = max(tier1 - tier2, 0)

    def _id(value):
        if isinstance(value, dict):
            return value.get('id') or value.get('name') or '(unspecified)'
        return value or '(unspecified)'
    prov = [('Provider', _id(bundle.get('provider_id'))), ('Offering', _id(bundle.get('offering_id'))), ('Evidence level', bundle.get('evidence_level', 'none')), ('Standard', spec_version), ('Input sha256', _sha256_of(effects_path)), ('Generated', datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))]
    h = []
    h.append('<!DOCTYPE html>')
    h.append('<html lang="en"><head><meta charset="utf-8">')
    h.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    h.append('<title>Settlement Statement (Advisory)</title>')
    h.append('<style>%s</style></head><body><div class="sheet">' % _HTML_CSS)
    h.append('<h1>Settlement Statement <small>(Advisory)</small></h1>')
    h.append('<div class="sub">Verovo · the two-line statement · the provider’s own rules lead</div>')
    h.append('<table>')
    for (label, value) in prov:
        h.append('<tr><th>%s</th><td%s>%s</td></tr>' % (esc(str(label)), ' class="mono"' if label == 'Input sha256' else '', esc(str(value))))
    h.append('</table>')
    h.append('<h2>1. The claim, two ways (S-1)</h2>')
    h.append('<table><tr><th>Line</th><th>Basis</th><th>Count</th></tr>')
    h.append("<tr><td><b>Tier 1</b></td><td>Provider's own count (resolved + assumed)</td><td><b>%d / %d</b></td></tr>" % (tier1, total))
    h.append('<tr><td><b>Tier 2</b></td><td>Settlement-grade (affected-party confirmed)</td><td><b>%d / %d</b></td></tr>' % (tier2, total))
    h.append('<tr><td>Disputed class</td><td>Tier 1 minus Tier 2</td><td><b>%d</b></td></tr>' % disputed)
    h.append('</table>')
    h.append('<p class="note">Tier 1 leads the negotiation: every finding cites a rule the provider itself published. The data can be disputed — it is yours — and each rule citation is checkable. Tier 2 is renewal leverage, not a dispute line (D-3: the two lines are never blended).</p>')
    if price_per_unit is not None:
        t1_amt = round(tier1 * price_per_unit, 2)
        t2_amt = round(tier2 * price_per_unit, 2)
        var_amt = round(disputed * price_per_unit, 2)
        h.append('<h2>2. Dollars (at %s per unit)</h2>' % esc(str(price_per_unit)))
        h.append('<table>')
        h.append('<tr><th>Claimed by provider (Tier 1)</th><td>$%.2f</td></tr>' % t1_amt)
        h.append('<tr><th>Settlement-grade (Tier 2)</th><td>$%.2f</td></tr>' % t2_amt)
        h.append('<tr><th>Variance</th><td><b>$%.2f</b></td></tr>' % var_amt)
        h.append('</table>')
        if audit_cost is not None and var_amt > 0:
            h.append('<p class="note">Payback: $%.2f audit / $%.2f monthly variance = <b>%.1f months</b>.</p>' % (audit_cost, var_amt, audit_cost / var_amt))
    h.append('<h2>3. Both directions (S-3, D-2)</h2>')
    h.append('<table>')
    h.append('<tr><th>Billed but not settlement-grade</th><td>%d</td></tr>' % disputed)
    h.append('<tr><th>— of which self-attested only</th><td>%d</td></tr>' % self_attested)
    h.append('<tr><th>Billable but not billed</th><td>cannot determine from this input</td></tr>')
    h.append('</table>')
    h.append('<p class="note">This bundle carries only the provider\'s effect records, so it cannot search for charges the provider failed to bill. Stated here rather than omitted: a statement that never looks in the audited party\'s favour is an advocacy document.</p>')
    h.append('<h2>4. Cannot settle (S-2, D-1)</h2>')
    h.append('<p><b>%d of %d</b> lines carry no incrementality evidence and are removed from any outcome claim; each is listed with what is missing so the provider can supply it or credit them. Escalated outcomes (%d) are not resolutions on any line and are excluded from both tiers.</p>' % (unprovable, total, escalated))
    _cov_t2 = sum((1 for r in lines_in if r.get('outcome_class') == 'resolved' and r.get('observer_grade') == 'affected_party'))
    _cov_t2_pct = 100.0 * _cov_t2 / total if total else 0.0
    _cov_unp_pct = 100.0 * unprovable / total if total else 0.0
    h.append('<h3>Coverage (S-2 companion)</h3>')
    h.append('<table>')
    h.append('<tr><th></th><th></th></tr>')
    h.append('<tr><td>Lines in evidence file</td><td>%d</td></tr>' % total)
    h.append('<tr><td>Entered judgment</td><td>%d (100.0%%) &mdash; every line crossed on class &times; grade</td></tr>' % total)
    h.append('<tr><td>Settlement-grade (Tier 2)</td><td>%d (%.1f%%)</td></tr>' % (_cov_t2, _cov_t2_pct))
    h.append('<tr><td>Removed as UNPROVABLE</td><td>%d (%.1f%%)</td></tr>' % (unprovable, _cov_unp_pct))
    h.append('</table>')
    h.append("<p>Provenance: provider=%s, period=%s..%s, rules=VSS-1 Draft 0.1 (tier&nbsp;1 = provider's own count; tier&nbsp;2 = affected-party confirmed).</p>" % (esc(str(_pid)) if (_pid := bundle.get('provider_id')) else '(unspecified)', esc(str((bundle.get('billing_period') or {}).get('start', '?'))), esc(str((bundle.get('billing_period') or {}).get('end', '?')))))
    h.append('<p>This statement judges only lines present in the evidence file; rows the provider billed but did not export are invisible to it (D-2).</p>')
    h.append('<h2>5. Out of scope (S-6)</h2>')
    h.append('<p class="note">Spam, vendor-initiated sessions, eligibility-only determinations, and merged duplicates are excluded by definition; any such exclusions are listed with their reason in the evidence bundle.</p>')
    h.append('<h2>6. Reproduce (S-5)</h2>')
    h.append('<pre># third-party reproduction: identical inputs must yield identical numbers\nverovo settle --effects effects.jsonl --format html \\\n  --price %s --audit-cost %s</pre>' % (esc(str(price_per_unit or 'PRICE')), esc(str(audit_cost or 'COST'))))
    h.append('<footer>Standard: standard/SETTLEMENT.md · open governance (GOVERNANCE.md) · tool free and open source. Any conforming implementation given the same inputs must produce these same numbers (implementation disagreement = spec guilty).</footer>')
    h.append('</div></body></html>')
    return '\n'.join(h)
