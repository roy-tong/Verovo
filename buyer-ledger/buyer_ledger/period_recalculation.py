"""Buyer-side replay of Adovo periods with independent arithmetic, eligibility and revision gates."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

SCHEMA = "verovo.period-recalculation/1"
_VOLATILE = {"created_at", "spend_export_id", "probed_at"}
_INFORMATIONAL_ISSUES = {"duplicate_balance_transaction", "unknown_first_order"}


def _semantic(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _semantic(v) for k, v in value.items() if k not in _VOLATILE}
    if isinstance(value, list):
        return [_semantic(item) for item in value]
    return value


def _digest(value: Any) -> str:
    raw = json.dumps(_semantic(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _minor(line: Mapping[str, Any], field: str) -> int:
    value = line.get(field, 0)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("%s must be an integer minor amount" % field)
    return value


def _media(document: Mapping[str, Any]) -> Mapping[str, Any]:
    media = document.get("media_spend") if isinstance(document.get("media_spend"), dict) else document
    if media.get("schema") != "adovo.media-spend/1":
        raise ValueError("expected adovo.media-spend/1 or an Adovo economics bundle")
    return media


def _identity(line: Mapping[str, Any]) -> str:
    existing = str(line.get("order_key") or "")
    if existing:
        return existing
    return "%s\x1f%s\x1f%s" % (
        line.get("merchant_id") or "default",
        line.get("storefront_platform") or "unknown",
        line.get("order_id") or "",
    )


def _replay(media: Mapping[str, Any]) -> Dict[str, Any]:
    currency = str(media.get("currency") or "").upper()
    if len(currency) != 3:
        raise ValueError("a three-letter currency is required")
    lines = media.get("order_lines")
    if not isinstance(lines, list):
        return {
            "verdict": "UNPROVABLE", "currency": currency, "lines": [],
            "errors": [{"code": "order_lines_missing", "detail": "Buyer replay requires order-level inputs."}],
            "computed_gross_profit_minor": None, "computed_new_customer_profit_minor": None,
            "computed_new_customers": None, "reported_gross_profit_minor": _minor(media, "verified_gross_profit_minor"),
            "difference_minor": None, "pending_customer_contribution_minor": None,
        }
    rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    seen = set()
    total_profit = 0
    new_customer_profit = 0
    pending_customer_profit = 0
    new_customers = 0
    for raw in lines:
        line = dict(raw)
        order_id = str(line.get("order_id") or "")
        order_key = _identity(line)
        if not order_id or order_key.endswith("\x1f"):
            errors.append({"code": "order_id_missing", "detail": "Every order line needs a stable order_id."})
            continue
        if order_key in seen:
            errors.append({"code": "duplicate_order_identity", "order_key": order_key, "detail": "Buyer replay refuses to suppress a duplicate identity."})
            continue
        seen.add(order_key)
        gross = _minor(line, "gross_paid_minor")
        refund = _minor(line, "refunded_minor")
        chargeback = _minor(line, "chargeback_minor")
        cogs = _minor(line, "cogs_minor")
        shipping = _minor(line, "shipping_cost_minor")
        fee = _minor(line, "gateway_fee_minor")
        net = gross - refund - chargeback
        contribution = net - cogs - shipping - fee
        line_errors = []
        if net != _minor(line, "net_cash_minor"):
            line_errors.append("net_cash_minor")
        if contribution != _minor(line, "contribution_minor"):
            line_errors.append("contribution_minor")
        if line_errors:
            errors.append({"code": "line_formula_mismatch", "order_key": order_key, "fields": line_errors, "computed_net_cash_minor": net, "computed_contribution_minor": contribution})
        first_order = line.get("is_first_order")
        if first_order not in (True, False, None) or isinstance(first_order, int) and not isinstance(first_order, bool):
            errors.append({"code": "first_order_fact_invalid", "order_key": order_key, "detail": "is_first_order must be true, false or null."})
            first_order = None
        computed_include_verified = first_order is not False
        computed_include_new = first_order is True
        computed_is_new = first_order is True and net > 0
        include_verified = line.get("included_in_verified_profit")
        include_new = line.get("included_in_new_customer_profit")
        is_new = line.get("verified_new_customer")
        if not isinstance(include_verified, bool) or not isinstance(include_new, bool) or not isinstance(is_new, bool):
            errors.append({"code": "profit_scope_missing", "order_key": order_key, "detail": "Profit and new-customer scopes must be explicit booleans."})
        elif (include_verified, include_new, is_new) != (computed_include_verified, computed_include_new, computed_is_new):
            errors.append({
                "code": "order_qualification_mismatch",
                "order_key": order_key,
                "reported": {"included_in_verified_profit": include_verified, "included_in_new_customer_profit": include_new, "verified_new_customer": is_new},
                "computed": {"included_in_verified_profit": computed_include_verified, "included_in_new_customer_profit": computed_include_new, "verified_new_customer": computed_is_new},
            })
        if computed_include_verified:
            total_profit += contribution
        if computed_include_new:
            new_customer_profit += contribution
        if first_order is None:
            pending_customer_profit += contribution
        if computed_is_new:
            new_customers += 1
        rows.append({
            "order_id": order_id,
            "order_key": order_key,
            "merchant_id": str(line.get("merchant_id") or "default"),
            "storefront_platform": str(line.get("storefront_platform") or "unknown"),
            "computed_net_cash_minor": net,
            "computed_contribution_minor": contribution,
            "included_in_verified_profit": computed_include_verified,
            "included_in_new_customer_profit": computed_include_new,
            "is_first_order": first_order,
            "verified_new_customer": computed_is_new,
            "maturity_state": str(line.get("maturity_state") or "UNKNOWN"),
            "issue_codes": sorted({str(code) for code in line.get("issue_codes") or []}),
            "input_digest": str(line.get("input_digest") or ""),
        })
    reported = _minor(media, "verified_gross_profit_minor")
    reported_new = media.get("verified_new_customers")
    if isinstance(reported_new, bool) or not isinstance(reported_new, int):
        errors.append({"code": "reported_new_customers_invalid", "detail": "verified_new_customers must be an integer."})
    elif reported_new != new_customers:
        errors.append({"code": "new_customer_total_mismatch", "reported": reported_new, "computed": new_customers})
    difference = total_profit - reported
    if difference:
        errors.append({"code": "profit_total_mismatch", "reported": reported, "computed": total_profit, "difference_minor": difference})
    reported_nc = media.get("verified_new_customer_profit_minor", new_customer_profit)
    if isinstance(reported_nc, bool) or not isinstance(reported_nc, int) or reported_nc != new_customer_profit:
        errors.append({"code": "new_customer_profit_mismatch", "reported": reported_nc, "computed": new_customer_profit})
    reported_pending = media.get("pending_customer_contribution_minor", pending_customer_profit)
    if isinstance(reported_pending, bool) or not isinstance(reported_pending, int) or reported_pending != pending_customer_profit:
        errors.append({"code": "pending_contribution_mismatch", "reported": reported_pending, "computed": pending_customer_profit})
    return {
        "verdict": "FAIL" if errors else "PASS",
        "currency": currency,
        "lines": rows,
        "errors": errors,
        "computed_gross_profit_minor": total_profit,
        "computed_new_customer_profit_minor": new_customer_profit,
        "computed_new_customers": new_customers,
        "reported_gross_profit_minor": reported,
        "difference_minor": difference,
        "pending_customer_contribution_minor": pending_customer_profit,
    }


def _eligibility(media: Mapping[str, Any], replay: Mapping[str, Any]) -> Dict[str, Any]:
    open_items = []
    for line in replay["lines"]:
        reasons = []
        if line["maturity_state"] != "MATURED":
            reasons.append("cohort_" + line["maturity_state"].lower())
        reasons.extend(code for code in line["issue_codes"] if code not in _INFORMATIONAL_ISSUES)
        if reasons:
            open_items.append({"order_key": line["order_key"], "reasons": sorted(set(reasons)), "contribution_minor": line["computed_contribution_minor"]})
    cohort = str(media.get("cohort_state") or "MATURED")
    if cohort != "MATURED" and not open_items:
        open_items.append({"order_key": "", "reasons": ["cohort_" + cohort.lower()], "contribution_minor": replay["computed_gross_profit_minor"]})
    return {
        "verdict": "UNPROVABLE" if open_items else "PASS",
        "cohort_state": cohort,
        "open_items": open_items,
        "open_contribution_minor": sum(int(item["contribution_minor"] or 0) for item in open_items),
        "pending_customer_contribution_minor": replay["pending_customer_contribution_minor"],
    }


def _acceptance(
    lines: List[Dict[str, Any]],
    acceptance: Optional[Mapping[str, Any]],
    eligibility: Mapping[str, Any],
    media: Mapping[str, Any],
    settlement_ready: bool,
) -> Dict[str, Any]:
    decisions = acceptance or {}
    rows = []
    rejected = 0
    pending = 0
    accepted_profit = 0
    id_counts = Counter(line["order_id"] for line in lines)
    expected_binding = {
        "ledger_id": str(media.get("ledger_id") or ""),
        "ledger_revision": media.get("ledger_revision"),
        "period_id": str(media.get("period_id") or ""),
        "account_id": str(media.get("account_id") or ""),
    }
    for line in lines:
        value = decisions.get(line["order_key"])
        basis = "order_key"
        if value is None and id_counts[line["order_id"]] == 1:
            value = decisions.get(line["order_id"])
            basis = "order_id"
        if value is None and id_counts[line["order_id"]] > 1 and line["order_id"] in decisions:
            value = "UNPROVABLE"
            basis = "ambiguous_order_id"
        binding_errors = []
        if isinstance(value, dict):
            for field, expected in expected_binding.items():
                if field in value and value[field] != expected:
                    binding_errors.append(field + "_mismatch")
            value = value.get("status")
        status = str(value or "UNPROVABLE").upper()
        if status not in ("ACCEPTED", "REJECTED", "PENDING", "UNPROVABLE"):
            raise ValueError("invalid buyer acceptance status %r" % status)
        if binding_errors and status == "ACCEPTED":
            status = "UNPROVABLE"
        if status == "REJECTED":
            rejected += 1
        if status != "ACCEPTED":
            pending += 1
        if status == "ACCEPTED" and line["included_in_new_customer_profit"]:
            accepted_profit += line["computed_contribution_minor"]
        rows.append({"order_key": line["order_key"], "order_id": line["order_id"], "status": status, "identity_basis": basis, "binding_errors": binding_errors, **expected_binding})
    verdict = "FAIL" if rejected else ("UNPROVABLE" if pending or not lines or not settlement_ready else "PASS")
    complete = not pending and bool(lines) and eligibility["verdict"] == "PASS" and settlement_ready
    return {
        "verdict": verdict,
        "rows": rows,
        "accepted_orders": len(lines) - pending,
        "rejected_orders": rejected,
        "open_orders": pending,
        "accepted_contribution_minor": accepted_profit if complete else None,
        "settlement_ready": complete,
        "independence": "buyer_controlled" if acceptance is not None else "missing",
    }


def _comparability(current: Mapping[str, Any], previous: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if previous is None:
        return {"verdict": "NOT_APPLICABLE", "reason": "initial_baseline"}
    reasons = []
    for field in ("period_id", "account_id", "currency", "minor_unit"):
        old = previous.get(field)
        new = current.get(field)
        if field == "minor_unit":
            old = 2 if old is None else old
            new = 2 if new is None else new
        if old != new:
            reasons.append(field + "_mismatch")
    if current.get("supersedes_ledger_id") != previous.get("ledger_id"):
        reasons.append("parent_revision_mismatch")
    old_revision = previous.get("ledger_revision")
    new_revision = current.get("ledger_revision")
    if not isinstance(old_revision, int) or not isinstance(new_revision, int):
        reasons.append("revision_missing")
    elif new_revision <= old_revision:
        reasons.append("stale_revision")
    elif new_revision != old_revision + 1:
        reasons.append("missing_intermediate_revision")
    return {"verdict": "UNPROVABLE" if reasons else "PASS", "reasons": reasons}


def _changes(current: Mapping[str, Any], previous: Mapping[str, Any]) -> List[Dict[str, Any]]:
    old_lines = {line["order_key"]: line for line in previous["lines"]}
    new_lines = {line["order_key"]: line for line in current["lines"]}
    changes = []
    for key in sorted(set(old_lines) | set(new_lines)):
        old = old_lines.get(key)
        new = new_lines.get(key)
        old_value = old["computed_contribution_minor"] if old and old["included_in_verified_profit"] else 0
        new_value = new["computed_contribution_minor"] if new and new["included_in_verified_profit"] else 0
        qualification_changed = bool(old and new and (
            old["included_in_verified_profit"] != new["included_in_verified_profit"]
            or old["included_in_new_customer_profit"] != new["included_in_new_customer_profit"]
            or old["maturity_state"] != new["maturity_state"]
        ))
        if old and new and old_value == new_value and not qualification_changed:
            continue
        changes.append({
            "order_key": key,
            "order_id": (new or old)["order_id"],
            "change_kind": "added" if old is None else ("removed" if new is None else "changed"),
            "previous_contribution_minor": old["computed_contribution_minor"] if old else None,
            "current_contribution_minor": new["computed_contribution_minor"] if new else None,
            "delta_contribution_minor": new_value - old_value,
        })
    return changes


def recalculate_period(
    current_document: Mapping[str, Any],
    *,
    previous_document: Optional[Mapping[str, Any]] = None,
    buyer_acceptance: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    current_media = _media(current_document)
    current = _replay(current_media)
    previous_media = _media(previous_document) if previous_document is not None else None
    previous = _replay(previous_media) if previous_media is not None else None
    eligibility = _eligibility(current_media, current)
    comparability = _comparability(current_media, previous_media)
    arithmetic_ready = current["verdict"] == "PASS" and (previous is None or previous["verdict"] == "PASS")
    comparable = comparability["verdict"] in ("PASS", "NOT_APPLICABLE") and arithmetic_ready
    delivery = _acceptance(current["lines"], buyer_acceptance, eligibility, current_media, comparable)
    delta = None
    changes = []
    if comparability["verdict"] == "PASS" and previous and arithmetic_ready:
        delta = current["computed_gross_profit_minor"] - previous["computed_gross_profit_minor"]
        changes = _changes(current, previous)
    verdict = "FAIL" if "FAIL" in (current["verdict"], delivery["verdict"], (previous or {}).get("verdict")) else (
        "UNPROVABLE" if "UNPROVABLE" in (current["verdict"], eligibility["verdict"], delivery["verdict"], comparability["verdict"], (previous or {}).get("verdict")) else "PASS"
    )
    financial_fail = current["verdict"] == "FAIL" or (previous or {}).get("verdict") == "FAIL"
    rejected = delivery["verdict"] == "FAIL"
    requires_resettlement = financial_fail or rejected or (comparable and delta is not None and delta != 0)
    withdrawal = financial_fail or rejected or eligibility["verdict"] == "UNPROVABLE" or comparability["verdict"] == "UNPROVABLE" or (previous or {}).get("verdict") == "UNPROVABLE" or (delta is not None and delta < 0)
    result = {
        "schema": SCHEMA,
        "recalculation_id": "prc_" + _digest({"current": current_media, "previous": previous_media, "acceptance": buyer_acceptance})[:20],
        "period_id": str(current_media.get("period_id") or ""),
        "account_id": str(current_media.get("account_id") or ""),
        "minor_unit": current_media.get("minor_unit", 2),
        "ledger_revision": current_media.get("ledger_revision"),
        "current_ledger_id": str(current_media.get("ledger_id") or ""),
        "previous_ledger_id": str((previous_media or {}).get("ledger_id") or current_media.get("supersedes_ledger_id") or ""),
        "currency": current["currency"],
        "verdict": verdict,
        "financial_recalculation": current,
        "previous_financial_recalculation": previous,
        "settlement_eligibility": eligibility,
        "delivery_acceptance": delivery,
        "comparability": comparability,
        "order_changes": changes,
        "profit_delta_minor": delta,
        "requires_resettlement": requires_resettlement,
        "recommendation_withdrawal_required": withdrawal,
        "external_action_executed": False,
        "boundary": "Arithmetic, settlement eligibility, buyer acceptance and period comparability are independent; no payment, refund or budget action is executed.",
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    result["source"] = {
        "product": "verovo",
        "source_ref": result["current_ledger_id"],
        "previous_ref": result["previous_ledger_id"],
        "current_digest": _digest(current_media),
        "previous_digest": _digest(previous_media) if previous_media is not None else "",
    }
    return result
