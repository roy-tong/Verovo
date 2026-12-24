"""Tool value from controlled task groups, not from call counts or cost share.

Input is a local CSV/JSONL of comparable tasks.  With a control group the module
reports success-rate and cost-per-success differences.  It never claims a causal
effect from a single arm, a last call, or a cost share.
"""
from __future__ import annotations

import csv
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import decision_utility, experiment_pairs, incrementality, task_economics, tool_metrics


SCHEMA = "verovo.tool-value/1"
GROUPS = ("treatment", "control")


def _dec(value) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _money(value) -> Optional[str]:
    if value is None:
        return None
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def _bool(value) -> bool:
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "success", "succeeded"):
        return True
    if text in ("0", "false", "no", "failure", "failed"):
        return False
    raise ValueError("success must be 0/1, true/false, yes/no or success/failed")


def _rows(path) -> List[Dict[str, Any]]:
    file_path = Path(path)
    if not file_path.is_file():
        raise ValueError("task file not found: %s" % file_path)
    if file_path.suffix.lower() == ".csv":
        with file_path.open(encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    rows = []
    for line in file_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def load_tasks(path, *, group_col="group", success_col="success",
               cost_col="cost", retry_col="retry_cost") -> List[Dict[str, Any]]:
    tasks = []
    for index, row in enumerate(_rows(path), start=1):
        group = str(row.get(group_col) or "").strip().lower()
        if group not in GROUPS:
            raise ValueError("row %d group must be treatment or control" % index)
        cost = _dec(row.get(cost_col))
        if cost is None:
            raise ValueError("row %d needs a finite cost" % index)
        tasks.append({
            "task_id": str(row.get("task_id") or "").strip() or "row-%d" % index,
            "group": group,
            "success": _bool(row.get(success_col)),
            "cost": cost,
            "retry_cost": _dec(row.get(retry_col)) or Decimal("0"),
            "comparable_group": str(row.get("comparable_group") or "").strip(),
            "observed_at": str(row.get("observed_at") or "").strip(),
            "currency": str(row.get("currency") or "").strip().upper(),
            "task_type": str(row.get("task_type") or "").strip(),
            "acceptance_rubric_ref": str(row.get("acceptance_rubric_ref") or "").strip(),
            "success_evidence_ref": str(row.get("success_evidence_ref") or "").strip(),
            "cost_basis": str(row.get("cost_basis") or "").strip(),
            "quality_score": _dec(row.get("quality_score")),
            "input_trust": "declared_csv_or_jsonl",
        })
    return tasks


def tasks_from_economics(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    tasks = []
    currency = str(result.get("currency") or "").upper()
    for row in result.get("tasks") or []:
        if row.get("cost_status") != "complete":
            raise ValueError("cost coverage is incomplete for task %s" % row.get("task_id"))
        if not isinstance(row.get("verified_success"), bool):
            raise ValueError("buyer acceptance is unknown for task %s" % row.get("task_id"))
        cost = _dec(row.get("fully_loaded_cost"))
        if cost is None:
            raise ValueError("canonical task cost is missing for task %s" % row.get("task_id"))
        tasks.append({
            "task_id": str(row.get("task_id") or ""),
            "group": str(row.get("group") or "").lower(),
            "success": row["verified_success"],
            "cost": cost,
            "retry_cost": _dec(row.get("retry_cost")) or Decimal("0"),
            "comparable_group": str(row.get("comparable_group") or ""),
            "observed_at": str(row.get("observed_at") or ""),
            "currency": currency,
            "task_type": str(row.get("type") or ""),
            "acceptance_rubric_ref": str(row.get("acceptance_rubric_ref") or ""),
            "success_evidence_ref": str(row.get("success_evidence_ref") or ""),
            "cost_basis": "canonical_task_economics",
            "quality_score": _dec(row.get("quality_score")),
            "input_trust": "derived_canonical_task_economics",
        })
    return tasks


def load_economics(path) -> List[Dict[str, Any]]:
    return tasks_from_economics(task_economics.evaluate(task_economics.load_case(path)))


def _group(tasks, name):
    rows = [task for task in tasks if task["group"] == name]
    n = len(rows)
    successes = sum(1 for task in rows if task["success"])
    total = sum((task["cost"] for task in rows), Decimal("0"))
    retry = sum((task["retry_cost"] for task in rows), Decimal("0"))
    result = {
        "n": n,
        "successes": successes,
        "success_rate": (successes / float(n)) if n else None,
        "total_cost": _money(total),
        "cost_per_task": (_money(total / n) if n else None),
        "cost_per_success": (_money(total / successes) if successes else None),
        "retry_cost": _money(retry),
        "success_rate_ci95_wilson": None,
    }
    if n:
        lower, upper = incrementality._wilson_interval(successes, n)
        result["success_rate_ci95_wilson"] = [round(lower, 4), round(upper, 4)]
    return result


def _eligibility(tasks):
    reasons = set()
    fields = ("comparable_group", "currency", "task_type", "acceptance_rubric_ref")
    values = {field: {str(task.get(field) or "") for task in tasks} for field in fields}
    codes = {
        "comparable_group": "COMPARABLE_GROUP_MISMATCH",
        "currency": "CURRENCY_MISMATCH",
        "task_type": "TASK_TYPE_MISMATCH",
        "acceptance_rubric_ref": "ACCEPTANCE_RUBRIC_MISMATCH",
    }
    for field, observed in values.items():
        if len(observed) != 1 or "" in observed:
            reasons.add(codes[field])
    seen = set()
    for task in tasks:
        key = (task["group"], task["task_id"])
        if key in seen:
            reasons.add("DUPLICATE_TASK")
        seen.add(key)
        if task["success"] and not task.get("success_evidence_ref"):
            reasons.add("SUCCESS_EVIDENCE_MISSING")
        if task.get("cost_basis") != "canonical_task_economics":
            reasons.add("COST_BASIS_UNQUALIFIED")
    return {
        "eligible": not reasons,
        "reason_codes": sorted(reasons),
        "contract": {field: sorted(observed) for field, observed in values.items()},
        "task_economics_basis": "canonical_task_economics",
        "input_trust": sorted({str(task.get("input_trust") or "unknown") for task in tasks}),
        "boundary": "Eligibility is a deterministic contract check, not proof that cited acceptance evidence is authentic. Canonical inputs are derived; CSV/JSONL inputs are declarations.",
    }


def analyze(tasks: List[Dict[str, Any]], *, value_per_success=None) -> Dict[str, Any]:
    if not tasks:
        return {"schema": SCHEMA, "status": "no_data", "causality": "not_claimed",
                "note": "no comparable tasks"}
    eligibility = _eligibility(tasks)
    if not eligibility["eligible"]:
        return {
            "schema": SCHEMA,
            "status": "incomparable",
            "eligibility": eligibility,
            "treatment": {"n": sum(1 for task in tasks if task["group"] == "treatment")},
            "control": {"n": sum(1 for task in tasks if task["group"] == "control")},
            "causality": "unknown",
            "note": "Eligibility failed before any comparative statistic or interval was calculated.",
        }
    treatment = _group(tasks, "treatment")
    control = _group(tasks, "control")
    result = {
        "schema": SCHEMA,
        "status": "observed",
        "eligibility": eligibility,
        "treatment": treatment,
        "control": control,
        "causality": "assisted" if control["n"] else "unknown",
        "selection_bias": {
            "population_representativeness": "not_assessed",
            "task_selection": "comparable_group_contract_required",
            "note": "Comparable tasks support a descriptive comparison; they do not establish population representativeness or remove selection bias.",
        },
        "boundary": ("Comparable local task groups only. No last-call, call-count or cost-share "
                     "attribution. Without a control group no incremental value is claimed."),
    }
    if not control["n"] or not treatment["n"]:
        result.update({"status": "no_control", "causality": "unknown",
                       "note": "one group is empty; no difference is estimated"})
        return result
    if treatment["n"] < 30 or control["n"] < 30:
        result.update({"status": "insufficient_evidence",
                       "note": "n < 30 per group; intervals remain unstable and no automatic winner is selected"})
    success_diff = treatment["success_rate"] - control["success_rate"]
    result["difference"] = {
        "success_rate": round(success_diff, 4),
        "cost_per_task": (_money(Decimal(treatment["cost_per_task"]) - Decimal(control["cost_per_task"]))
                          if treatment["cost_per_task"] and control["cost_per_task"] else None),
        "cost_per_success": (_money(Decimal(treatment["cost_per_success"]) - Decimal(control["cost_per_success"]))
                             if treatment["cost_per_success"] and control["cost_per_success"] else None),
    }
    lower, upper = incrementality._newcombe_diff_interval(
        treatment["successes"], treatment["n"], control["successes"], control["n"])
    result["difference"].update({
        "success_rate_ci95_newcombe": [round(lower, 4), round(upper, 4)],
        "interval_covers_zero": lower <= 0 <= upper,
        "interpretation": "no_automatic_winner",
    })
    if value_per_success is not None:
        value = _dec(value_per_success)
        if value is None:
            raise ValueError("value_per_success must be a finite amount")
        cost_diff = (Decimal(treatment["cost_per_task"]) - Decimal(control["cost_per_task"])
                     if treatment["cost_per_task"] and control["cost_per_task"] else None)
        result["incremental_value"] = {
            "value_per_success": _money(value),
            "success_value": _money(Decimal(str(success_diff)) * value),
            "cost_difference_per_task": _money(cost_diff) if cost_diff is not None else None,
            "net_per_task": (_money(Decimal(str(success_diff)) * value - cost_diff)
                             if cost_diff is not None else None),
            "claim": "assisted" if result["status"] == "observed" else "insufficient_evidence",
        }
    return result


def render(payload: Dict[str, Any]) -> str:
    lines = ["# 工具价值实验 · %s" % payload.get("status"), "",
             "> 因果口径：%s" % payload.get("causality"), ""]
    for name in GROUPS:
        row = payload.get(name) or {}
        lines.append("- %s：n=%s，成功率 %s（Wilson 95%% %s），每次成功成本 %s" % (
            name, row.get("n"), row.get("success_rate"), row.get("success_rate_ci95_wilson"),
            row.get("cost_per_success")))
    difference = payload.get("difference") or {}
    if difference:
        lines.extend(["", "## 差异", "",
                      "- 成功率差：%s（Newcombe 95%% %s；覆盖零：%s）" % (
                          difference.get("success_rate"),
                          difference.get("success_rate_ci95_newcombe"),
                          difference.get("interval_covers_zero")),
                      "- 每任务成本差：%s" % difference.get("cost_per_task"),
                      "- 每次成功成本差：%s" % difference.get("cost_per_success")])
    if payload.get("incremental_value"):
        lines.extend(["", "## 增量价值", ""])
        for key, value in payload["incremental_value"].items():
            lines.append("- %s：%s" % (key, value))
    lines.extend(["", "## 边界", "",
                  "- 没有对照就没有增量结论；相关不等于因果。",
                  "- 选择偏差：总体代表性未评估；区间不自动选择工具赢家。", ""])
    return "\n".join(lines)


ROUTE_BENCH_SCHEMA = "verovo.route-bench/1"
DEFAULT_TARIFF_PATH = Path(__file__).with_name("search-scrape-tariffs.json")


def load_tariffs(path=None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_TARIFF_PATH
    document = json.loads(target.read_text(encoding="utf-8"))
    if document.get("schema") != "verovo.search-scrape-tariffs/1" \
            or not isinstance(document.get("providers"), dict):
        raise ValueError("tariff registry must be verovo.search-scrape-tariffs/1")
    return document


def load_route_case(path) -> Dict[str, Any]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema") != ROUTE_BENCH_SCHEMA:
        raise ValueError("route benchmark case must be verovo.route-bench/1")
    return document


def _count(value, field: str) -> int:
    if value in (None, ""):
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("%s must be a non-negative integer" % field)
    return value


def _attempt_succeeded(row: Dict[str, Any]) -> bool:
    value = row.get("success")
    if isinstance(value, bool):
        return value
    status = str(row.get("status") or "").strip().lower()
    if status in ("success", "succeeded", "ok", "completed"):
        return True
    if status in ("failure", "failed", "error", "timeout"):
        return False
    raise ValueError("attempt success or a terminal status is required")


def price_attempt(row: Dict[str, Any], provider: Dict[str, Any], tier_id: str):
    tiers = provider.get("tiers") or {}
    if tier_id not in tiers:
        raise ValueError("unknown tariff tier %s; known: %s" % (tier_id, ", ".join(sorted(tiers))))
    tier = tiers[tier_id]
    succeeded = _attempt_succeeded(row)
    actual = _dec(row.get("actual_cost"))
    if actual is not None and actual < 0:
        raise ValueError("actual_cost must be non-negative")
    failure_policy = tier.get("failure_billing", "review_required")
    if not succeeded and failure_policy == "free":
        return Decimal("0"), "tariff_free_failure"
    if not succeeded and failure_policy == "review_required" and actual is None:
        return None, "review_required"
    if tier.get("actual_cost_required"):
        if actual is None:
            return None, "review_required"
        return actual, "observed_actual_cost"

    if "prompt_usd_per_million" in tier:
        if row.get("input_tokens") is None:
            if actual is None:
                return None, "review_required"
            return actual, "observed_actual_cost"
        input_tokens = Decimal(_count(row.get("input_tokens"), "input_tokens"))
        cost = input_tokens * _dec(tier["prompt_usd_per_million"]) / Decimal(1000000)
        return cost, tier.get("price_status") or "published_tariff"

    if "input_usd_per_million" in tier:
        if row.get("input_tokens") is None or row.get("output_tokens") is None:
            if actual is None:
                return None, "review_required"
            return actual, "observed_actual_cost"
        input_tokens = _count(row.get("input_tokens"), "input_tokens")
        cached = _count(row.get("cached_input_tokens"), "cached_input_tokens")
        if cached > input_tokens:
            raise ValueError("cached_input_tokens cannot exceed input_tokens")
        output_tokens = Decimal(_count(row.get("output_tokens"), "output_tokens"))
        cost = (
            Decimal(input_tokens - cached) * _dec(tier["input_usd_per_million"])
            + Decimal(cached) * _dec(tier.get("cached_input_usd_per_million") or tier["input_usd_per_million"])
        ) / Decimal(1000000)
        cost += output_tokens * _dec(tier["output_usd_per_million"]) / Decimal(1000000)
        cost += Decimal(_count(row.get("web_search_calls"), "web_search_calls")) * _dec(tier.get("web_search_usd") or "0")
        return cost, tier.get("price_status") or "published_tariff"

    credit_price = _dec(provider.get("credit_usd"))
    if "credits_per_request" in tier:
        if failure_policy == "status_rule":
            if provider.get("no_result_is_free") and not row.get("has_result", True):
                return Decimal("0"), "tariff_free_no_result"
            if not succeeded and row.get("http_status") in (provider.get("free_failure_statuses") or []):
                return Decimal("0"), "tariff_free_failure"
        credits = _dec(tier["credits_per_request"])
    elif "credits_per_successful_url" in tier:
        credits = _dec(tier["credits_per_successful_url"]) * _count(row.get("successful_urls"), "successful_urls")
    elif "credits_per_result_block" in tier:
        if row.get("result_count") is None:
            raise ValueError("result_count is required for result-block tariffs")
        block = _count(tier.get("results_per_block"), "results_per_block")
        if block < 1:
            raise ValueError("results_per_block must be positive")
        results = _count(row.get("result_count"), "result_count")
        credits = _dec(tier["credits_per_result_block"]) * ((results + block - 1) // block)
    else:
        credits = None
    if credits is not None:
        if credit_price is None:
            if actual is None:
                return None, "review_required"
            return actual, "observed_actual_cost"
        return credits * credit_price, "published_tariff"

    if "usd_per_million_output_tokens" in tier:
        if row.get("output_tokens") is None:
            if actual is None:
                return None, "review_required"
            return actual, "observed_actual_cost"
        output_tokens = _count(row.get("output_tokens"), "output_tokens")
        output_tokens = max(output_tokens, _count(tier.get("minimum_output_tokens"), "minimum_output_tokens"))
        rate = _dec(tier["usd_per_million_output_tokens"])
        return rate * Decimal(output_tokens) / Decimal(1000000), "secondary_corroborated_tariff"

    if "base_usd_per_request" in tier:
        cost = _dec(tier["base_usd_per_request"])
        results = _count(row.get("result_count"), "result_count")
        included = _count(tier.get("included_results"), "included_results")
        extra = _dec(tier.get("extra_usd_per_result") or "0")
        cost += Decimal(max(0, results - included)) * extra
        summaries = _count(row.get("summary_pages"), "summary_pages")
        cost += Decimal(summaries) * _dec(tier.get("summary_usd_per_page") or "0")
        return cost, "published_tariff"
    if actual is not None:
        return actual, "observed_actual_cost"
    return None, "review_required"


def _survival_values(value) -> List[Decimal]:
    if isinstance(value, dict):
        return [ratio for item in value.values() for ratio in _survival_values(item)]
    if value is None:
        return []
    if isinstance(value, bool):
        return [Decimal(1 if value else 0)]
    number = _dec(value)
    if number is None or number < 0 or number > 1:
        raise ValueError("merged_context_retained must be a boolean or ratios between 0 and 1")
    return [number]


def _cost_text(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP), "f")


def route_bench(case: Dict[str, Any], *, tariffs: Dict[str, Any] = None,
                iterations: int = 1000, seed: int = 20261223) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != ROUTE_BENCH_SCHEMA:
        raise ValueError("route benchmark case must be verovo.route-bench/1")
    if not case.get("experiment_id") or not case.get("acceptance_rubric_ref") \
            or not case.get("task_type") or not case.get("comparable_group"):
        raise ValueError("route benchmark requires experiment_id, task_type, comparable_group and acceptance_rubric_ref")
    currency = str(case.get("currency") or "").upper()
    registry = tariffs or load_tariffs(case.get("tariff_file"))
    if currency != str(registry.get("currency") or "").upper():
        raise ValueError("route benchmark and tariff currencies must match")
    raw_tasks = case.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("route benchmark tasks must be a non-empty array")

    arms: Dict[str, Dict[str, Any]] = {}
    seen_attempts = set()
    for task_index, task in enumerate(raw_tasks):
        if not isinstance(task, dict):
            raise ValueError("tasks[%d] must be an object" % task_index)
        task_id = str(task.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("every route benchmark task needs task_id")
        attempts = task.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            raise ValueError("task %s needs attempts" % task_id)
        for attempt_index, row in enumerate(attempts):
            if not isinstance(row, dict):
                raise ValueError("task %s attempt %d must be an object" % (task_id, attempt_index))
            provider_id = str(row.get("provider") or "").strip().lower()
            tier_id = str(row.get("tier") or "").strip()
            if provider_id not in registry["providers"]:
                raise ValueError("unknown route provider %s" % provider_id)
            arm_id = "%s:%s" % (provider_id, tier_id)
            attempt_id = str(row.get("attempt_id") or "%s:%s:%d" % (task_id, arm_id, attempt_index))
            if attempt_id in seen_attempts:
                raise ValueError("duplicate attempt_id %s" % attempt_id)
            seen_attempts.add(attempt_id)
            provider = registry["providers"][provider_id]
            cost, _pricing_status = price_attempt(row, provider, tier_id)
            arm = arms.setdefault(arm_id, {
                "arm_id": arm_id, "provider": provider_id, "tier": tier_id,
                "rate_plan": provider.get("rate_plan"), "source_refs": provider.get("source_refs") or [],
                "tasks": {}, "attempt_count": 0, "decisions": [],
            })
            arm["attempt_count"] += 1
            bucket = arm["tasks"].setdefault(task_id, {
                "n": 1, "cost": Decimal("0"), "cost_known": True,
                "successes": 0, "outcome_known": True,
                "survival_sum": Decimal("0"), "survival_count": 0,
            })
            if cost is None:
                bucket["cost_known"] = False
            else:
                bucket["cost"] += cost
            verified = row.get("verified_success")
            if not isinstance(verified, bool):
                bucket["outcome_known"] = False
            else:
                bucket["successes"] = int(verified)
            if verified and not str(row.get("success_evidence_ref") or "").strip():
                raise ValueError("verified success needs success_evidence_ref")
            for ratio in _survival_values(row.get("merged_context_retained")):
                bucket["survival_sum"] += ratio
                bucket["survival_count"] += 1
            arm["decisions"].append({
                "task_id": task_id,
                "decision_id": attempt_id,
                "retrieved_candidate_ids": row.get("retrieved_candidate_ids"),
                "presented_candidate_ids": row.get("presented_candidate_ids"),
                "presentation_order": row.get("presentation_order"),
                "selection_source": row.get("selection_source"),
                "selected_candidate_id": row.get("selected_candidate_id"),
                "merged_context_retained": row.get("merged_context_retained"),
                "merged_context_order": row.get("merged_context_order"),
                "cited_in_output": row.get("cited_in_output"),
                "hit_candidate_ids": row.get("hit_candidate_ids"),
            })

    arm_results = {}
    task_buckets = {}
    for arm_id, arm in sorted(arms.items()):
        buckets = arm["tasks"]
        task_buckets[arm_id] = buckets
        known_cost = sum((row["cost"] for row in buckets.values() if row["cost_known"]), Decimal("0"))
        all_cost_known = all(row["cost_known"] for row in buckets.values())
        outcomes_known = sum(1 for row in buckets.values() if row["outcome_known"])
        successes = sum(row["successes"] for row in buckets.values())
        survival_count = sum(row["survival_count"] for row in buckets.values())
        survival_sum = sum((row["survival_sum"] for row in buckets.values()), Decimal("0"))
        cpvs = (known_cost / Decimal(successes)
                if successes and all_cost_known and outcomes_known == len(buckets) else None)
        arm_results[arm_id] = {
            "arm_id": arm_id,
            "provider": arm["provider"],
            "tier": arm["tier"],
            "rate_plan": arm["rate_plan"],
            "source_refs": arm["source_refs"],
            "tasks": len(buckets),
            "attempts": arm["attempt_count"],
            "attempt_cost": _cost_text(known_cost) if all_cost_known else None,
            "known_attempt_cost": _cost_text(known_cost),
            "cost_status": "complete" if all_cost_known else "review_required",
            "verified_pass_rate": successes / outcomes_known if outcomes_known else None,
            "verified_successes": successes,
            "outcome_observable_tasks": outcomes_known,
            "context_survival_rate": float(survival_sum / survival_count) if survival_count else None,
            "survival_observations": survival_count,
            "cost_per_verified_success": _cost_text(cpvs) if cpvs is not None else None,
            "cost_per_verified_success_status": "measured" if cpvs is not None else "cannot_estimate",
            "candidate_funnel": tool_metrics.candidate_funnel(arm["decisions"]),
        }

    baseline = case.get("baseline") or {}
    baseline_id = str(baseline.get("arm_id") or "%s:%s" % (
        baseline.get("provider"), baseline.get("tier"))).strip(":")
    if baseline_id not in arm_results:
        baseline_id = sorted(arm_results)[0]
    comparisons = []
    for arm_id in sorted(arm_results):
        if arm_id == baseline_id:
            continue
        control_tasks = task_buckets[baseline_id]
        treatment_tasks = task_buckets[arm_id]
        if set(control_tasks) != set(treatment_tasks):
            comparisons.append({
                "baseline": baseline_id, "candidate": arm_id,
                "status": "INCOMPARABLE",
                "reason": "task sets differ",
            })
            continue
        task_ids = sorted(control_tasks)
        if any(not control_tasks[task_id]["cost_known"] or not treatment_tasks[task_id]["cost_known"]
               for task_id in task_ids):
            comparisons.append({
                "baseline": baseline_id, "candidate": arm_id,
                "status": "cannot_estimate", "reason": "attempt cost requires review",
            })
            continue
        pairs = []
        for task_id in task_ids:
            control = control_tasks[task_id]
            treatment = treatment_tasks[task_id]
            pairs.append({
                "task_id": task_id,
                "control": {
                    "n": 1, "cost": control["cost"], "successes": control["successes"],
                    "survival": (float(control["survival_sum"] / control["survival_count"])
                                 if control["survival_count"] else None),
                },
                "treatment": {
                    "n": 1, "cost": treatment["cost"], "successes": treatment["successes"],
                    "survival": (float(treatment["survival_sum"] / treatment["survival_count"])
                                 if treatment["survival_count"] else None),
                },
            })
        comparisons.append({
            "baseline": baseline_id,
            "candidate": arm_id,
            **experiment_pairs.route_bootstrap(pairs, iterations=iterations, seed=seed),
        })

    sampling = case.get("sampling")
    diagnosis = None
    if sampling is not None:
        if not isinstance(sampling, dict):
            raise ValueError("sampling must be an object")
        diagnosis = decision_utility.sampling_diagnosis(
            [decision for arm in arms.values() for decision in arm["decisions"]],
            slot_sample_rate=sampling.get("slot_sample_rate", 0.15),
            merge_quotas=sampling.get("merge_quotas", (1, 3, 5)),
            dedup_strategies=sampling.get(
                "dedup_strategies", ("candidate_id", "content_fingerprint", "same_origin_cluster")),
            seed=sampling.get("seed", seed),
        )

    return {
        "schema": ROUTE_BENCH_SCHEMA,
        "experiment_id": case["experiment_id"],
        "synthetic": bool(case.get("synthetic")),
        "input_trust": "local_declared_attempts_with_published_tariffs",
        "currency": currency,
        "task_type": case["task_type"],
        "comparable_group": case["comparable_group"],
        "acceptance_rubric_ref": case["acceptance_rubric_ref"],
        "tariff_version": registry["version"],
        "baseline": baseline_id,
        "arms": list(arm_results.values()),
        "comparisons": comparisons,
        "sampling_diagnosis": diagnosis,
        "external_upload": False,
        "boundary": (
            "Published list prices are recomputed per attempt; they are not supplier invoices. "
            "Verified outcomes, candidate presentation and context survival stay separate. "
            "Zero denominators are cannot_estimate. Intervals covering zero and samples below 30 pairs are INCONCLUSIVE."
        ),
    }


def render_route_bench(payload: Dict[str, Any]) -> str:
    lines = ["# Route benchmark — %s" % payload["experiment_id"], ""]
    for arm in payload["arms"]:
        lines.append(
            "- %s: attempts=%d cost=%s %s survival=%s pass=%s CPVS=%s" % (
                arm["arm_id"], arm["attempts"], arm["attempt_cost"] or "cannot_estimate",
                payload["currency"], arm["context_survival_rate"],
                arm["verified_pass_rate"], arm["cost_per_verified_success"] or "cannot_estimate"))
    for comparison in payload["comparisons"]:
        lines.append("- %s vs %s: %s" % (
            comparison["candidate"], comparison["baseline"],
            comparison.get("status") or comparison["metrics"]["verified_pass_rate"]["status"]))
    lines += ["", payload["boundary"]]
    return "\n".join(lines) + "\n"
