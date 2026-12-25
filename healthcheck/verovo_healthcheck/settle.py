"""Settlement evidence bundle generator (V2 · settle --bundle).

Produces the **Verovo Dispute Bundle (ADB)** — a verifiable evidence
package for outcome-based billing disputes (VSS-1, standard/SETTLEMENT.md).
The ADB contains: metering policy reference, outcome lines with traceability,
incrementality evidence, and UNPROVABLE disclosures.

Format: single JSON file that can be independently re-computed by a third party.
Machine-readable clause manifest: standard/settlement.manifest.json.
"""

import hashlib
import json
import os
from collections import Counter, defaultdict
import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List

from . import jsonl as jsonl_mod

# Fields required by the effect-confirmed schema (v0.4.4)
_REQUIRED_EFFECT_FIELDS: frozenset = frozenset({
    "effect_id", "operation_id", "outcome_class",
    "observer_grade", "confirmed_at",
})

_KNOWN_OUTCOME_CLASSES: frozenset = frozenset({
    "resolved", "assumed_resolved", "escalated",
    "abandoned", "reopened", "not_outcome",
})

_KNOWN_OBSERVER_GRADES: frozenset = frozenset({
    "self_attested", "affected_party", "third_party_corroborated",
})

_EVIDENCE_LEVELS: frozenset = frozenset({
    "none", "v2_ablation", "v4_holdout",
})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Line-level CSV for finance (F1.6): one row per billed line, pure data,
# no totals row — anything finance needs to sum, they sum themselves.
# ---------------------------------------------------------------------------

_CSV_COLUMNS = [
    "line_id", "conversation_id", "task_id", "outcome_class",
    "observer_grade", "incrementality_evidence",
    "billed_tier1", "settled_tier2", "verdict",
    "unit_price", "amount_billed", "amount_supported", "amount_disputed",
    "confirmed_at", "stability_window_days",
]

_CONVERSATION_ID_KEYS = (
    "conversation_id", "conversation", "intercom_conversation_id",
    "zendesk_ticket_id", "ticket_id",
)


# ---------------------------------------------------------------------------
# Markdown one-pager (VSS-1 · standard/SETTLEMENT.md §2)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# HTML one-pager (VSS-1 · same §2 sections as the markdown, attachable form)
#
# Self-contained: inline CSS only, no scripts, no network resources, no
# external links — the statement must render offline and print cleanly,
# because the person carrying it into a renewal negotiation may open it
# anywhere. Numbers are pinned to statement_markdown by a parity test;
# the two renderers must never drift.
# ---------------------------------------------------------------------------

_HTML_CSS = """\
body{font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;\
color:#1a1a1a;margin:0;padding:32px 16px;background:#fafafa}
.sheet{max-width:760px;margin:0 auto;background:#fff;padding:36px 44px;\
border:1px solid #e3e3e3;border-radius:6px}
h1{font-size:21px;margin:0 0 2px}
.sub{color:#666;font-size:13px;margin-bottom:20px}
table{border-collapse:collapse;width:100%;margin:10px 0 18px;font-size:14px}
td,th{border:1px solid #e0e0e0;padding:7px 10px;text-align:left;vertical-align:top}
th{background:#f5f5f5;font-weight:600;width:38%}
h2{font-size:16px;margin:26px 0 6px;border-bottom:1px solid #e8e8e8;padding-bottom:6px}
p{margin:8px 0}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.note{color:#555;font-size:13.5px}
pre{background:#f6f6f6;border:1px solid #e4e4e4;border-radius:4px;padding:10px 12px;\
overflow-x:auto;font-size:12.5px}
footer{margin-top:26px;color:#777;font-size:12.5px;border-top:1px solid #eee;padding-top:12px}
@media print{body{background:#fff;padding:0}.sheet{border:none;max-width:none;padding:0}}
"""

import types as _types
import importlib as _importlib
from dataclasses import MISSING as _LAZY_DEFAULT
_part_0 = _importlib.import_module('verovo_healthcheck.settle_parts.part_1')
_part_1 = _importlib.import_module('verovo_healthcheck.settle_parts.part_2')
_part_2 = _importlib.import_module('verovo_healthcheck.settle_parts.part_3')
def _bind_local(value,g):
    if not isinstance(value,_types.FunctionType): return value
    fn=_types.FunctionType(value.__code__,g,value.__name__,value.__defaults__,value.__closure__)
    fn.__kwdefaults__=value.__kwdefaults__;fn.__annotations__=dict(getattr(value,'__annotations__',{}));fn.__dict__.update(getattr(value,'__dict__',{}))
    return fn
_g=globals()
for _n in ['_validate_effect', '_build_outcome_line', 'generate_bundle', 'bundle_report']:
    _v=getattr(_part_0,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_0,_n,_v);_g[_n]=_v
for _n in ['settlement_statement', '_conversation_id_of', '_csv_safe', 'settlement_csv', '_sha256_of']:
    _v=getattr(_part_1,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_1,_n,_v);_g[_n]=_v
for _n in ['statement_markdown', 'statement_html']:
    _v=getattr(_part_2,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_2,_n,_v);_g[_n]=_v
del _n, _v
