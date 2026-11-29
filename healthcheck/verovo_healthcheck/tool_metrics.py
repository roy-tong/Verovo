"""Tool review queues and metric sensitivity.

Input is one row per observed tool request. Review queues are built per task (and
model, when supplied). A tool's rank under participation, final-round presence
and call count can differ; the output classifies each queue as unchanged,
necessarily changed or tie-dependent. Intervals resample tasks, not requests.

A changed review order is not a procurement decision. No call-share or causal
value is inferred.
"""
from __future__ import annotations

import csv
import json
import random
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA = "verovo.tool-review-queue/1"
METRICS = ("participation", "final", "calls")
PRIMARY = ("participation", "final")


class ToolMetricsError(ValueError):
    pass


def _bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "success", "succeeded"):
        return True
    if text in ("0", "false", "no", "failure", "failed", ""):
        return False
    raise ToolMetricsError("%s must be a boolean" % field)


def _decimal(value: Any, field: str) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ToolMetricsError("%s must be a finite number" % field) from exc
    if not number.is_finite() or number < 0:
        raise ToolMetricsError("%s must be a non-negative finite number" % field)
    return number


def _rows(path) -> List[Dict[str, Any]]:
    file_path = Path(path)
    if not file_path.is_file():
        raise ToolMetricsError("request file not found: %s" % file_path)
    if file_path.suffix.lower() == ".csv":
        with file_path.open(encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    rows = []
    for line_number, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ToolMetricsError("line %d is not JSON: %s" % (line_number, exc)) from exc
        if not isinstance(row, dict):
            raise ToolMetricsError("line %d must be an object" % line_number)
        rows.append(row)
    return rows


def _text(row: Dict[str, Any], field: str, line: int) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ToolMetricsError("row %d requires a non-empty %s" % (line, field))
    return value.strip()


def load_requests(path) -> List[Dict[str, Any]]:
    requests = []
    seen = set()
    for index, row in enumerate(_rows(path), start=1):
        task_id = _text(row, "task_id", index)
        run_id = _text(row, "run_id", index)
        tool = _text(row, "tool", index)
        request_index = row.get("request_index")
        if request_index in (None, ""):
            request_index = index
        else:
            try:
                request_index = int(request_index)
            except (TypeError, ValueError) as exc:
                raise ToolMetricsError("row %d request_index must be an integer" % index) from exc
            if request_index < 0:
                raise ToolMetricsError("row %d request_index must not be negative" % index)
        key = (task_id, run_id, tool, request_index)
        if key in seen:
            raise ToolMetricsError("duplicate request identity: %s/%s/%s#%d" % key)
        seen.add(key)
        requests.append({
            "task_id": task_id,
            "run_id": run_id,
            "tool": tool,
            "model": str(row.get("model") or "").strip(),
            "request_index": request_index,
            "final_batch": _bool(row.get("final_batch"), "final_batch"),
            "response_error": _bool(row.get("response_error"), "response_error"),
            "operation_id": str(row.get("operation_id") or "").strip(),
            "success": _bool(row.get("success"), "success"),
            "cost": _decimal(row.get("cost"), "cost"),
        })
    if not requests:
        raise ToolMetricsError("request file has no rows")
    return requests


def _queues(requests: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    runs = {}
    for row in requests:
        model = row["model"]
        key = (row["task_id"], model)
        queue = grouped.setdefault(key, {"task_id": row["task_id"], "model": model, "tools": {}})
        tool = queue["tools"].setdefault(row["tool"], {
            "tool": row["tool"], "runs": set(), "final_runs": set(), "calls": 0,
            "operations": set(), "unresolved_operations": 0, "response_errors": 0,
        })
        tool["runs"].add(row["run_id"])
        if row["final_batch"]:
            tool["final_runs"].add(row["run_id"])
        tool["calls"] += 1
        if row["operation_id"]:
            tool["operations"].add(row["operation_id"])
        else:
            tool["unresolved_operations"] += 1
        if row["response_error"]:
            tool["response_errors"] += 1
        run_key = (row["task_id"], model, row["run_id"])
        runs[run_key] = bool(runs.get(run_key, False) or row["success"])

    queues = []
    for (task_id, model), queue in sorted(grouped.items()):
        tools = []
        for item in queue["tools"].values():
            tools.append({
                "tool": item["tool"],
                "participation": len(item["runs"]),
                "final": len(item["final_runs"]),
                "calls": item["calls"],
                "operations": len(item["operations"]),
                "unresolved_operations": item["unresolved_operations"],
                "response_errors": item["response_errors"],
            })
        top = {}
        for metric in METRICS:
            best = max((tool[metric] for tool in tools), default=0)
            top[metric] = sorted(tool["tool"] for tool in tools if tool[metric] == best) if best else []
        queues.append({
            "task_id": task_id,
            "model": model,
            "run_count": len({row["run_id"] for row in requests
                              if row["task_id"] == task_id and row["model"] == model}),
            "tools": tools,
            "top": top,
        })
    return queues


def _classify(left: List[str], right: List[str]) -> str:
    if not left or not right:
        return "unrankable"
    left_set, right_set = set(left), set(right)
    if left_set == right_set:
        return "same"
    if left_set.isdisjoint(right_set):
        return "necessarily_changed"
    return "depends_on_tie"


def _bootstrap(queues: List[Dict[str, Any]], metric_pair, seed: int, iterations: int) -> Optional[List[float]]:
    eligible = [queue for queue in queues
                if _classify(queue["top"][metric_pair[0]], queue["top"][metric_pair[1]])
                in ("same", "necessarily_changed", "depends_on_tie")
                and queue["top"][metric_pair[0]] and queue["top"][metric_pair[1]]]
    if not eligible:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(iterations):
        sample = [eligible[rng.randrange(len(eligible))] for _ in eligible]
        changed = sum(
            1 for queue in sample
            if _classify(queue["top"][metric_pair[0]], queue["top"][metric_pair[1]])
            == "necessarily_changed")
        values.append(changed / len(sample))
    values.sort()
    return [round(values[int(0.025 * (len(values) - 1))], 4),
            round(values[int(0.975 * (len(values) - 1))], 4)]


def _comparison(queues: List[Dict[str, Any]], left: str, right: str,
                seed: int, iterations: int) -> Dict[str, Any]:
    counts = {"necessarily_changed": 0, "depends_on_tie": 0, "same": 0, "unrankable": 0}
    changed_tasks = []
    for queue in queues:
        category = _classify(queue["top"][left], queue["top"][right])
        counts[category] += 1
        if category == "necessarily_changed":
            changed_tasks.append({
                "task_id": queue["task_id"],
                "model": queue["model"],
                left: queue["top"][left],
                right: queue["top"][right],
            })
    rankable = counts["necessarily_changed"] + counts["depends_on_tie"] + counts["same"]
    return {
        "left": left,
        "right": right,
        "counts": counts,
        "rankable_queues": rankable,
        "necessarily_changed_rate": (counts["necessarily_changed"] / rankable) if rankable else None,
        "tie_dependent_upper": ((counts["necessarily_changed"] + counts["depends_on_tie"]) / rankable)
        if rankable else None,
        "bootstrap_95": _bootstrap(queues, (left, right), seed, iterations),
        "changed_tasks": changed_tasks,
    }


def analyze(requests: Sequence[Dict[str, Any]], *, bootstrap: int = 2000,
            seed: int = 20261129) -> Dict[str, Any]:
    if bootstrap < 1 or bootstrap > 20000:
        raise ToolMetricsError("bootstrap must be between 1 and 20000")
    queues = _queues(requests)
    comparisons = [
        _comparison(queues, "participation", "final", seed, bootstrap),
        _comparison(queues, "participation", "calls", seed, bootstrap),
        _comparison(queues, "final", "calls", seed, bootstrap),
    ]
    by_model = {}
    for model in sorted({queue["model"] for queue in queues}):
        subset = [queue for queue in queues if queue["model"] == model]
        primary = _comparison(subset, "participation", "final", seed, bootstrap)
        by_model[model or "unspecified"] = {
            "queues": len(subset),
            "necessarily_changed": primary["counts"]["necessarily_changed"],
            "rate": primary["necessarily_changed_rate"],
        }
    return {
        "schema": SCHEMA,
        "metric_grain": "task queue (task x model)",
        "queues": queues,
        "comparisons": comparisons,
        "primary_comparison": comparisons[0],
        "by_model": by_model,
        "boundary": (
            "A changed review order is not a procurement or renewal decision. Queues use observed tool "
            "requests; candidate presentation is unavailable unless separately recorded. Ties are preserved "
            "instead of broken by tool name."
        ),
    }


def render(payload: Dict[str, Any]) -> str:
    primary = payload["primary_comparison"]
    counts = primary["counts"]
    lines = [
        "# Tool review queue — participation vs final-round presence",
        "",
        "- Queues: %d (%d rankable)" % (len(payload["queues"]), primary["rankable_queues"]),
        "- Necessarily changed: %d" % counts["necessarily_changed"],
        "- Depends on tie handling: %d" % counts["depends_on_tie"],
        "- Same top set: %d" % counts["same"],
        "- Unrankable: %d" % counts["unrankable"],
        "- Necessarily changed rate: %s" % (
            "%.1f%%" % (primary["necessarily_changed_rate"] * 100)
            if primary["necessarily_changed_rate"] is not None else "cannot estimate"),
        "- Task-bootstrap 95%% interval: %s" % primary["bootstrap_95"],
        "",
        "## Boundary",
        "",
        payload["boundary"],
    ]
    return "\n".join(lines) + "\n"
