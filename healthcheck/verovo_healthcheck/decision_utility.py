"""Held-out decision utility.

Compares pre-declared selection strategies on the same tasks. The output keeps
success, complete cost, rework, latency and budget overrun separate, reports a
Pareto frontier, and records whether a real choice changed. Costs per verified
success are undefined when a strategy has no accepted task.

This is an offline evaluation. It never routes traffic or changes production
configuration.
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import experiment_runner

SCHEMA = "verovo.decision-utility/1"


class DecisionUtilityError(ValueError):
    pass


def _bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "success", "succeeded"):
        return True
    if text in ("0", "false", "no", "failure", "failed", ""):
        return False
    raise DecisionUtilityError("%s must be a boolean" % field)


def _dec(value: Any, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise DecisionUtilityError("%s must be a finite number" % field) from exc
    if not number.is_finite() or number < 0:
        raise DecisionUtilityError("%s must be a non-negative finite number" % field)
    return number


def load_case(path) -> Dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DecisionUtilityError("cannot read decision utility case: %s" % exc) from exc
    if not isinstance(document, dict):
        raise DecisionUtilityError("decision utility case must be an object")
    return document


def _summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    accepted = sum(1 for row in rows if row["success"])
    total_cost = sum((row["cost"] for row in rows), Decimal("0"))
    rework = sum((row["rework_minutes"] for row in rows), Decimal("0"))
    latency = sum((row["latency_seconds"] for row in rows), Decimal("0"))
    overrun = sum((row["budget_overrun"] for row in rows), Decimal("0"))
    return {
        "tasks": n,
        "accepted": accepted,
        "success_rate": round(accepted / n, 6) if n else None,
        "total_cost": str(total_cost),
        "cost_per_task": str(total_cost / n) if n else None,
        "cost_per_verified_success": str(total_cost / accepted) if accepted else None,
        "rework_minutes_total": str(rework),
        "latency_seconds_total": str(latency),
        "budget_overrun_total": str(overrun),
        "budget_overrun_rate": round(float(overrun) / float(total_cost), 6) if total_cost else None,
    }


def _dominates(left: Dict[str, Any], right: Dict[str, Any]) -> bool:
    if left["success_rate"] is None or right["success_rate"] is None:
        return False
    if left["cost_per_verified_success"] is None or right["cost_per_verified_success"] is None:
        return False
    left_cost = Decimal(left["cost_per_verified_success"])
    right_cost = Decimal(right["cost_per_verified_success"])
    return (left["success_rate"] >= right["success_rate"] and left_cost <= right_cost
            and (left["success_rate"] > right["success_rate"] or left_cost < right_cost))


def evaluate(case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != SCHEMA:
        raise DecisionUtilityError("case schema must be %s" % SCHEMA)
    raw_strategies = case.get("strategies")
    if not isinstance(raw_strategies, dict) or len(raw_strategies) < 2:
        raise DecisionUtilityError("strategies must contain at least two strategy arrays")
    strategies: Dict[str, List[Dict[str, Any]]] = {}
    task_sets = {}
    for name, raw_rows in raw_strategies.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(raw_rows, list) or not raw_rows:
            raise DecisionUtilityError("each strategy must name a non-empty task array")
        rows = []
        seen = set()
        for index, raw in enumerate(raw_rows):
            if not isinstance(raw, dict):
                raise DecisionUtilityError("strategy %s row %d must be an object" % (name, index))
            task_id = str(raw.get("task_id") or "").strip()
            if not task_id:
                raise DecisionUtilityError("strategy %s row %d needs task_id" % (name, index))
            if task_id in seen:
                raise DecisionUtilityError("strategy %s has duplicate task_id %s" % (name, task_id))
            seen.add(task_id)
            rows.append({
                "task_id": task_id,
                "success": _bool(raw.get("success"), "success"),
                "cost": _dec(raw.get("cost"), "cost"),
                "rework_minutes": _dec(raw.get("rework_minutes", "0"), "rework_minutes"),
                "latency_seconds": _dec(raw.get("latency_seconds", "0"), "latency_seconds"),
                "budget_overrun": _dec(raw.get("budget_overrun", "0"), "budget_overrun"),
            })
        strategies[name] = rows
        task_sets[name] = {row["task_id"] for row in rows}
    baseline_ids = next(iter(task_sets.values()))
    if any(ids != baseline_ids for ids in task_sets.values()):
        raise DecisionUtilityError("all strategies must cover the same task_ids")

    summaries = {name: _summary(rows) for name, rows in strategies.items()}
    frontier = []
    for name, summary in summaries.items():
        if not any(_dominates(other, summary) for other_name, other in summaries.items() if other_name != name):
            frontier.append(name)
    recommended = frontier[0] if len(frontier) == 1 else None
    prior = str(case.get("prior_choice") or "").strip()
    actual = str(case.get("actual_choice") or "").strip()
    decision_changed = (prior != actual) if prior and actual else None
    return {
        "schema": SCHEMA,
        "currency": str(case.get("currency") or ""),
        "baseline_strategy": str(case.get("baseline_strategy") or ""),
        "strategies": summaries,
        "pareto_frontier": frontier,
        "recommended": recommended,
        "status": "determined" if recommended else "inconclusive",
        "decision": {
            "prior_choice": prior or None,
            "actual_choice": actual or None,
            "decision_changed": decision_changed,
        },
        "boundary": (
            "Offline held-out comparison only. A strategy is recommended only when it dominates on both "
            "success and cost per verified success. The result does not execute routing, prove production "
            "preference or turn a cost difference into realized savings."
        ),
    }


def render(payload: Dict[str, Any]) -> str:
    lines = [
        "# Decision utility — %s" % payload["status"],
        "",
        "| strategy | success | cost / task | cost / verified success | rework min | overrun |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, summary in payload["strategies"].items():
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            name,
            "%.1f%%" % (summary["success_rate"] * 100) if summary["success_rate"] is not None else "n/a",
            summary["cost_per_task"] or "n/a",
            summary["cost_per_verified_success"] or "n/a",
            summary["rework_minutes_total"],
            summary["budget_overrun_total"],
        ))
    lines.extend([
        "",
        "- Pareto frontier: %s" % ", ".join(payload["pareto_frontier"]),
        "- Recommended: %s" % (payload["recommended"] or "INCONCLUSIVE"),
        "- Prior choice: %s; actual choice: %s; changed: %s" % (
            payload["decision"]["prior_choice"],
            payload["decision"]["actual_choice"],
            payload["decision"]["decision_changed"]),
        "",
        "## Boundary",
        "",
        payload["boundary"],
    ])
    return "\n".join(lines) + "\n"


SAMPLING_DIAGNOSIS_SCHEMA = "verovo.sampling-diagnosis/1"


def _selected_slot(row):
    selected = str(row.get("selected_candidate_id") or "").strip()
    order = row.get("presentation_order")
    if not selected or not isinstance(order, dict) or selected not in order:
        return None
    slot = order[selected]
    if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
        raise DecisionUtilityError("presentation_order must contain 1-based integer slots")
    return slot


def _returned_candidates(row):
    raw = row.get("returned_candidates")
    if raw is None:
        raw = row.get("retrieved_candidate_ids")
    if not isinstance(raw, list):
        raise DecisionUtilityError("merge ablation requires returned_candidates or retrieved_candidate_ids")
    result = []
    for index, item in enumerate(raw):
        if isinstance(item, str) and item.strip():
            result.append({"candidate_id": item.strip(), "_input_index": index})
        elif isinstance(item, dict) and str(item.get("candidate_id") or "").strip():
            result.append({**item, "_input_index": index})
        else:
            raise DecisionUtilityError("returned candidates need stable candidate_id values")
    return result


def _merge_retained(row, quota, dedup_strategy):
    candidates = _returned_candidates(row)
    merged_order = row.get("merged_context_order") or row.get("presentation_order") or {}
    ordered = sorted(candidates, key=lambda item: (
        merged_order.get(item["candidate_id"], len(candidates) + 1), item["_input_index"]))
    retained = []
    seen = set()
    for item in ordered:
        key = item.get(dedup_strategy)
        if dedup_strategy != "candidate_id" and not key:
            key = "unobservable:%s" % item["candidate_id"]
        if key in seen:
            continue
        seen.add(key)
        retained.append(item["candidate_id"])
        if len(retained) >= quota:
            break
    return retained


def sampling_diagnosis(decisions, *, slot_sample_rate=0.15, merge_quotas=(1, 3, 5),
                       dedup_strategies=("candidate_id", "content_fingerprint", "same_origin_cluster"),
                       seed=20261223):
    rows = list(decisions or [])
    if not rows:
        raise DecisionUtilityError("sampling diagnosis requires decisions")
    slot_rows = [
        row for row in rows
        if isinstance(row.get("presented_candidate_ids"), list)
        and row["presented_candidate_ids"]
        and isinstance(row.get("presentation_order"), dict)
        and row["presentation_order"]
    ]
    plan = (experiment_runner.plan_slot_permutations(
        slot_rows, sample_rate=slot_sample_rate, seed=seed) if slot_rows else {
            "sample_rate": slot_sample_rate, "sample_count": 0,
            "population_count": 0, "seed": seed, "interventions": [], "controls": [],
        })
    original_by_id = {
        str(row.get("decision_id")): row for row in rows
    }
    baseline_first = 0
    baseline_observed = 0
    permuted_first = 0
    permuted_observed = 0
    same_candidate = 0
    candidate_observed = 0
    for intervention in plan["interventions"]:
        original = original_by_id[str(intervention.get("source_decision_id"))]
        baseline_slot = _selected_slot(original)
        if baseline_slot is not None:
            baseline_observed += 1
            baseline_first += int(baseline_slot == 1)
        observed = original.get("permutation_observation")
        if not isinstance(observed, dict):
            continue
        permuted_slot = _selected_slot(observed)
        if permuted_slot is not None:
            permuted_observed += 1
            permuted_first += int(permuted_slot == 1)
        if observed.get("selected_candidate_id") and original.get("selected_candidate_id"):
            candidate_observed += 1
            same_candidate += int(observed["selected_candidate_id"] == original["selected_candidate_id"])
    sample_count = plan["sample_count"]
    protocol_complete = permuted_observed == sample_count
    position_bias = (
        baseline_first / baseline_observed - permuted_first / permuted_observed
        if protocol_complete and baseline_observed == sample_count else None
    )
    protocol = {
        "mode": "pre_registered_protocol_observation" if protocol_complete else "pre_registration_required",
        "sample_rate": plan["sample_rate"],
        "sample_count": sample_count,
        "population_count": plan["population_count"],
        "seed": seed,
        "interventions": plan["interventions"],
        "baseline_slot_1_selection_rate": (
            baseline_first / baseline_observed if baseline_observed == sample_count and baseline_observed else None
        ),
        "permuted_slot_1_selection_rate": (
            permuted_first / permuted_observed if protocol_complete else None
        ),
        "position_bias_coefficient": position_bias,
        "same_candidate_retention_rate": (
            same_candidate / candidate_observed if candidate_observed == sample_count and candidate_observed else None
        ),
        "status": "OBSERVED" if position_bias is not None else "UNOBSERVABLE",
    }

    if (not isinstance(merge_quotas, (list, tuple)) or not merge_quotas
            or any(isinstance(quota, bool) or not isinstance(quota, int) or quota < 1
                   for quota in merge_quotas)):
        raise DecisionUtilityError("merge_quotas must contain positive integers")
    scenarios = []
    for dedup_strategy in dedup_strategies:
        if dedup_strategy not in ("candidate_id", "content_fingerprint", "same_origin_cluster"):
            raise DecisionUtilityError("unsupported merge dedup strategy %s" % dedup_strategy)
        for quota in merge_quotas:
            retained_hits = 0
            displaced_hits = 0
            quality_failures = 0
            merge_truncation = 0
            unlabelled = 0
            for row in rows:
                returned = _returned_candidates(row)
                returned_ids = {item["candidate_id"] for item in returned}
                hits = set(row.get("hit_candidate_ids") or [])
                if not hits:
                    unlabelled += 1
                    continue
                if not hits & returned_ids:
                    quality_failures += 1
                retained = set(_merge_retained(row, quota, dedup_strategy))
                if hits & retained:
                    retained_hits += 1
                if hits & returned_ids and not hits & retained:
                    merge_truncation += 1
                displaced_hits += len(hits & returned_ids - retained)
            scenarios.append({
                "quota": quota,
                "dedup_strategy": dedup_strategy,
                "tasks": len(rows),
                "retained_hit_tasks": retained_hits,
                "merge_truncation_tasks": merge_truncation,
                "merge_displaced_hits": displaced_hits,
                "quality_or_retrieval_failure_tasks": quality_failures,
                "unlabelled_tasks": unlabelled,
            })
    post_hoc = {
        "mode": "post_hoc_fixed_return_exploration",
        "additional_api_cost": 0,
        "external_api_calls": 0,
        "exploratory_holdout_required": True,
        "scenarios": scenarios,
        "boundary": "Fixed returned results are replayed locally. No new API call, causal conclusion or production routing is performed.",
    }
    return {
        "schema": SAMPLING_DIAGNOSIS_SCHEMA,
        "protocol_observation": protocol,
        "post_hoc_exploration": post_hoc,
        "exploratory_holdout_required": True,
        "boundary": "Protocol observations and post-hoc exploration are reported separately; exploratory rules require a fresh holdout before activation.",
    }
