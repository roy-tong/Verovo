"""Second-cycle billing period carry-forward, PeriodCase comparison, and extended presets.

Standalone CLI::

    python3 -m buyer_ledger.cycle_reuse carry-forward ...
    python3 -m buyer_ledger.cycle_reuse compare ...
    python3 -m buyer_ledger.cycle_reuse presets
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import close as close_mod
from . import presets as presets_mod
from .case_repository import CaseRepository
from .parsing import format_fingerprint
from .period_case import PeriodCase

CYCLE_REUSE_SCHEMA = "verovo.cycle-reuse/1"
PERIOD_COMPARE_SCHEMA = "verovo.period-case-compare/1"
REUSE_BOUNDARY = (
    "Cycle-1 confirmation and PASS verdicts never prove Cycle-2 prices, never "
    "auto-confirm Cycle-2 canonical generation, and never authorize payment. "
    "Expired rate windows or changed rate-card hashes always require explicit "
    "human re-confirmation."
)
COMPARE_BOUNDARY = (
    "Period comparison highlights deltas and rule/mapping drift across two "
    "separate PeriodCase artifacts. When rules or mappings changed, the periods "
    "stand on their own rules and are not a like-for-like trend."
)

_EXTRA_PRESETS: Dict[str, Dict[str, Any]] = {
    "openrouter/usage_csv": {
        "provider": "openrouter", "doc_type": "usage", "tier": "platform_usage", "live_bill_validated": 0,
        "status": "template — header shape per OpenRouter activity export; live_bill_validated=0",
        "file_name": "openrouter-usage.csv",
        "header": ["Date", "Model", "Provider", "Prompt tokens", "Completion tokens", "Total tokens", "Cost (USD)"],
        "spec": {"tier": "platform_usage", "delimiter": ",", "header_row": 0, "skip_rows_containing": [],
                 "columns": {"occurred_at": {"col": "Date"}, "tool": {"col": "Model"}, "quantity": {"col": "Total tokens"},
                             "unit": {"const": "token"}, "description": {"col": "Provider"}}},
        "fixture": ("Date,Model,Provider,Prompt tokens,Completion tokens,Total tokens,Cost (USD)\n"
                    "2026-11-02,anthropic/claude-sonnet-4.5,Anthropic,18000,4500,22500,0.12\n"
                    "2026-11-03,openai/gpt-5,OpenAI,12000,3000,15000,0.09\n"),
    },
    "vertex_gcp/billing_csv": {
        "provider": "vertex_gcp", "doc_type": "billing", "tier": "bill_fact", "live_bill_validated": 0,
        "status": "template — header shape per GCP/Vertex Billing CSV export; live_bill_validated=0",
        "file_name": "vertex-gcp-billing.csv",
        "header": ["Usage start time", "Service description", "SKU description", "Usage amount", "Usage unit", "Cost", "Currency"],
        "spec": {"tier": "bill_fact", "delimiter": ",", "header_row": 0, "skip_rows_containing": [],
                 "columns": {"charged_at": {"col": "Usage start time"}, "description": {"col": "SKU description"},
                             "quantity": {"col": "Usage amount"}, "unit": {"col": "Usage unit"},
                             "amount": {"col": "Cost"}, "currency": {"col": "Currency"}}},
        "fixture": ("Usage start time,Service description,SKU description,Usage amount,Usage unit,Cost,Currency\n"
                    "2026-11-02,Vertex AI,Gemini 2.5 Pro Input Tokens,100000,token,0.125,USD\n"
                    "2026-11-03,Vertex AI,Gemini 2.5 Pro Output Tokens,25000,token,0.250,USD\n"),
    },
    "local_runtime/codex_claude": {
        "provider": "local_runtime", "doc_type": "usage", "tier": "platform_usage", "live_bill_validated": 0,
        "status": "template — Verovo local Codex/Claude runtime rollup CSV; live_bill_validated=0",
        "file_name": "local-runtime-usage.csv",
        "header": ["date", "runtime", "session_id", "model", "input_tokens", "output_tokens", "total_tokens", "exec_count", "retry_count"],
        "spec": {"tier": "platform_usage", "delimiter": ",", "header_row": 0, "skip_rows_containing": [],
                 "columns": {"occurred_at": {"col": "date"}, "agent": {"col": "runtime"}, "tool": {"col": "model"},
                             "quantity": {"col": "total_tokens"}, "unit": {"const": "token"}, "description": {"col": "session_id"}}},
        "fixture": ("date,runtime,session_id,model,input_tokens,output_tokens,total_tokens,exec_count,retry_count\n"
                    "2026-11-02,codex,ses-001,gpt-5,42000,9000,51000,14,1\n"
                    "2026-11-03,claude,ses-002,claude-sonnet-4-5,31000,6200,37200,9,0\n"),
    },
}


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def _raw_sha(path: Path) -> Optional[str]:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None

def _sha_file(path: Path) -> Optional[str]:
    raw = _raw_sha(path)
    return ("sha256:" + raw) if raw else None

def _dec(value: Any) -> Optional[Decimal]:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        num = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return num if num.is_finite() else None

def _money_str(value: Optional[Decimal]) -> Optional[str]:
    return format(value.quantize(Decimal("0.01")), "f") if value is not None else None

def _pct_change(prior: Optional[Decimal], current: Optional[Decimal]) -> Optional[float]:
    return round(float(((current - prior) / prior) * Decimal("100")), 2) if (prior is not None and current is not None and prior != 0) else None

def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _locate_rule_map(prior_dir: Path, prior_job: Dict[str, Any],
                     explicit_path: Optional[str | Path]) -> Optional[Path]:
    if explicit_path is not None:
        return Path(explicit_path) if Path(explicit_path).is_file() else None
    rel = _text(prior_job.get("rule_map"))
    if not rel:
        return None
    scan_path = prior_dir / "intake" / "scan.json"
    if scan_path.is_file():
        try:
            scan = json.loads(scan_path.read_text(encoding="utf-8"))
            cand = Path(_text(scan.get("bundle_root"))) / rel
            if cand.is_file():
                return cand
        except (OSError, json.JSONDecodeError):
            pass
    canonical_rule = prior_dir / "canonical" / "rule-map.json"
    return canonical_rule if canonical_rule.is_file() else None


def _locate_allocation_policy(prior_dir: Path, prior_job: Dict[str, Any],
                              explicit_path: Optional[str | Path]) -> Optional[Path]:
    if explicit_path is not None:
        return Path(explicit_path) if Path(explicit_path).is_file() else None
    candidates = [prior_dir / "allocation-policy.json", prior_dir / "intake" / "allocation-policy.json"]
    if _text(prior_job.get("allocation_policy")):
        candidates.append(prior_dir / _text(prior_job.get("allocation_policy")))
    return next((c for c in candidates if c.is_file()), None)


def _check_policy_window(policy: Dict[str, Any], start, last_day) -> bool:
    window = policy.get("window")
    if not isinstance(window, dict):
        return False
    w_from, w_to = _text(window.get("from") or window.get("start")), _text(window.get("to") or window.get("end"))
    if not w_from or not w_to:
        return False
    try:
        wf, wt = close_mod._iso_date(w_from, "allocation_policy.window.from"), close_mod._iso_date(w_to, "allocation_policy.window.to")
    except close_mod.CloseError:
        return True
    effective_wt = wt - timedelta(days=1) if window.get("to_exclusive") is True else wt
    return wf > start or effective_wt < last_day

def _inspect_rules(rule_path: Optional[Path], start, last_day) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    valid_rules, expired_rules = [], []
    if rule_path is None:
        return valid_rules, expired_rules
    for rule in (json.loads(rule_path.read_text(encoding="utf-8")).get("rules") or []):
        if _text(rule.get("kind")) != "pricing":
            continue
        vf, vt = _text(rule.get("valid_from")), _text(rule.get("valid_to"))
        entry = {"rule_id": _text(rule.get("rule_id")), "version": rule.get("version"),
                 "valid_from": vf or None, "valid_to": vt or None,
                 "unit_price": rule.get("unit_price"), "currency": rule.get("currency")}
        if not vf or not vt:
            entry["reason"] = "missing valid_from/valid_to"
            expired_rules.append(entry)
            continue
        rf, rt = close_mod._iso_date(vf, "rule.valid_from"), close_mod._iso_date(vt, "rule.valid_to")
        if rf <= start and rt >= last_day:
            valid_rules.append(entry)
        else:
            entry["reason"] = "effective window [%s, %s] does not cover [%s, %s]" % (vf, vt, start.isoformat(), last_day.isoformat())
            expired_rules.append(entry)
    return valid_rules, expired_rules


def carry_forward_period(
    prior_case_dir: str | Path,
    new_period_id: str,
    new_case_dir: str | Path,
    *,
    effective_start: str,
    effective_end: str,
    force_reconfirm: bool = False,
    new_rule_map_path: Optional[str | Path] = None,
    new_sources: Optional[List[Dict[str, Any]]] = None,
    allocation_policy_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Carry forward confirmed mappings, contracts/rate cards, and allocation policy to Cycle 2."""
    prior_dir, target_dir, period_id = Path(prior_case_dir), Path(new_case_dir), _text(new_period_id)
    if not period_id:
        raise ValueError("new_period_id must be non-empty")
    start = close_mod._iso_date(effective_start, "effective_start")
    end = close_mod._iso_date(effective_end, "effective_end")
    if start >= end:
        raise ValueError("effective_start must be earlier than effective_end")
    last_day = end - timedelta(days=1)

    prior_job_path = prior_dir / "period-job.json"
    prior_conf_path = prior_dir / "intake" / "mapping-confirmed.json"
    missing_prior = [label for label, ok in (
        ("prior_case_dir", prior_dir.is_dir()),
        ("period-job.json", prior_job_path.is_file()),
        ("intake/mapping-confirmed.json", prior_conf_path.is_file()),
    ) if not ok]
    if missing_prior:
        manifest = {
            "schema": CYCLE_REUSE_SCHEMA, "generated_at": _now_iso(),
            "reuse_status": "blocked_missing_prior", "force_reconfirm": bool(force_reconfirm),
            "new_period": {"period_id": period_id, "from": effective_start, "to": effective_end, "to_exclusive": True},
            "prior_provenance": {"prior_case_id": None, "missing_artifacts": missing_prior},
            "reconfirmation_reasons": ["missing prior artifact(s): " + ", ".join(missing_prior)],
            "invalidated_items": [], "period_job_written": False, "boundary": REUSE_BOUNDARY,
        }
        _write_json(target_dir / "cycle-reuse-manifest.json", manifest)
        return manifest

    prior_job = close_mod.load_period_job(prior_job_path)
    prior_conf = json.loads(prior_conf_path.read_text(encoding="utf-8"))
    if prior_conf.get("schema") != close_mod.MAPPING_CONFIRMED_SCHEMA:
        raise ValueError("prior mapping confirmation must have schema %s" % close_mod.MAPPING_CONFIRMED_SCHEMA)

    prior_rule_info = prior_conf.get("rule_map") if isinstance(prior_conf.get("rule_map"), dict) else {}
    prior_rule_sha_raw = _text(prior_rule_info.get("sha256"))
    rule_path = _locate_rule_map(prior_dir, prior_job, new_rule_map_path)
    current_rule_sha_raw = _raw_sha(rule_path) if rule_path else None
    rate_hash_changed = bool(prior_rule_sha_raw and current_rule_sha_raw and prior_rule_sha_raw != current_rule_sha_raw)
    rule_map_missing = bool(prior_job.get("rule_map") and rule_path is None)
    valid_rules, expired_rules = _inspect_rules(rule_path, start, last_day)
    rate_window_expired = bool(expired_rules)

    policy_path = _locate_allocation_policy(prior_dir, prior_job, allocation_policy_path)
    policy_sha = _sha_file(policy_path) if policy_path else None
    policy_meta, policy_expired = None, False
    if policy_path is not None:
        policy_doc = json.loads(policy_path.read_text(encoding="utf-8"))
        policy_expired = _check_policy_window(policy_doc, start, last_day)
        policy_meta = {
            "ref": policy_path.name, "sha256": policy_sha,
            "policy_id": policy_doc.get("policy_id"), "policy_version": policy_doc.get("policy_version"),
            "state": policy_doc.get("state"), "window_expired": policy_expired,
        }

    reconfirm_reasons: List[str] = []
    invalidated_items: List[Dict[str, Any]] = []
    if force_reconfirm:
        reconfirm_reasons.append("force_reconfirm requested by operator")
    if rate_hash_changed:
        reconfirm_reasons.append("rate card / rule_map SHA-256 changed since prior confirmed cycle")
        invalidated_items.append({"kind": "rate_card_hash_changed",
                                  "prior_sha256": "sha256:" + prior_rule_sha_raw,
                                  "current_sha256": "sha256:" + (current_rule_sha_raw or "")})
    if rate_window_expired:
        reconfirm_reasons.append("%d pricing rule(s) expired for new period [%s, %s)"
                                 % (len(expired_rules), effective_start, effective_end))
        invalidated_items.extend({"kind": "expired_pricing_rule", **exp} for exp in expired_rules)
    if rule_map_missing:
        reconfirm_reasons.append("prior cycle referenced a rule_map that is no longer available")
        invalidated_items.append({"kind": "missing_rule_map", "rule_map": prior_job.get("rule_map")})
    if policy_expired:
        reconfirm_reasons.append("allocation policy effective window does not cover new period")
        invalidated_items.append({"kind": "expired_allocation_policy", **(policy_meta or {})})

    reuse_status = "requires_reconfirmation" if reconfirm_reasons else "reused_valid"
    inherited_sources = (
        copy.deepcopy(new_sources) if new_sources is not None else [
            {"role": s["role"], "path": s["path"],
             "control_domain": ((prior_conf.get("sources") or {}).get(s["role"], {}).get("control_domain")
                                or s.get("control_domain"))}
            for s in (prior_job.get("sources") or [])
        ]
    )
    tz = _text((prior_job.get("period") or {}).get("timezone")) or "UTC"
    new_job: Dict[str, Any] = {
        "schema": close_mod.PERIOD_JOB_SCHEMA, "job_id": period_id,
        "buyer": prior_job.get("buyer", ""), "vendor": prior_job["vendor"], "account": prior_job["account"],
        "buyer_signers": list(prior_job.get("buyer_signers") or []),
        "period": {"from": effective_start, "to": effective_end, "to_exclusive": True, "timezone": tz},
        "currency": prior_job["currency"], "sources": inherited_sources,
        "rule_map": prior_job.get("rule_map"),
        "task_economics_requested": bool(prior_job.get("task_economics_requested")),
        "approved_by": None,
    }
    close_mod._validate_job(copy.deepcopy(new_job))
    new_job_path = target_dir / "period-job.json"
    _write_json(new_job_path, new_job)

    manifest = {
        "schema": CYCLE_REUSE_SCHEMA, "generated_at": _now_iso(),
        "reuse_status": reuse_status, "force_reconfirm": bool(force_reconfirm),
        "new_period": dict(new_job["period"], period_id=period_id),
        "prior_provenance": {
            "prior_case_id": prior_job["job_id"], "prior_period": dict(prior_job["period"]),
            "prior_job_sha256": _sha_file(prior_job_path), "prior_mapping_confirmed_sha256": _sha_file(prior_conf_path),
            "prior_report_sha256": _sha_file(prior_dir / "report" / "report.json"),
            "prior_signoff_sha256": _sha_file(prior_dir / "signoff.json"),
            "prior_rule_map_sha256": ("sha256:" + prior_rule_sha_raw) if prior_rule_sha_raw else None,
            "prior_allocation_policy_sha256": policy_sha,
        },
        "inherited_mapping": {
            "source_schema": prior_conf["schema"], "confirmed_by_in_prior": prior_conf.get("confirmed_by"),
            "confirmed_at_in_prior": prior_conf.get("confirmed_at"), "sources": copy.deepcopy(prior_conf.get("sources") or {}),
            "requires_fresh_human_confirmation": reuse_status != "reused_valid",
        },
        "rate_card": {
            "rule_map_ref": prior_job.get("rule_map"),
            "prior_sha256": ("sha256:" + prior_rule_sha_raw) if prior_rule_sha_raw else None,
            "current_sha256": ("sha256:" + current_rule_sha_raw) if current_rule_sha_raw else None,
            "hash_changed": rate_hash_changed, "window_expired": rate_window_expired,
            "valid_rules": valid_rules, "expired_rules": expired_rules,
        },
        "allocation_policy": policy_meta, "reconfirmation_reasons": reconfirm_reasons,
        "invalidated_items": invalidated_items, "period_job_written": True,
        "period_job_path": "period-job.json", "period_job_sha256": _sha_file(new_job_path), "boundary": REUSE_BOUNDARY,
    }
    _write_json(target_dir / "cycle-reuse-manifest.json", manifest)
    return manifest


def _unit_costs_from_report(report: Optional[Dict[str, Any]],
                            case_dir: Optional[str | Path] = None) -> Dict[str, Optional[Decimal]]:
    if not isinstance(report, dict):
        return {}
    rule_units: Dict[str, str] = {}
    if case_dir is not None:
        rm = Path(case_dir) / "canonical" / "rule-map.json"
        if rm.is_file():
            try:
                for r in (json.loads(rm.read_text(encoding="utf-8")).get("rules") or []):
                    if _text(r.get("rule_id")) and _text(r.get("unit")):
                        rule_units[_text(r["rule_id"])] = _text(r["unit"])
            except (OSError, json.JSONDecodeError):
                pass
    amt_u: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    qty_u: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for line in report.get("line_reconciliation") or []:
        if not line.get("included_in_invoice_total"):
            continue
        unit = _text(line.get("unit")) or rule_units.get(_text(line.get("rule_id"))) or _text(line.get("rule_id")) or "unit"
        qty, amt = _dec(line.get("quantity")), _dec(line.get("amount"))
        if qty is not None and qty > 0 and amt is not None:
            amt_u[unit] += amt
            qty_u[unit] += qty
    return {u: (amt_u[u] / qty_u[u]).quantize(Decimal("0.000001")) for u in sorted(qty_u) if qty_u[u] > 0}


def _diff_mappings(prior_conf: Optional[Dict[str, Any]],
                   curr_conf: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    p_src, c_src = (prior_conf or {}).get("sources") or {}, (curr_conf or {}).get("sources") or {}
    diffs: List[Dict[str, Any]] = []
    for role in sorted(set(p_src) | set(c_src)):
        if role not in p_src:
            diffs.append({"role": role, "change": "added", "current": c_src[role]})
        elif role not in c_src:
            diffs.append({"role": role, "change": "removed", "prior": p_src[role]})
        elif p_src[role] != c_src[role]:
            diffs.append({
                "role": role, "change": "modified",
                "prior_control_domain": p_src[role].get("control_domain"),
                "current_control_domain": c_src[role].get("control_domain"),
                "prior_columns": p_src[role].get("columns"), "current_columns": c_src[role].get("columns"),
            })
    return diffs


def compare_period_cases(prior_case_dir: str | Path,
                         current_case_dir: str | Path) -> Dict[str, Any]:
    """Compare two buyer-ledger PeriodCase directories across spend, disputes, drift & unit costs."""
    p_proj = PeriodCase(prior_case_dir).project(allow_pending=True)
    c_proj = PeriodCase(current_case_dir).project(allow_pending=True)
    p_repo, c_repo = CaseRepository(prior_case_dir), CaseRepository(current_case_dir)
    p_report, c_report = p_repo.read_json("report"), c_repo.read_json("report")
    p_conf, c_conf = p_repo.read_json("confirmation"), c_repo.read_json("confirmation")

    p_ccy, c_ccy = p_proj["identity"]["currency"], c_proj["identity"]["currency"]
    ccy_ok = p_ccy == c_ccy
    p_amt, c_amt = (p_report or {}).get("amounts") or {}, (c_report or {}).get("amounts") or {}
    spend_fields = {
        field: {
            "prior": _money_str(_dec(p_amt.get(field))),
            "current": _money_str(_dec(c_amt.get(field))),
            "delta": _money_str((_dec(c_amt.get(field)) - _dec(p_amt.get(field)))
                                if (ccy_ok and _dec(p_amt.get(field)) is not None and _dec(c_amt.get(field)) is not None) else None),
            "pct_change": _pct_change(_dec(p_amt.get(field)), _dec(c_amt.get(field))) if ccy_ok else None,
        }
        for field in ("invoice_total", "matched_postings", "rule_repriced", "known_adjustments",
                      "open_difference", "credits_applied", "credits_pending")
    }

    def _findings(rep: Optional[Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
        return {(_text(i.get("line_ref")), _text(i.get("kind"))): {
            "line_ref": _text(i.get("line_ref")), "kind": _text(i.get("kind")),
            "amount": i.get("amount"), "detail": i.get("detail"),
        } for i in (rep or {}).get("findings") or []}

    pf, cf = _findings(p_report), _findings(c_report)

    def _unresolved(rep: Optional[Dict[str, Any]], proj: Dict[str, Any]) -> Counter:
        if rep is not None:
            return Counter(_text(i.get("kind")) or "open_item"
                           for i in (rep.get("open_items") or []) if i.get("state", "unresolved") == "unresolved")
        return Counter(_text(i.get("kind")) or "open_item"
                       for i in ((proj.get("review_flow") or {}).get("review_queue") or []))

    pu, cu = _unresolved(p_report, p_proj), _unresolved(c_report, c_proj)
    mapping_diffs = _diff_mappings(p_conf, c_conf)
    p_rhash = (p_report or {}).get("rule_map_hash") or (
        "sha256:" + _text((p_conf or {}).get("rule_map", {}).get("sha256")) if (p_conf or {}).get("rule_map") else None)
    c_rhash = (c_report or {}).get("rule_map_hash") or (
        "sha256:" + _text((c_conf or {}).get("rule_map", {}).get("sha256")) if (c_conf or {}).get("rule_map") else None)
    p_rules = {r.get("rule_id"): r.get("version") for r in ((p_report or {}).get("replay") or {}).get("rule_versions") or p_proj["sources"]["approved_rule_version"]}
    c_rules = {r.get("rule_id"): r.get("version") for r in ((c_report or {}).get("replay") or {}).get("rule_versions") or c_proj["sources"]["approved_rule_version"]}
    rule_diffs = [{"rule_id": rid, "prior_version": p_rules.get(rid), "current_version": c_rules.get(rid)}
                  for rid in sorted(set(p_rules) | set(c_rules)) if p_rules.get(rid) != c_rules.get(rid)]

    p_v, c_v = (p_report or {}).get("verdicts") or {}, (c_report or {}).get("verdicts") or {}
    verdict_changes = {
        vn: {"prior": (p_v.get(vn) or {}).get("status"), "current": (c_v.get(vn) or {}).get("status")}
        for vn in sorted(set(p_v) | set(c_v))
        if (p_v.get(vn) or {}).get("status") != (c_v.get(vn) or {}).get("status")
    }

    p_uc, c_uc = _unit_costs_from_report(p_report, prior_case_dir), _unit_costs_from_report(c_report, current_case_dir)
    unit_deltas = {}
    for unit in sorted(set(p_uc) | set(c_uc)):
        pv, cv = p_uc.get(unit), c_uc.get(unit)
        delta = (cv - pv) if (ccy_ok and pv is not None and cv is not None) else None
        unit_deltas[unit] = {
            "prior_unit_cost": format(pv, "f") if pv is not None else None,
            "current_unit_cost": format(cv, "f") if cv is not None else None,
            "delta": format(delta, "f") if delta is not None else None,
            "pct_change": _pct_change(pv, cv) if ccy_ok else None,
        }
    p_cpao = _dec(((p_report or {}).get("task_economics") or {}).get("cost_per_verified_success"))
    c_cpao = _dec(((c_report or {}).get("task_economics") or {}).get("cost_per_verified_success"))
    cpao_delta = (c_cpao - p_cpao) if (ccy_ok and p_cpao is not None and c_cpao is not None) else None

    def _meta(proj: Dict[str, Any], rep: Optional[Dict[str, Any]], ccy: str) -> Dict[str, Any]:
        return {"case_id": proj["close_case_id"], "vendor": proj["identity"]["vendor_ref"],
                "account": proj["identity"]["buyer_account_ref"]["account"], "currency": ccy,
                "period": proj["identity"]["period_range"], "task_state": proj["c01_status"]["task_state"],
                "has_report": rep is not None, "signoff_state": proj["review_flow"]["signoff_state"]}

    return {
        "schema": PERIOD_COMPARE_SCHEMA, "generated_at": _now_iso(),
        "prior": _meta(p_proj, p_report, p_ccy), "current": _meta(c_proj, c_report, c_ccy),
        "spend": {"currency_compatible": ccy_ok, "prior_currency": p_ccy, "current_currency": c_ccy, "fields": spend_fields},
        "disputed_items": {"prior_count": len(pf), "current_count": len(cf), "delta": len(cf) - len(pf),
                           "new_items": [cf[k] for k in sorted(set(cf) - set(pf))],
                           "cleared_items": [pf[k] for k in sorted(set(pf) - set(cf))],
                           "persisting_items": [cf[k] for k in sorted(set(pf) & set(cf))]},
        "unresolved_anomalies": {"prior_count": sum(pu.values()), "current_count": sum(cu.values()),
                                 "delta": sum(cu.values()) - sum(pu.values()),
                                 "by_kind_delta": {k: cu[k] - pu[k] for k in sorted(set(pu) | set(cu))},
                                 "new_kinds": sorted(set(cu) - set(pu)), "cleared_kinds": sorted(set(pu) - set(cu))},
        "drift": {"mapping_changed": bool(mapping_diffs), "mapping_diffs": mapping_diffs,
                  "rule_map_hash_changed": bool(p_rhash and c_rhash and p_rhash != c_rhash),
                  "prior_rule_map_hash": p_rhash, "current_rule_map_hash": c_rhash,
                  "rule_version_diffs": rule_diffs, "verdict_changes": verdict_changes},
        "unit_cost_deltas": {"by_unit": unit_deltas,
                             "cpao": {"prior": _money_str(p_cpao), "current": _money_str(c_cpao),
                                      "delta": _money_str(cpao_delta), "pct_change": _pct_change(p_cpao, c_cpao) if ccy_ok else None}},
        "boundary": COMPARE_BOUNDARY,
    }


def extended_presets() -> Dict[str, Dict[str, Any]]:
    """Return existing OpenAI/Anthropic presets plus OpenRouter, Vertex/GCP & local runtime."""
    merged: Dict[str, Dict[str, Any]] = {}
    for source_dict in (presets_mod.PRESETS, _EXTRA_PRESETS):
        for name, item in source_dict.items():
            copied = copy.deepcopy(item)
            copied.setdefault("live_bill_validated", 0)
            copied["fingerprint"] = format_fingerprint(copied["file_name"], copied["fixture"])
            merged[name] = copied
    return merged


def apply_extended_preset(store: Any, name: str) -> str:
    """Register any extended preset into a LedgerStore as an approved parse rule."""
    catalog = extended_presets()
    if name not in catalog:
        raise ValueError("unknown preset: %s (available: %s)" % (name, ", ".join(sorted(catalog))))
    preset = catalog[name]
    fp = preset["fingerprint"]
    store.put_parse_rule(fp, preset["spec"], provider=preset["provider"],
                         doc_type=preset["doc_type"], tier=preset["tier"],
                         created_via="preset", golden=[])
    return fp


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="buyer-ledger cycle-reuse")
    sub = parser.add_subparsers(dest="command", required=True)
    p_cf = sub.add_parser("carry-forward")
    for flag, req in (("--prior", True), ("--period-id", True), ("--out", True),
                      ("--start", True), ("--end", True), ("--rule-map", False), ("--allocation-policy", False)):
        p_cf.add_argument(flag, required=req, default=None)
    p_cf.add_argument("--force-reconfirm", action="store_true")
    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("--prior", required=True)
    p_cmp.add_argument("--current", required=True)
    p_pre = sub.add_parser("presets")
    p_pre.add_argument("--name", default="")
    args = parser.parse_args(argv)
    try:
        if args.command == "carry-forward":
            payload = carry_forward_period(
                args.prior, args.period_id, args.out, effective_start=args.start, effective_end=args.end,
                force_reconfirm=args.force_reconfirm, new_rule_map_path=args.rule_map,
                allocation_policy_path=args.allocation_policy)
        elif args.command == "compare":
            payload = compare_period_cases(args.prior, args.current)
        else:
            all_presets = extended_presets()
            if args.name:
                if args.name not in all_presets:
                    raise ValueError("unknown preset: %s" % args.name)
                payload = {args.name: all_presets[args.name]}
            else:
                fields = ("provider", "doc_type", "tier", "live_bill_validated", "status", "header", "fingerprint")
                payload = {"count": len(all_presets), "live_bill_validated": 0,
                           "presets": {k: {f: v[f] for f in fields} for k, v in all_presets.items()}}
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return 0
    except (OSError, ValueError, close_mod.CloseError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
