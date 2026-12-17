"""Import ``ovo.execution-usage/1`` records into a Verovo task-economics case.

The bridge carries resource quantities, not prices. Every imported row is
``financialized: false``; money still comes from bills, approved rate cards or
cost items a human supplied. Product acceptance is recorded as an open item,
never as buyer verification, so Cost per Verified Success keeps its denominator
honest.

Usage::

    python -m verovo_healthcheck.execution_usage --case case.json \
        --usage usage.json [--out merged.json] [--evaluate]
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import task_economics

EXECUTION_USAGE_SCHEMA = "ovo.execution-usage/1"
RESOURCE_UNITS = (
    ("wall_seconds", "s"),
    ("cpu_seconds", "s"),
    ("gpu_seconds", "s"),
    ("energy_kwh", "kWh"),
    ("tokens_in", "token"),
    ("tokens_out", "token"),
    ("storage_bytes", "byte"),
)
PRODUCT_ACCEPTANCE_STATES = ("accepted", "accepted_with_gap", "rejected")


class UsageBridgeError(ValueError):
    """An unusable execution-usage record or an unsafe merge."""


def _text(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise UsageBridgeError("%s must be a non-empty string" % field)
    return text


def _records_from(path: str | Path) -> List[Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if data.get("schema") == EXECUTION_USAGE_SCHEMA:
            return [data]
        records = data.get("records")
        if isinstance(records, list):
            return records
        raise UsageBridgeError(
            "%s must be an ovo.execution-usage/1 record or contain records[]" % path)
    if isinstance(data, list):
        return data
    raise UsageBridgeError("%s must contain an object or array" % path)


def validate_record(record: Any, path: str = "record") -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise UsageBridgeError("%s must be an object" % path)
    if record.get("schema") != EXECUTION_USAGE_SCHEMA:
        raise UsageBridgeError("%s schema must be %s" % (path, EXECUTION_USAGE_SCHEMA))
    for field in ("usage_id", "task_id", "run_id", "step_id", "product", "occurred_at"):
        _text(record.get(field), "%s.%s" % (path, field))
    provider = record.get("provider")
    if not isinstance(provider, dict):
        raise UsageBridgeError("%s.provider must be an object" % path)
    _text(provider.get("provider_ref"), "%s.provider.provider_ref" % path)
    _text(provider.get("capability_id"), "%s.provider.capability_id" % path)
    resources = record.get("resources")
    if not isinstance(resources, dict) or "wall_seconds" not in resources:
        raise UsageBridgeError("%s.resources.wall_seconds is required" % path)
    for metric, _unit in RESOURCE_UNITS:
        value = resources.get(metric)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise UsageBridgeError("%s.resources.%s must be a non-negative number"
                                   % (path, metric))
    attempts = record.get("attempts")
    if not isinstance(attempts, dict):
        raise UsageBridgeError("%s.attempts must be an object" % path)
    for field in ("count", "retries", "failures"):
        value = attempts.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise UsageBridgeError("%s.attempts.%s must be a non-negative integer"
                                   % (path, field))
    if attempts["count"] < 1:
        raise UsageBridgeError("%s.attempts.count must be at least 1" % path)
    outcome = record.get("outcome")
    if not isinstance(outcome, dict):
        raise UsageBridgeError("%s.outcome must be an object" % path)
    _text(outcome.get("status"), "%s.outcome.status" % path)
    _text(outcome.get("acceptance_state"), "%s.outcome.acceptance_state" % path)
    return record


def load_records(paths: Sequence[str | Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    seen: Dict[str, Dict[str, Any]] = {}
    for path in paths:
        for index, raw in enumerate(_records_from(path)):
            record = validate_record(raw, "%s[%d]" % (path, index))
            usage_id = record["usage_id"]
            if usage_id in seen:
                if seen[usage_id] != record:
                    raise UsageBridgeError(
                        "usage_id %r appears with conflicting content" % usage_id)
                continue
            seen[usage_id] = record
            records.append(record)
    if not records:
        raise UsageBridgeError("no execution-usage records found")
    return records


def _timing(record: Dict[str, Any]) -> Dict[str, Any]:
    timing = record.get("timing")
    return timing if isinstance(timing, dict) else {}


def build_case_fragment(records: Sequence[Dict[str, Any]], *, case_id: str,
                        currency: str, period_start: str, period_end: str
                        ) -> Dict[str, Any]:
    currency = _text(currency, "currency").upper()
    tasks: Dict[str, Dict[str, Any]] = {}
    runs: Dict[str, Dict[str, Any]] = {}
    usage: List[Dict[str, Any]] = []
    open_items: List[Dict[str, Any]] = []
    for record in records:
        usage_id = record["usage_id"]
        task_id = record["task_id"]
        run_id = record["run_id"]
        timing = _timing(record)
        started_at = timing.get("started_at") or record.get("occurred_at")
        ended_at = timing.get("completed_at") or record.get("occurred_at")
        task = tasks.setdefault(task_id, {
            "task_id": task_id,
            "type": "agent_execution",
            "started_at": started_at,
            "ended_at": ended_at,
        })
        if not task.get("started_at") and started_at:
            task["started_at"] = started_at
        if ended_at:
            task["ended_at"] = ended_at
        existing_run = runs.setdefault(run_id, {
            "run_id": run_id,
            "task_id": task_id,
            "agent": record["product"],
            "model": record["provider"]["provider_ref"],
            "started_at": started_at,
        })
        if existing_run["task_id"] != task_id:
            raise UsageBridgeError("run %r points to two tasks" % run_id)
        resources = record["resources"]
        for metric, unit in RESOURCE_UNITS:
            value = resources.get(metric)
            if value is None:
                continue
            usage.append({
                "usage_id": "%s:%s" % (usage_id, metric),
                "run_id": run_id,
                "quantity": value,
                "unit": unit,
                "financialized": False,
                "source_ref": "execution-usage:%s#%s" % (usage_id, metric),
            })
        state = str(record["outcome"].get("acceptance_state") or "")
        if state in PRODUCT_ACCEPTANCE_STATES:
            open_items.append({
                "kind": "product_acceptance",
                "detail": "product acceptance %r is not buyer verification; "
                          "buyer outcome evidence is still required" % state,
                "source": "execution-usage:%s" % usage_id,
                "record_id": usage_id,
                "status": "open",
            })
        for ref in record.get("cost_refs") or []:
            if str(ref).strip():
                open_items.append({
                    "kind": "cost_reference",
                    "detail": "cost reference %r is not financialized in this case" % ref,
                    "source": "execution-usage:%s" % usage_id,
                    "record_id": usage_id,
                    "status": "open",
                })
    return {
        "schema_version": "1.0",
        "case_id": _text(case_id, "case_id"),
        "currency": currency,
        "period": {"start": _text(period_start, "period_start"),
                   "end": _text(period_end, "period_end")},
        "tasks": list(tasks.values()),
        "runs": list(runs.values()),
        "usage": usage,
        "open_items": open_items,
    }


def merge_case(base_case: Dict[str, Any], records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(base_case, dict):
        raise UsageBridgeError("case must be an object")
    currency = _text(base_case.get("currency"), "case.currency").upper()
    period = base_case.get("period")
    if not isinstance(period, dict) or not period.get("start") or not period.get("end"):
        raise UsageBridgeError("case.period.start and end are required")
    fragment = build_case_fragment(
        records, case_id=_text(base_case.get("case_id"), "case.case_id"),
        currency=currency, period_start=period["start"], period_end=period["end"])
    merged = copy.deepcopy(base_case)
    merged["schema_version"] = "1.0"
    tasks = {item["task_id"]: item for item in merged.get("tasks") or []}
    for item in fragment["tasks"]:
        existing = tasks.get(item["task_id"])
        if existing is None:
            merged.setdefault("tasks", []).append(item)
            continue
        for key, value in item.items():
            existing.setdefault(key, value)
    runs = {item["run_id"]: item for item in merged.get("runs") or []}
    for item in fragment["runs"]:
        existing = runs.get(item["run_id"])
        if existing is None:
            merged.setdefault("runs", []).append(item)
            continue
        if existing.get("task_id") and existing["task_id"] != item["task_id"]:
            raise UsageBridgeError("run %r points to two tasks" % item["run_id"])
        existing.setdefault("task_id", item["task_id"])
    usage = {item["usage_id"]: item for item in merged.get("usage") or []}
    for item in fragment["usage"]:
        existing = usage.get(item["usage_id"])
        if existing is None:
            merged.setdefault("usage", []).append(item)
            continue
        if (existing.get("run_id") != item["run_id"]
                or str(existing.get("quantity")) != str(item["quantity"])
                or existing.get("unit") != item["unit"]):
            raise UsageBridgeError("usage_id %r conflicts with the case" % item["usage_id"])
    open_items = merged.setdefault("open_items", [])
    seen = {(item.get("kind"), item.get("record_id"), item.get("detail"))
            for item in open_items if isinstance(item, dict)}
    for item in fragment["open_items"]:
        key = (item["kind"], item["record_id"], item["detail"])
        if key not in seen:
            open_items.append(item)
            seen.add(key)
    return merged


def cpao_view(result: Dict[str, Any]) -> Dict[str, Any]:
    totals = result.get("totals") or {}
    value = totals.get("cost_per_verified_success")
    return {
        "case_id": result.get("case_id"),
        "currency": result.get("currency"),
        "status": "defined" if value is not None else "undefined",
        "cpao": value,
        "verified_success_tasks": totals.get("verified_success_tasks"),
        "reason": totals.get("cost_per_verified_success_reason"),
        "cost_status": totals.get("cost_status"),
        "success_denominator_status": totals.get("success_denominator_status"),
    }


def evaluate_with_usage(base_case: Dict[str, Any],
                        records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    merged = merge_case(base_case, records)
    result = task_economics.evaluate(merged)
    return {"case": merged, "result": result, "cpao": cpao_view(result)}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verovo execution-usage",
        description="Merge ovo.execution-usage/1 records into a task-economics case. "
                    "Quantities only; money and buyer verification stay explicit.")
    parser.add_argument("--case", required=True, help="task-economics case JSON")
    parser.add_argument("--usage", nargs="+", required=True,
                        help="execution-usage JSON file(s)")
    parser.add_argument("--out", default="", help="write the merged case JSON")
    parser.add_argument("--evaluate", action="store_true",
                        help="evaluate the merged case and print CPAO")
    args = parser.parse_args(argv)
    try:
        base = task_economics.load_case(args.case)
        records = load_records(args.usage)
        merged = merge_case(base, records)
        if args.out:
            Path(args.out).write_text(
                json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.evaluate:
            result = task_economics.evaluate(merged)
            payload = {"case": merged, "result": result, "cpao": cpao_view(result)}
        else:
            payload = merged
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    except (UsageBridgeError, task_economics.EconomicsError, OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
