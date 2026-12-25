from __future__ import annotations
from collections import defaultdict
import os
from typing import Dict, List, Tuple
from verovo_healthcheck.model import CheckResult, Evidence, Finding, Overview, RetryChain, SessionRecord
from dataclasses import MISSING as _LAZY_DEFAULT

def run_checks(sessions: List[SessionRecord], window_label: str, audit_mode: bool=False):
    ov = build_overview(sessions, window_label)
    checks = [check_duplicate_records(sessions), check_retry_amplification(sessions), check_tool_error_runs(sessions), check_operation_resolution_coverage(sessions)]
    if audit_mode:
        checks.extend([check_cache_accounting_cross_check(sessions), check_token_accounting_stability(sessions)])
    coverage = coverage_findings(ov)
    ranked = []
    for c in checks:
        for f in c.findings:
            if f.severity == 'finding':
                ranked.append((c.check_id, f))
    for f in coverage:
        ranked.append(('COV', f))
    top3 = [f for (_cid, f) in ranked[:3]]
    return (ov, checks, coverage, top3)
