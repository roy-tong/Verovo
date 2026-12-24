"""First-party period economics (verovo.first-party-period/1).

Split from family_economics to keep every module under the 800-line budget.
Re-exported by family_economics for backward compatibility.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import money
from . import task_economics
from . import execution_usage as execution_usage_bridge

def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _round4(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _first_party_list(value: Any, field: str) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError("%s must be an object or array of objects" % field)
    return list(value)


def _first_party_minor(row: Dict[str, Any], minor_field: str, major_field: str,
                       currency: str, *, signed: bool = False) -> int:
    value = row.get(minor_field)
    if value is not None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("%s must be an integer minor-unit amount" % minor_field)
        result = value
    else:
        raw = row.get(major_field)
        if raw in (None, "") or isinstance(raw, bool):
            raise ValueError("%s or %s is required" % (minor_field, major_field))
        try:
            amount = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("%s must be a finite decimal" % major_field) from exc
        if not amount.is_finite():
            raise ValueError("%s must be a finite decimal" % major_field)
        scaled = amount * (Decimal(10) ** money.minor_units(currency))
        if scaled != scaled.to_integral_value():
            raise ValueError("%s has more precision than the currency minor unit" % major_field)
        result = int(scaled)
    if not signed and result < 0:
        raise ValueError("%s must be non-negative" % minor_field)
    return result


def _first_party_major(value: int, currency: str) -> str:
    amount = Decimal(value) / (Decimal(10) ** money.minor_units(currency))
    return format(amount, "f")


def _first_party_unique(rows: List[Dict[str, Any]], id_field: str) -> List[Dict[str, Any]]:
    result = []
    seen = {}
    for row in rows:
        identity = _text(row.get(id_field))
        if not identity:
            raise ValueError("%s is required" % id_field)
        if identity in seen:
            if seen[identity] != row:
                raise ValueError("%s %r has conflicting content" % (id_field, identity))
            continue
        seen[identity] = row
        result.append(row)
    return result


def analyze_first_party_period(case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != "verovo.first-party-period/1":
        raise ValueError("first-party case schema must be verovo.first-party-period/1")
    if case.get("relationship") != "first_party_operated":
        raise ValueError("first-party case relationship must be first_party_operated")
    case_id = _text(case.get("case_id"))
    currency = _text(case.get("currency")).upper()
    period = case.get("period")
    if not case_id or not currency or not isinstance(period, dict) \
            or not period.get("start") or not period.get("end"):
        raise ValueError("first-party case requires case_id, currency and period.start/end")

    research = _first_party_unique(
        _first_party_list(case.get("askovo_research"), "askovo_research"), "collection_id")
    citations = _first_party_unique(
        _first_party_list(case.get("folovo_citations"), "folovo_citations"), "citation_id")
    adovo_container = case.get("adovo") if isinstance(case.get("adovo"), dict) else {}
    media_input = case.get("adovo_media_spend", adovo_container.get("media_spend"))
    media = _first_party_unique(
        _first_party_list(media_input, "adovo_media_spend"), "spend_export_id")
    usage_input = case.get("execution_usage", adovo_container.get("execution_usage"))
    execution_records = _first_party_list(usage_input, "execution_usage")

    open_items: List[Dict[str, Any]] = []
    cost_items = []
    task_ids = set()
    research_by_source: Dict[str, Dict[str, Any]] = {}
    effective_nodes = set()
    research_total = 0
    research_unknown_cost = 0
    for row in research:
        task_id = _text(row.get("task_id"))
        source_id = _text(row.get("source_id"))
        if not task_id or not source_id:
            raise ValueError("Askovo research rows require task_id and source_id")
        row_currency = _text(row.get("currency")).upper()
        if row_currency != currency:
            raise ValueError("Askovo research currency must match the case currency")
        cost_known = row.get("cost_minor") is not None or row.get("cost") not in (None, "")
        if cost_known:
            amount = _first_party_minor(row, "cost_minor", "cost", currency)
        else:
            amount = 0
            research_unknown_cost += 1
        nodes = row.get("accepted_evidence_node_ids", row.get("effective_evidence_node_ids"))
        if not isinstance(nodes, list) or any(not _text(node) for node in nodes):
            raise ValueError("Askovo research accepted_evidence_node_ids must be a string array")
        nodes = [_text(node) for node in nodes]
        if len(set(nodes)) != len(nodes):
            raise ValueError("Askovo research evidence node IDs must be unique within a collection")
        effective_nodes.update(nodes)
        research_total += amount
        task_ids.add(task_id)
        bucket = research_by_source.setdefault(source_id, {
            "source_id": source_id, "collection_count": 0, "cost_minor": 0,
            "effective_evidence_node_ids": set(),
        })
        bucket["collection_count"] += 1
        bucket["cost_minor"] += amount
        bucket["effective_evidence_node_ids"].update(nodes)
        cost_items.append({
            "cost_id": "askovo:%s" % row["collection_id"],
            "task_id": task_id,
            "amount": _first_party_major(amount, currency) if cost_known else None,
            "currency": currency,
            "source_ref": "askovo.collection:%s" % row["collection_id"],
            "vendor": source_id,
        })

    cited_count = 0
    upstream_cited_count = 0
    citation_unobservable = 0
    for row in citations:
        task_id = _text(row.get("task_id"))
        if not task_id:
            raise ValueError("Folovo citations require task_id")
        task_ids.add(task_id)
        cited = row.get("cited_in_output")
        if cited is True:
            cited_count += 1
            if _text(row.get("evidence_node_id")) in effective_nodes:
                upstream_cited_count += 1
        elif cited is not False:
            citation_unobservable += 1
    if citation_unobservable:
        open_items.append({
            "code": "citation_observation_missing", "status": "open",
            "count": citation_unobservable,
        })

    media_total = 0
    gross_profit_total = 0
    new_customers_total = 0
    cohort_states = set()
    for row in media:
        if row.get("schema") != "adovo.media-spend/1":
            raise ValueError("Adovo spend schema must be adovo.media-spend/1")
        task_id = _text(row.get("task_id"))
        if not task_id or _text(row.get("currency")).upper() != currency:
            raise ValueError("Adovo spend requires task_id and the case currency")
        spend = _first_party_minor(row, "total_media_spend_minor", "total_media_spend", currency)
        profit = _first_party_minor(
            row, "verified_gross_profit_minor", "verified_gross_profit", currency, signed=True)
        new_customers = row.get("verified_new_customers")
        if isinstance(new_customers, bool) or not isinstance(new_customers, int) or new_customers < 0:
            raise ValueError("Adovo verified_new_customers must be a non-negative integer")
        media_total += spend
        gross_profit_total += profit
        new_customers_total += new_customers
        task_ids.add(task_id)
        cohort = _text(row.get("cohort_state")) or "UNKNOWN"
        cohort_states.add(cohort)
        if cohort != "MATURED":
            open_items.append({
                "code": "adovo_cohort_not_matured", "status": "open",
                "spend_export_id": row["spend_export_id"], "cohort_state": cohort,
            })
        cost_items.append({
            "cost_id": "adovo:%s" % row["spend_export_id"],
            "task_id": task_id,
            "amount": _first_party_major(spend, currency),
            "currency": currency,
            "source_ref": "adovo.media-spend:%s" % row["spend_export_id"],
            "vendor": "adovo.media-spend/1",
        })

    if research_unknown_cost:
        open_items.append({
            "code": "askovo_cost_unobserved",
            "status": "open",
            "count": research_unknown_cost,
        })

    if not media:
        open_items.extend([
            {"code": "adovo_media_spend_unobserved", "status": "open"},
            {"code": "adovo_tier3_outcome_unobserved", "status": "open"},
        ])

    for record in execution_records:
        task_ids.add(_text(record.get("task_id")))
    if not task_ids:
        raise ValueError("first-party case has no attributable tasks")
    base_case = {
        "schema_version": "1.0",
        "case_id": case_id,
        "currency": currency,
        "period": period,
        "tasks": [{"task_id": task_id, "type": "first_party_growth"} for task_id in sorted(task_ids)],
        "cost_items": cost_items,
    }
    merged_case = (execution_usage_bridge.merge_case(base_case, execution_records)
                   if execution_records else base_case)
    economics = task_economics.evaluate(merged_case)
    from .family_economics import analyze_family_economics
    execution_report = analyze_family_economics(execution_records)

    research_view = {
        "collection_count": len(research),
        "cost_minor": research_total,
        "cost_status": "partial" if research_unknown_cost else "complete",
        "unobserved_cost_collections": research_unknown_cost,
        "effective_evidence_nodes": len(effective_nodes),
        "cost_per_effective_evidence_minor": (
            int(Decimal(research_total) / Decimal(len(effective_nodes)) + Decimal("0.5"))
            if effective_nodes and not research_unknown_cost else None
        ),
        "status": "partial" if research_unknown_cost else "measured" if effective_nodes else "cannot_estimate",
        "by_source": [{
            "source_id": source_id,
            "collection_count": bucket["collection_count"],
            "cost_minor": bucket["cost_minor"],
            "effective_evidence_nodes": len(bucket["effective_evidence_node_ids"]),
        } for source_id, bucket in sorted(research_by_source.items())],
    }
    content_view = {
        "citation_records": len(citations),
        "cited_in_output": cited_count,
        "upstream_research_citations": upstream_cited_count,
        "citation_observation_status": "partial" if citation_unobservable else "observed",
    }
    adovo_view = {
        "spend_exports": len(media),
        "media_spend_minor": media_total,
        "first_party_tier3_gross_profit_minor": gross_profit_total,
        "verified_new_customers": new_customers_total,
        "nc_cac_minor": (
            int(Decimal(media_total) / Decimal(new_customers_total) + Decimal("0.5"))
            if new_customers_total else None
        ),
        "poas": (
            _round4(Decimal(gross_profit_total) / Decimal(media_total))
            if media_total else None
        ),
        "cohort_states": sorted(cohort_states),
        "status": "measured" if media and cohort_states == {"MATURED"} else "partial",
    }
    if media and not new_customers_total:
        open_items.append({"code": "adovo_new_customer_denominator_zero", "status": "open"})
    if research and not effective_nodes:
        open_items.append({"code": "askovo_effective_evidence_denominator_zero", "status": "open"})

    return {
        "schema": "verovo.first-party-period-result/1",
        "case_id": case_id,
        "generated_at": _now_iso(),
        "relationship": "first_party_operated",
        "independent_audit": False,
        "synthetic": bool(case.get("synthetic")),
        "currency": currency,
        "period": period,
        "askovo_research": research_view,
        "folovo_content": content_view,
        "adovo_outcome": adovo_view,
        "task_economics": economics,
        "execution_economics": execution_report,
        "open_items": open_items,
        "boundary": (
            "First-party operated evidence is not an independent audit. Tier-3 gross profit, "
            "media spend and research collection cost remain separate from buyer-verified outcomes; "
            "zero denominators are cannot_estimate, never zero percent."
        ),
    }
