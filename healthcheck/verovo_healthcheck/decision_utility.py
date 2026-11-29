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
