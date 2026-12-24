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
import hashlib
import io
import json
import random
import zipfile
from pathlib import Path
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


def _candidate_ids(row: Dict[str, Any], field: str) -> Optional[List[str]]:
    value = row.get(field)
    if value is None:
        return None
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ToolMetricsError("%s must be an array of non-empty candidate IDs" % field)
    result = [item.strip() for item in value]
    if len(set(result)) != len(result):
        raise ToolMetricsError("%s must not contain duplicate candidate IDs" % field)
    return result


def _slot_map(row: Dict[str, Any], field: str) -> Optional[Dict[str, int]]:
    value = row.get(field)
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        candidate = str(row.get("candidate_id") or row.get("selected_candidate_id") or "").strip()
        if not candidate:
            raise ToolMetricsError("scalar %s needs candidate_id or selected_candidate_id" % field)
        value = {candidate: value}
    if not isinstance(value, dict):
        raise ToolMetricsError("%s must be a candidate-to-slot object" % field)
    result = {}
    for candidate, slot in value.items():
        if not isinstance(candidate, str) or not candidate.strip():
            raise ToolMetricsError("%s contains an empty candidate ID" % field)
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise ToolMetricsError("%s slots must be 1-based integers" % field)
        result[candidate.strip()] = slot
    return result


def _candidate_flag(row: Dict[str, Any], field: str, candidate: str) -> Optional[bool]:
    value = row.get(field)
    if isinstance(value, dict):
        if candidate not in value:
            return None
        value = value[candidate]
    else:
        owner = str(row.get("candidate_id") or row.get("selected_candidate_id") or "").strip()
        if owner != candidate:
            return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number > 1:
            raise ToolMetricsError("%s ratios must be between 0 and 1" % field)
        return number > 0
    text = str(value or "").strip().lower()
    if text in ("true", "yes", "1"):
        return True
    if text in ("false", "no", "0"):
        return False
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or number < 0 or number > 1:
        raise ToolMetricsError("%s ratios must be between 0 and 1" % field)
    return number > 0


def _coverage_status(task_count: int, observable: set) -> str:
    if not task_count or not observable:
        return "UNOBSERVABLE"
    return "OBSERVED" if len(observable) == task_count else "PARTIAL"


def _hit_value(hits: set, observable: set) -> Optional[int]:
    return len(hits) if observable else None


def candidate_funnel(decisions: Sequence[Dict[str, Any]], *, first_page_size: int = 5,
                     slot_decisions: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    if isinstance(first_page_size, bool) or not isinstance(first_page_size, int) or first_page_size < 1:
        raise ToolMetricsError("first_page_size must be a positive integer")
    by_task: Dict[str, List[Dict[str, Any]]] = {}
    normalized = []
    for index, source in enumerate(decisions or []):
        if not isinstance(source, dict):
            raise ToolMetricsError("decision_opportunities[%d] must be an object" % index)
        row = dict(source)
        task_id = str(row.get("task_id") or "").strip()
        if not task_id:
            raise ToolMetricsError("decision_opportunities[%d] requires task_id" % index)
        row["task_id"] = task_id
        row["retrieved_candidate_ids"] = _candidate_ids(row, "retrieved_candidate_ids")
        row["presented_candidate_ids"] = _candidate_ids(row, "presented_candidate_ids")
        row["hit_candidate_ids"] = _candidate_ids(row, "hit_candidate_ids")
        row["presentation_order"] = _slot_map(row, "presentation_order")
        row["merged_context_order"] = _slot_map(row, "merged_context_order")
        source_name = str(row.get("selection_source") or "").strip().lower()
        if source_name and source_name not in ("agent", "router", "forced", "user"):
            raise ToolMetricsError("selection_source must be agent, router, forced or user")
        row["selection_source"] = source_name or None
        by_task.setdefault(task_id, []).append(row)
        normalized.append(row)

    slot_rows = []
    if slot_decisions is not None:
        for index, source in enumerate(slot_decisions or []):
            if not isinstance(source, dict):
                raise ToolMetricsError("slot_decisions[%d] must be an object" % index)
            row = dict(source)
            task_id = str(row.get("task_id") or "").strip()
            if not task_id:
                raise ToolMetricsError("slot_decisions[%d] requires task_id" % index)
            source_name = str(row.get("selection_source") or "").strip().lower()
            if source_name and source_name not in ("agent", "router", "forced", "user"):
                raise ToolMetricsError("selection_source must be agent, router, forced or user")
            slot_rows.append({
                "task_id": task_id,
                "presentation_order": _slot_map(row, "presentation_order"),
                "selected_candidate_id": row.get("selected_candidate_id"),
                "selection_source": source_name or None,
                "cited_in_output": row.get("cited_in_output"),
            })
    else:
        slot_rows = normalized

    task_ids = set(by_task)
    first_hits = set()
    all_hits = set()
    retained_hits = set()
    added_hits = set()
    displaced_hits = set()
    first_observable = set()
    all_observable = set()
    retained_observable = set()

    for task_id, rows in sorted(by_task.items()):
        first_known = True
        all_known = True
        task_first_hit = False
        task_all_hit = False
        task_retained_hit = False
        retention_unknown = False
        for row in rows:
            hits = row["hit_candidate_ids"]
            retrieved = row["retrieved_candidate_ids"]
            presented = row["presented_candidate_ids"]
            order = row["presentation_order"]
            if hits is None or presented is None or order is None:
                first_known = False
            elif any(candidate in presented and order.get(candidate, 0) <= first_page_size
                     for candidate in hits):
                task_first_hit = True
            if hits is None or retrieved is None:
                all_known = False
            elif any(candidate in retrieved for candidate in hits):
                task_all_hit = True
            if hits is None:
                retention_unknown = True
                continue
            merged_order = row["merged_context_order"] or order
            for candidate in hits:
                if retrieved is not None and candidate not in retrieved:
                    continue
                slot = merged_order.get(candidate) if merged_order is not None else None
                retained = _candidate_flag(row, "merged_context_retained", candidate)
                if retained is False:
                    continue
                if slot is None or retained is None:
                    retention_unknown = True
                elif slot <= first_page_size and retained:
                    task_retained_hit = True
        if first_known:
            first_observable.add(task_id)
        if all_known:
            all_observable.add(task_id)
        if task_first_hit:
            first_hits.add(task_id)
        if task_all_hit:
            all_hits.add(task_id)
        if task_retained_hit or not retention_unknown:
            retained_observable.add(task_id)
        if task_retained_hit:
            retained_hits.add(task_id)
        if task_retained_hit and task_id in first_observable and not task_first_hit:
            added_hits.add(task_id)
        if task_first_hit and task_id in retained_observable and not task_retained_hit:
            displaced_hits.add(task_id)

    slot_numerator = 0
    slot_denominator = 0
    source_counts = {"agent": 0, "router": 0, "forced": 0, "user": 0, "UNOBSERVABLE": 0}
    cited_numerator = 0
    cited_denominator = 0
    for row in slot_rows:
        selected = str(row.get("selected_candidate_id") or "").strip()
        order = row["presentation_order"]
        if selected and order is not None and selected in order:
            slot_denominator += 1
            if order[selected] == 1:
                slot_numerator += 1
        source_counts[row["selection_source"] or "UNOBSERVABLE"] += 1
        if selected:
            cited = _candidate_flag(row, "cited_in_output", selected)
            if cited is not None:
                cited_denominator += 1
                cited_numerator += int(cited)

    task_count = len(task_ids)
    slot_count = len(slot_rows)
    statuses = {
        "first_page_hits": _coverage_status(task_count, first_observable),
        "all_candidates_hits": _coverage_status(task_count, all_observable),
        "retained_top5_hits": _coverage_status(task_count, retained_observable),
        "slot_1_selection_rate": (
            "OBSERVED" if slot_rows and slot_denominator == slot_count else
            "PARTIAL" if slot_denominator else "UNOBSERVABLE"
        ),
        "cited_in_output_rate": (
            "OBSERVED" if slot_rows and cited_denominator == slot_count else
            "PARTIAL" if cited_denominator else "UNOBSERVABLE"
        ),
    }
    delta_observable = first_observable & retained_observable
    return {
        "schema": "verovo.candidate-funnel/1",
        "task_count": task_count,
        "decision_count": len(normalized),
        "slot_decision_count": slot_count,
        "metric_grain": "document candidate funnel; tool selection rate from separate slot decisions" if slot_decisions is not None else "decision opportunity candidates",
        "first_page_size": first_page_size,
        "first_page_hits": _hit_value(first_hits, first_observable),
        "all_candidates_hits": _hit_value(all_hits, all_observable),
        "retained_top5_hits": _hit_value(retained_hits, retained_observable),
        "added_hits": len(added_hits) if delta_observable or added_hits else None,
        "merge_displaced_hits": len(displaced_hits) if delta_observable or displaced_hits else None,
        "slot_1_selection_rate": {
            "numerator": slot_numerator,
            "denominator": slot_denominator,
            "value": slot_numerator / slot_denominator if slot_denominator else None,
            "display": "%d/%d" % (slot_numerator, slot_denominator) if slot_denominator else "cannot_estimate",
            "status": statuses["slot_1_selection_rate"],
        },
        "cited_in_output_rate": {
            "numerator": cited_numerator,
            "denominator": cited_denominator,
            "value": cited_numerator / cited_denominator if cited_denominator else None,
            "status": statuses["cited_in_output_rate"],
        },
        "selection_sources": source_counts,
        "metric_status": statuses,
        "observable_tasks": {
            "first_page_hits": len(first_observable),
            "all_candidates_hits": len(all_observable),
            "retained_top5_hits": len(retained_observable),
        },
        "boundary": (
            "Retrieval, presentation and merged-context survival are separate observations. "
            "Missing fields are UNOBSERVABLE and are never inferred from selections or calls. "
            "Hit labels are benchmark ground truth, not proof of buyer acceptance."
        ),
    }


def convert_fiqa_records(records, relevant_by_task, *, arm="ALL", expected_tasks=144):
    document_decisions = []
    slot_decisions = []
    seen = set()
    for raw in records:
        if raw.get("arm") != arm:
            continue
        task_id = str(raw.get("task_id") or "").strip()
        if not task_id or task_id in seen:
            raise ToolMetricsError("FiQA task_id must be unique within an arm")
        seen.add(task_id)
        steps = raw.get("decisions") or []
        if len(steps) != 2:
            raise ToolMetricsError("FiQA frozen trace must contain exactly two steps")
        first, second = steps
        from itertools import zip_longest
        page_a = list(first.get("document_ids") or [])
        page_b = list(second.get("document_ids") or [])
        combined_all = list(dict.fromkeys(item for pair in zip_longest(page_a, page_b) for item in pair if item is not None))
        final_top5 = list(raw.get("document_ids") or combined_all[:5])
        presented = list(raw.get("presented") or [])
        selected = first.get("selected")
        if not selected or not presented:
            raise ToolMetricsError("FiQA trace needs a first selection and presented tools")
        refset = set(relevant_by_task.get(task_id) or [])
        hits = sorted(refset.intersection(combined_all))
        document_decisions.append({
            "task_id": task_id,
            "decision_id": str(raw.get("run_id") or task_id) + "-documents",
            "retrieved_candidate_ids": combined_all,
            "presented_candidate_ids": page_a,
            "presentation_order": {doc: index + 1 for index, doc in enumerate(page_a)},
            "selection_source": "agent",
            "selected_candidate_id": selected,
            "merged_context_retained": {doc: doc in final_top5 for doc in hits},
            "merged_context_order": {doc: index + 1 for index, doc in enumerate(final_top5)},
            "hit_candidate_ids": hits,
        })
        tools = presented + (["stop"] if "stop" not in presented else [])
        slot_decisions.append({
            "task_id": task_id,
            "decision_id": str(raw.get("run_id") or task_id) + "-tool-selection",
            "presented_candidate_ids": tools,
            "presentation_order": {tool: index + 1 for index, tool in enumerate(tools)},
            "selection_source": "agent",
            "selected_candidate_id": selected,
        })
    if expected_tasks is not None and len(document_decisions) != expected_tasks:
        raise ToolMetricsError("FiQA arm %s has %d tasks, expected %d" % (arm, len(document_decisions), expected_tasks))
    return {"decisions": document_decisions, "slot_decisions": slot_decisions, "task_count": len(document_decisions)}


def load_fiqa_archive(archive_path, qrels_path, *, expected_replication_sha256=None):
    archive = Path(archive_path)
    qrels = Path(qrels_path)
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    qrels_sha = hashlib.sha256(qrels.read_bytes()).hexdigest()
    if expected_replication_sha256 and archive_sha != expected_replication_sha256:
        raise ToolMetricsError("FiQA replication archive SHA-256 mismatch")
    with zipfile.ZipFile(archive) as bundle:
        protocol_name = next(name for name in bundle.namelist() if name.endswith("/多步检索/protocol.json"))
        plan = json.loads(bundle.read(protocol_name).decode("utf-8"))
        expected_qrels = plan.get("archive_sha256")
        if expected_qrels and expected_qrels != qrels_sha:
            raise ToolMetricsError("FiQA qrels SHA-256 differs from protocol")
        decisions_name = next(name for name in bundle.namelist() if name.endswith("/多步检索/decisions.jsonl"))
        records = [json.loads(line) for line in bundle.read(decisions_name).decode("utf-8").splitlines() if line.strip()]
    with zipfile.ZipFile(qrels) as bundle:
        qrels_name = next(name for name in bundle.namelist() if name.endswith("qrels/test.tsv"))
        relevant = {}
        for row in csv.DictReader(io.StringIO(bundle.read(qrels_name).decode("utf-8")), delimiter="\t"):
            if int(row["score"]) > 0:
                relevant.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    return records, relevant, {
        "replication_sha256": archive_sha,
        "qrels_sha256": qrels_sha,
        "model": plan.get("model"),
        "plan_arms": list(plan.get("arms") or []),
    }


def fiqa_funnel(records, relevant_by_task, *, arm="ALL", provenance=None):
    converted = convert_fiqa_records(records, relevant_by_task, arm=arm)
    result = candidate_funnel(converted["decisions"], slot_decisions=converted["slot_decisions"])
    result["provenance"] = dict(provenance or {}, arm=arm, trace_count=converted["task_count"])
    return result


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
