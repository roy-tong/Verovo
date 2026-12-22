"""Financial classification and cross-source economic deduplication helpers (FIX-01 / FIX-02)."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

OVO_PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo")
HUMAN_PHASES = ("supervision", "confirmation", "rework", "acceptance")
_SOURCE_AUTHORITY = {
    "otel": 50, "litellm": 45, "ccusage": 40,
    "ovo-execution-usage": 35, "ovo-capability-usage": 30,
    "ovo-eval": 25, "ovo-task-result": 20,
    "ovo-result-receipt": 15, "ovo-acceptance-record": 10,
}
_VERIFIED_STATUSES = frozenset({"verified", "reconciled", "buyer_verified", "approved", "pass", "closed_verified"})
_PAID_STATUSES = frozenset({"paid", "settled", "disbursed"})


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _dec(value: Any) -> Optional[Decimal]:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        num = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return num if num.is_finite() and num >= 0 else None


def _round4(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def _extract_product(obs: Dict[str, Any]) -> str:
    ext = obs.get("external_ids") if isinstance(obs.get("external_ids"), dict) else {}
    return next((_text(c).lower() for c in (ext.get("product"), ext.get("origin_product"), obs.get("product"))
                 if _text(c).lower() in OVO_PRODUCTS), "")


def _extract_human_effort(obs: Dict[str, Any]) -> Tuple[Decimal, Dict[str, Decimal]]:
    phases = {p: Decimal("0") for p in HUMAN_PHASES}
    raw = obs.get("human_effort_minutes")
    if isinstance(raw, dict):
        total = Decimal("0")
        for p in HUMAN_PHASES:
            val = _dec(raw.get(p))
            if val is not None:
                phases[p] = val
                total += val
        return total, phases
    hm = _dec(obs.get("human_minutes"))
    return (hm if hm is not None else Decimal("0")), phases


def _extract_attempts(obs: Dict[str, Any]) -> Tuple[int, int, int]:
    source = _text(obs.get("source"))
    prov = obs.get("provenance") if isinstance(obs.get("provenance"), dict) else {}
    if isinstance(obs.get("attempts"), dict):
        att = obs["attempts"]
        return int(att.get("count") or 0), int(att.get("retries") or 0), int(att.get("failures") or 0)
    if source == "ovo-capability-usage" and prov.get("candidate_kind") == "attempt_completed":
        retries = int(obs.get("retry_count") or 0)
        failed = 1 if _text(prov.get("execution_status")) in ("failed", "error") or _text(obs.get("error_code")) else 0
        return 1 + retries, retries, failed
    if source in ("litellm", "otel", "ovo-eval"):
        return 1, 0, (1 if _text(prov.get("run_status")) in ("ERROR", "TIMEOUT") else 0)
    return 0, 0, 0


def _acceptance_signal(obs: Dict[str, Any]) -> Optional[str]:
    source = _text(obs.get("source"))
    prov = obs.get("provenance") if isinstance(obs.get("provenance"), dict) else {}
    if source == "ovo-acceptance-record":
        v = _text(prov.get("verdict")).upper()
        return "accepted" if v == "PASS" else ("rejected" if v in ("FAIL", "REJECTED") else None)
    if source == "ovo-execution-usage":
        s = _text(prov.get("acceptance_state")).lower()
        return s if s in ("accepted", "rejected") else None
    if source == "ovo-capability-usage":
        ev = _text(prov.get("event_type")).lower()
        return "accepted" if ev == "delivery.accepted" else ("rejected" if ev == "delivery.rejected" else None)
    if source == "ovo-result-receipt":
        hr, vs = _text(prov.get("human_review")).lower(), _text(prov.get("verification_state")).lower()
        if hr == "approved" or vs in ("accepted", "verified"):
            return "accepted"
        if hr == "rejected" or vs == "rejected":
            return "rejected"
    return None


def _has_verified_invoice_evidence(entry: Dict[str, Any]) -> bool:
    """Return True only when explicit buyer verification status AND independent evidence exist."""
    if entry.get("financialized") is False:
        return False
    status = _text(
        entry.get("verification_status")
        or entry.get("reconciliation_status")
        or entry.get("status")
    ).lower()
    is_verified_flag = entry.get("buyer_verified") is True or entry.get("verified") is True or status in _VERIFIED_STATUSES
    if not is_verified_flag:
        return False
    has_evidence = any(
        _text(entry.get(k))
        for k in (
            "buyer_ledger_ref",
            "reconciliation_ref",
            "evidence_ref",
            "close_report_ref",
            "verified_by",
            "evidence_kind",
            "receipt_proof",
        )
    )
    return has_evidence


def _classify_financial_record(entry: Dict[str, Any], default_ref: str) -> List[Dict[str, Any]]:
    """Classify a financial input into strict claimed / verified / disputed / paid entries."""
    out: List[Dict[str, Any]] = []
    if not isinstance(entry, dict):
        return out

    # 1. Explicit verovo.close-report/1: invoice_total is CLAIMED; verified/disputed/paid are separate
    if _text(entry.get("schema")) == "verovo.close-report/1":
        amounts = entry.get("amounts") or {}
        ccy = _text(amounts.get("currency")).upper()
        if not ccy:
            return out
        prod = _text((entry.get("scope") or {}).get("product")).lower()
        product = prod if prod in OVO_PRODUCTS else "unattributed"
        ref = _text(entry.get("job_id") or entry.get("close_id")) or default_ref
        status = _text(
            entry.get("verification_status")
            or entry.get("reconciliation_status")
            or entry.get("verdict")
            or entry.get("status")
        ).lower()

        inv_total = _dec(amounts.get("invoice_total"))
        if inv_total is not None:
            out.append({
                "product": product,
                "amount": inv_total,
                "currency": ccy,
                "invoice_ref": ref,
                "amount_category": "claimed",
                "financialized": False,
                "verification_status": "vendor_claimed",
            })

        verified_amt = _dec(
            amounts.get("verified_amount")
            if amounts.get("verified_amount") is not None
            else (
                amounts.get("reconciled_amount")
                if amounts.get("reconciled_amount") is not None
                else amounts.get("approved_amount")
            )
        )
        if verified_amt is not None and (entry.get("buyer_verified") is True or status in _VERIFIED_STATUSES):
            out.append({
                "product": product,
                "amount": verified_amt,
                "currency": ccy,
                "invoice_ref": ref,
                "amount_category": "verified",
                "financialized": True,
                "verification_status": status or "verified",
            })

        disputed_amt = _dec(amounts.get("disputed_amount"))
        if disputed_amt is not None and disputed_amt > 0:
            out.append({
                "product": product,
                "amount": disputed_amt,
                "currency": ccy,
                "invoice_ref": ref,
                "amount_category": "disputed",
                "financialized": False,
                "verification_status": "disputed",
            })

        paid_amt = _dec(amounts.get("paid_amount"))
        has_pay_proof = bool(
            _text(entry.get("payment_ref") or amounts.get("payment_ref"))
            or _text(entry.get("payment_status")).lower() in _PAID_STATUSES
            or status in _PAID_STATUSES
        )
        if paid_amt is not None and paid_amt > 0 and has_pay_proof:
            out.append({
                "product": product,
                "amount": paid_amt,
                "currency": ccy,
                "invoice_ref": ref,
                "amount_category": "paid",
                "financialized": True,
                "verification_status": "paid",
            })
        return out

    # 2. General financial/invoice record
    if entry.get("financialized") is False and not _text(entry.get("amount_category")):
        # Explicitly non-financialized record NEVER populates verified_spend_usd
        return out

    prod = _text(entry.get("product")).lower()
    product = prod if prod in OVO_PRODUCTS else "unattributed"
    task_id = _text(entry.get("task_id"))
    ccy = _text(entry.get("currency") or ("USD" if entry.get("amount_usd") is not None else "")).upper()
    ref = _text(entry.get("invoice_ref") or entry.get("charge_id") or entry.get("payment_ref")) or default_ref

    # Support explicit multi-bucket fields on one record
    handled_explicit = False
    for field_name, category in (
        ("claimed_amount_usd", "claimed"),
        ("claimed_amount", "claimed"),
        ("disputed_amount_usd", "disputed"),
        ("disputed_amount", "disputed"),
        ("paid_amount_usd", "paid"),
        ("paid_amount", "paid"),
        ("verified_amount_usd", "verified"),
        ("verified_amount", "verified"),
    ):
        if entry.get(field_name) is not None:
            handled_explicit = True
            val = _dec(entry.get(field_name))
            eff_ccy = "USD" if field_name.endswith("_usd") else (ccy or "USD")
            if val is None or not eff_ccy:
                continue
            if category == "verified" and not _has_verified_invoice_evidence(entry):
                # Downgrade unverified claim to claimed bucket
                out.append({
                    "product": product, "task_id": task_id, "amount": val, "currency": eff_ccy,
                    "invoice_ref": ref, "amount_category": "claimed", "financialized": False,
                    "verification_status": "unverified_claim",
                })
            elif category == "paid" and not (_text(entry.get("payment_ref")) or _text(entry.get("payment_status")).lower() in _PAID_STATUSES):
                out.append({
                    "product": product, "task_id": task_id, "amount": val, "currency": eff_ccy,
                    "invoice_ref": ref, "amount_category": "claimed", "financialized": False,
                    "verification_status": "unproven_payment_claim",
                })
            else:
                out.append({
                    "product": product, "task_id": task_id, "amount": val, "currency": eff_ccy,
                    "invoice_ref": ref, "amount_category": category,
                    "financialized": category in ("verified", "paid"),
                    "verification_status": _text(entry.get("verification_status")) or category,
                })
    if handled_explicit:
        return out

    amt = _dec(entry.get("amount_usd") if entry.get("amount_usd") is not None else entry.get("amount"))
    if amt is None or not ccy:
        return out

    explicit_cat = _text(entry.get("amount_category")).lower()
    if explicit_cat == "disputed":
        category, fin, vstat = "disputed", False, "disputed"
    elif explicit_cat == "paid" and (_text(entry.get("payment_ref")) or _text(entry.get("payment_status")).lower() in _PAID_STATUSES):
        category, fin, vstat = "paid", True, "paid"
    elif explicit_cat == "claimed":
        category, fin, vstat = "claimed", False, "vendor_claimed"
    elif _has_verified_invoice_evidence(entry):
        category, fin, vstat = "verified", True, _text(entry.get("verification_status")) or "verified"
    else:
        # Plain JSON with amount+currency lacks independent buyer verification -> CLAIMED, never VERIFIED!
        category, fin, vstat = "claimed", False, "unverified_claim"

    out.append({
        "product": product,
        "task_id": task_id,
        "amount": amt,
        "currency": ccy,
        "invoice_ref": ref,
        "amount_category": category,
        "financialized": fin,
        "verification_status": vstat,
    })
    return out


def load_verified_invoices(paths: Sequence[str | Path]) -> List[Dict[str, Any]]:
    """Load financial invoice / close-report records with strict evidence classification."""
    invoices: List[Dict[str, Any]] = []
    for raw_path in paths:
        target = Path(raw_path)
        if not target.is_file():
            raise ValueError("verified invoice file not found: %s" % target)
        doc = json.loads(target.read_text(encoding="utf-8-sig"))
        for entry in (doc if isinstance(doc, list) else [doc]):
            invoices.extend(_classify_financial_record(entry, target.name))
    return invoices



def _canonical_economic_key(obs: Dict[str, Any], idx: int) -> Tuple[str, str]:
    """Derive a cross-source canonical economic operation identity key (FIX-01)."""
    ext = obs.get("external_ids") if isinstance(obs.get("external_ids"), dict) else {}
    econ = _text(obs.get("economic_operation_id") or obs.get("operation_id") or ext.get("economic_operation_id"))
    if econ:
        return ("economic_operation", econ)
    charge_id = _text(obs.get("charge_id") or ext.get("charge_id"))
    if charge_id:
        return ("charge", charge_id)
    req_id = _text(obs.get("request_id") or ext.get("request_id"))
    if req_id:
        return ("request", req_id)
    trace_id, span_id = _text(obs.get("trace_id") or ext.get("trace_id")), _text(obs.get("span_id") or ext.get("span_id"))
    if trace_id and span_id:
        return ("span", "%s:%s" % (trace_id, span_id))
    task_id, run_id, att_id = (
        _text(obs.get("task_id")),
        _text(obs.get("run_id")),
        _text(obs.get("attempt_id") or ext.get("attempt_id")),
    )
    if task_id and run_id and att_id:
        return ("attempt", "%s:%s:%s" % (task_id, run_id, att_id))
    src, srec = _text(obs.get("source")), _text(obs.get("source_record_id"))
    if src and srec:
        return ("source_record", "%s:%s" % (src, srec))
    return ("anon", str(idx))


def _deduplicate_observations(
    observations: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate cross-source observations sharing the same economic operation identity."""
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    order: List[Tuple[str, str]] = []
    for idx, obs in enumerate(observations):
        key = _canonical_economic_key(obs, idx)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(obs)

    merged_list: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    duplicates_merged = 0

    for key in order:
        group = grouped[key]
        if len(group) == 1:
            merged_list.append(group[0])
            continue

        duplicates_merged += len(group) - 1
        # Sort by authority descending, then observed_at descending for revision precedence
        ranked = sorted(
            group,
            key=lambda o: (
                _SOURCE_AUTHORITY.get(_text(o.get("source")), 0),
                _text(o.get("observed_at")),
            ),
            reverse=True,
        )
        base = dict(ranked[0])
        base_ext = dict(base.get("external_ids")) if isinstance(base.get("external_ids"), dict) else {}
        base["external_ids"] = base_ext

        # Detect cross-source product or cost attribution conflicts
        products_seen = sorted({_extract_product(o) for o in group if _extract_product(o)})
        if len(products_seen) > 1:
            conflicts.append({
                "code": "product_attribution_conflict",
                "key": "%s:%s" % key,
                "products": products_seen,
                "chosen_product": _extract_product(base) or products_seen[0],
            })

        costs_seen: List[Tuple[str, Decimal, str]] = []
        for o in ranked:
            c = _dec(o.get("cost"))
            if c is not None:
                costs_seen.append((_text(o.get("source")), c, _text(o.get("currency")).upper() or "USD"))
        if costs_seen:
            unique_vals = sorted({(c, ccy) for _, c, ccy in costs_seen})
            if len(unique_vals) > 1:
                conflicts.append({
                    "code": "cost_revision_conflict",
                    "key": "%s:%s" % key,
                    "observed_costs": [
                        {"source": s, "cost": _round4(c), "currency": ccy} for s, c, ccy in costs_seen
                    ],
                    "chosen_cost": _round4(costs_seen[0][1]),
                    "chosen_currency": costs_seen[0][2],
                })
            # Authoritative single cost — NEVER sum across duplicate sources!
            base["cost"] = format(costs_seen[0][1], "f")
            base["currency"] = costs_seen[0][2]
            base["unknown_cost"] = False

        # Merge non-additive quantities by taking max reliable non-null figure (never double-sum)
        in_toks = [int(o.get("input_tokens") or 0) for o in ranked]
        out_toks = [int(o.get("output_tokens") or 0) for o in ranked]
        walls = [_dec(o.get("wall_seconds")) or Decimal("0") for o in ranked]
        base["input_tokens"] = max(in_toks) if in_toks else 0
        base["output_tokens"] = max(out_toks) if out_toks else 0
        base["wall_seconds"] = str(max(walls)) if walls else "0"

        # Merge attempts/retries/failures by max across sources representing the same operation
        att_tuples = [_extract_attempts(o) for o in ranked]
        if any(a > 0 for a, _, _ in att_tuples):
            base["attempts"] = {
                "count": max(a for a, _, _ in att_tuples),
                "retries": max(r for _, r, _ in att_tuples),
                "failures": max(f for _, _, f in att_tuples),
            }

        # Merge human effort by max per phase / max total (never double-sum same operation)
        merged_phases = {p: Decimal("0") for p in HUMAN_PHASES}
        max_hm_total = Decimal("0")
        has_phase_data = False
        for o in ranked:
            hm, ph = _extract_human_effort(o)
            if hm > max_hm_total:
                max_hm_total = hm
            for p in HUMAN_PHASES:
                if ph[p] > merged_phases[p]:
                    merged_phases[p] = ph[p]
                    has_phase_data = True
        if has_phase_data:
            base["human_effort_minutes"] = {p: float(merged_phases[p]) for p in HUMAN_PHASES}
        elif max_hm_total > 0:
            base["human_minutes"] = float(max_hm_total)

        # Fill missing attribution identifiers from sibling sources
        for field in ("task_id", "run_id", "trace_id", "span_id", "request_id", "model"):
            if not _text(base.get(field)):
                for o in ranked[1:]:
                    if _text(o.get(field)):
                        base[field] = o[field]
                        break
        if not _extract_product(base):
            for o in ranked[1:]:
                p = _extract_product(o)
                if p:
                    base_ext["product"] = p
                    break

        # Combine acceptance signals across merged sources (rejected dominates accepted)
        sigs = [_acceptance_signal(o) for o in ranked]
        if "rejected" in sigs:
            base["_merged_acceptance_signal"] = "rejected"
        elif "accepted" in sigs:
            base["_merged_acceptance_signal"] = "accepted"

        base["_merged_sources"] = sorted({_text(o.get("source")) for o in ranked if _text(o.get("source"))})
        merged_list.append(base)

    return merged_list, {
        "raw_observations": len(observations),
        "unique_economic_events": len(merged_list),
        "duplicate_observations_merged": duplicates_merged,
        "summary_detail_overlaps_suppressed": 0,
        "attribution_conflicts": conflicts,
    }


