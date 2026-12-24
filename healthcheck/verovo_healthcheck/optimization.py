"""ROI-driven scenario simulation and optimization proposals.

Two things, kept deliberately separate:

1. **Simulation** applies explicit assumptions to a copy of the case (scale a
   vendor's cost, drop a bucket) and re-runs the deterministic economics engine.
   The result is a *conditional* number: "if this assumption held, cost would
   move by X" — never a forecast, saving or causal claim.
2. **Proposals** read the cost drivers and the baseline economics and suggest
   what to verify or test next. Every proposal carries its evidence, a
   verification plan and ``automatic_apply: false``.
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from . import cost_drivers, money, task_economics


def _dec(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return number if number.is_finite() else Decimal("0")


def _money(value: Any) -> Optional[str]:
    if value is None:
        return None
    return money.display(_dec(value))


def _task_type(item: Dict[str, Any], tasks: Dict[str, Dict[str, Any]],
               runs: Dict[str, Dict[str, Any]]) -> str:
    task_id = str(item.get("task_id") or "")
    if not task_id and item.get("run_id"):
        task_id = str(runs.get(str(item["run_id"]), {}).get("task_id") or "")
    return str(tasks.get(task_id, {}).get("type") or "")


def _retry_bucket(item: Dict[str, Any]) -> str:
    if item.get("retry") is True or str(item.get("attempt") or "") not in ("", "1"):
        return "retry"
    if item.get("retry") is False or str(item.get("attempt") or "") == "1":
        return "first-attempt"
    return "not-separable"


def _matches(item: Dict[str, Any], match: Dict[str, Any], tasks, runs) -> bool:
    for key, expected in (match or {}).items():
        if key == "task_type":
            actual = _task_type(item, tasks, runs)
        elif key == "retry":
            actual = _retry_bucket(item)
        else:
            actual = str(item.get(key) or "")
        if str(expected) != actual:
            return False
    return True


def simulate(case: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Apply one scenario's rules to a case copy and re-run economics."""
    scenario_id = str(scenario.get("id") or "scenario")
    rules = scenario.get("rules")
    if not isinstance(rules, list) or not rules:
        return {"scenario_id": scenario_id, "status": "invalid",
                "reason": "scenario needs a non-empty rules array"}
    clone = copy.deepcopy(case)
    tasks = {str(item.get("task_id")): item for item in clone.get("tasks") or []
             if isinstance(item, dict)}
    runs = {str(item.get("run_id")): item for item in clone.get("runs") or []
            if isinstance(item, dict)}
    applied = 0
    for rule in rules:
        if not isinstance(rule, dict):
            return {"scenario_id": scenario_id, "status": "invalid",
                    "reason": "each rule must be an object"}
        action = str(rule.get("action") or "")
        match = rule.get("match") if isinstance(rule.get("match"), dict) else {}
        if action not in ("scale_cost", "drop"):
            return {"scenario_id": scenario_id, "status": "invalid",
                    "reason": "unsupported action %r" % action}
        factor = _dec(rule.get("factor", 1))
        if action == "scale_cost" and (factor < 0 or factor > 10):
            return {"scenario_id": scenario_id, "status": "invalid",
                    "reason": "factor must be 0..10"}
        targets = []
        for key, field in (("cost_items", "amount"), ("usage", "cost")):
            for item in clone.get(key) or []:
                if not isinstance(item, dict):
                    continue
                if key == "usage" and item.get("financialized") is not True:
                    continue
                if item.get(field) in (None, ""):
                    # A scenario must not turn an UNKNOWN source amount into zero.
                    continue
                if _matches(item, match, tasks, runs):
                    targets.append((item, field))
        if action == "drop":
            for item, field in targets:
                item[field] = "0"
        else:
            for item, field in targets:
                item[field] = str(_dec(item.get(field)) * factor)
        applied += len(targets)
    try:
        evaluated = task_economics.evaluate(clone)
        baseline = task_economics.evaluate(case)
    except (task_economics.EconomicsError, TypeError, KeyError) as exc:
        return {"scenario_id": scenario_id, "status": "invalid", "reason": str(exc)}
    before_raw = (baseline.get("totals") or {}).get("fully_loaded_cost")
    after_raw = (evaluated.get("totals") or {}).get("fully_loaded_cost")
    boundary = ("模拟只重算显式假设下的成本；假设不成立时结果不成立，"
                "这不是预测、节省承诺或因果证据。")
    if before_raw is None or after_raw is None:
        return {
            "scenario_id": scenario_id,
            "description": str(scenario.get("description") or ""),
            "status": "blocked", "reason": "UNKNOWN cost cannot become a zero-cost scenario",
            "applied_rows": applied, "assumptions": rules,
            "baseline": {"fully_loaded_cost": before_raw},
            "scenario": {"fully_loaded_cost": after_raw},
            "delta": {"fully_loaded_cost": None, "fully_loaded_cost_pct": None},
            "boundary": boundary,
        }
    before = _dec(before_raw)
    after = _dec(after_raw)
    delta = after - before
    return {
        "scenario_id": scenario_id,
        "description": str(scenario.get("description") or ""),
        "status": "computed",
        "applied_rows": applied,
        "assumptions": rules,
        "baseline": {
            "fully_loaded_cost": _money(before),
            "cost_per_verified_success": (baseline.get("totals") or {}).get("cost_per_verified_success"),
            "roi": (baseline.get("totals") or {}).get("roi"),
        },
        "scenario": {
            "fully_loaded_cost": _money(after),
            "cost_per_verified_success": (evaluated.get("totals") or {}).get("cost_per_verified_success"),
            "roi": (evaluated.get("totals") or {}).get("roi"),
        },
        "delta": {
            "fully_loaded_cost": _money(delta),
            "fully_loaded_cost_pct": round(float(delta / before), 4) if before else None,
            "verified_success_tasks": (evaluated.get("totals") or {}).get("verified_success_tasks"),
        },
        "boundary": boundary,
    }


def _proposal(proposal_id: str, severity: str, statement: str, evidence: Dict[str, Any],
              next_step: str, verification: Dict[str, Any], *,
              kind: str = "test") -> Dict[str, Any]:
    return {
        "id": proposal_id,
        "kind": kind,
        "severity": severity,
        "statement": statement,
        "evidence": evidence,
        "next_step": next_step,
        "verification_plan": verification,
        "requires_human": True,
        "automatic_apply": False,
    }


def propose(case: Dict[str, Any], *, scenarios: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    drivers = cost_drivers.analyze(case)
    try:
        baseline = task_economics.evaluate(case)
    except (task_economics.EconomicsError, TypeError, KeyError) as exc:
        return {"schema_version": "1.0", "kind": "verovo.optimization",
                "status": "invalid", "reason": str(exc), "proposals": []}
    totals = baseline.get("totals") or {}
    proposals: List[Dict[str, Any]] = []

    unallocated = baseline.get("unallocated") or []
    if unallocated:
        proposals.append(_proposal(
            "reconcile-unallocated", "high",
            f"{len(unallocated)} 条成本未能归属到任务；在此之前 ROI 不可用",
            {"unallocated": len(unallocated), "samples": unallocated[:5]},
            "补齐 task_id 或 allocation_rule，再重新计算",
            {"metric": "unallocated_items", "target": 0},
            kind="data"))

    if not totals.get("verified_success_tasks"):
        proposals.append(_proposal(
            "verify-outcomes", "high",
            "没有已验证的成功任务；成本每成功和 ROI 都没有分母",
            {"verified_success_tasks": totals.get("verified_success_tasks")},
            "接入可核验的业务结果（CRM/工单/订单），并保留 source_ref",
            {"metric": "verified_success_tasks", "minimum": 1},
            kind="data"))

    vendor_rows = [item for item in drivers["drivers"] if item["dimension"] == "vendor"]
    vendor_rows = [item for item in vendor_rows if item["key"] != "not-recorded"]
    if vendor_rows and float(vendor_rows[0]["share"]) >= 0.4:
        top = vendor_rows[0]
        proposals.append(_proposal(
            f"vendor-concentration:{top['key']}", "medium",
            f"{top['key']} 占总成本 {top['share']:.0%}；先验证可替代性，不要直接切换",
            {"vendor": top["key"], "cost": top["cost"], "share": top["share"]},
            "选一个低风险任务样本，用同一质量门槛比较替代供应商",
            {"metric": "cost_per_verified_success", "baseline": totals.get("cost_per_verified_success"),
             "minimum_tasks": 5, "quality_gate": "verified success rate must not fall"},
            kind="experiment"))

    retry_rows = [item for item in drivers["drivers"] if item["dimension"] == "retry"]
    if any(item["key"] == "not-separable" and float(item["share"]) > 0 for item in retry_rows):
        proposals.append(_proposal(
            "instrument-retries", "low",
            "重试成本与首次尝试尚未分开；无法判断重试是不是主要成本驱动",
            {"retry": retry_rows},
            "在 usage 行记录 attempt/retry，再比较 first-attempt 与 retry 成本",
            {"metric": "retry_share_of_cost", "target": "measurable"},
            kind="data"))

    allocation_rows = [item for item in drivers["drivers"] if item["dimension"] == "allocation"]
    shared_share = sum(float(item["share"]) for item in allocation_rows
                       if item["key"].startswith("shared:") and item["key"] != "shared:unallocated")
    if shared_share >= 0.4:
        proposals.append(_proposal(
            "review-allocation", "medium",
            f"共享成本占 {shared_share:.0%}；分摊规则本身会改变单任务成本",
            {"shared_share": round(shared_share, 4), "rules": allocation_rows},
            "复核分摊规则与版本，比较 equal/headcount/revenue 的敏感性",
            {"metric": "allocation_rule_version", "change_requires": "documented rationale"},
            kind="review"))

    simulations = []
    for scenario in (scenarios or {}).get("scenarios") or []:
        if isinstance(scenario, dict):
            simulations.append(simulate(case, scenario))
    for item in simulations:
        if item.get("status") != "computed":
            continue
        proposals.append(_proposal(
            f"scenario:{item['scenario_id']}", "low",
            f"假设「{item.get('description') or item['scenario_id']}」下成本变化 "
            f"{item['delta']['fully_loaded_cost']}（{item['delta']['fully_loaded_cost_pct']}）",
            {"baseline": item["baseline"], "scenario": item["scenario"],
             "assumptions": item["assumptions"]},
            "把该假设变成可验证实验，而不是直接改预算",
            {"metric": "cost_per_verified_success", "requires": "quality parity"},
            kind="simulation"))

    proposals.sort(key=lambda item: ({"high": 0, "medium": 1, "low": 2}.get(item["severity"], 9),
                                     item["id"]))
    return {
        "schema_version": "1.0",
        "kind": "verovo.optimization",
        "status": "ok",
        "case_id": str(case.get("case_id") or ""),
        "baseline": totals,
        "drivers": drivers,
        "simulations": simulations,
        "proposals": proposals,
        "boundary": ("建议来自已登记成本与显式假设；不承诺节省、不证明因果，"
                     "全部需要人工决定并经过验证计划。"),
    }


def markdown(payload: Dict[str, Any]) -> str:
    if payload.get("status") != "ok":
        return "# ROI 优化建议\n\n- 无法计算：%s\n" % payload.get("reason")
    lines = [
        "# ROI 优化建议",
        "",
        f"- case：{payload['case_id']}",
        f"- 基线：总成本 {payload['baseline'].get('fully_loaded_cost')}；"
        f"每成功 {payload['baseline'].get('cost_per_verified_success')}；"
        f"ROI {payload['baseline'].get('roi')}",
        "",
        "## 建议",
        "",
    ]
    for proposal in payload["proposals"]:
        lines.append(f"### [{proposal['severity']}] {proposal['statement']}")
        lines.append(f"- 证据：`{proposal['evidence']}`")
        lines.append(f"- 下一步：{proposal['next_step']}")
        lines.append(f"- 验证计划：`{proposal['verification_plan']}`")
        lines.append("- 需要人工决定；不会自动执行。")
        lines.append("")
    if not payload["proposals"]:
        lines.append("- 没有可提出的建议。")
        lines.append("")
    lines.extend(["## 边界", "", payload["boundary"], ""])
    return "\n".join(lines)


ROUTING_PROFILE_SCHEMA = "verovo.routing-profile/1"


def validate_routing_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(profile, dict) or profile.get("schema") != ROUTING_PROFILE_SCHEMA:
        raise ValueError("routing profile schema must be verovo.routing-profile/1")
    if not profile.get("profile_id") or not profile.get("currency"):
        raise ValueError("routing profile requires profile_id and currency")
    configurations = profile.get("configurations")
    if not isinstance(configurations, list) or not 2 <= len(configurations) <= 3:
        raise ValueError("routing profile requires 2-3 configurations")
    identifiers = set()
    for config in configurations:
        identifier = config.get("configuration_id")
        if not identifier or identifier in identifiers:
            raise ValueError("configuration_id values must be unique and non-empty")
        identifiers.add(identifier)
        if isinstance(config.get("max_cost_per_task_minor"), bool) \
                or not isinstance(config.get("max_cost_per_task_minor"), int) \
                or config["max_cost_per_task_minor"] <= 0:
            raise ValueError("max_cost_per_task_minor must be a positive integer")
        if isinstance(config.get("max_retries"), bool) \
                or not isinstance(config.get("max_retries"), int) or config["max_retries"] < 0:
            raise ValueError("max_retries must be a non-negative integer")
        if isinstance(config.get("max_latency_ms"), bool) \
                or not isinstance(config.get("max_latency_ms"), int) \
                or config["max_latency_ms"] <= 0:
            raise ValueError("max_latency_ms must be a positive integer")
        candidates = config.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("every routing configuration needs certified candidates")
        for candidate in candidates:
            if candidate.get("certified") is not True or not candidate.get("candidate_id"):
                raise ValueError("routing candidates must be explicitly certified")
        fallback = config.get("fallback_configuration_id")
        if fallback is not None and fallback not in {row.get("configuration_id") for row in configurations}:
            raise ValueError("fallback_configuration_id must reference a compiled configuration")
    activation = profile.get("activation") or {}
    if profile.get("status") == "active":
        if not str(activation.get("activated_by") or "").strip() \
                or not str(activation.get("activated_at") or "").strip():
            raise ValueError("active routing profiles require a named activator and timestamp")
    elif profile.get("status") != "draft":
        raise ValueError("routing profile status must be draft or active")
    return profile


def compile_routing_profile(benchmark: Dict[str, Any], policy: Dict[str, Any] = None,
                            *, activate_by: str = "", now: str = "") -> Dict[str, Any]:
    if not isinstance(benchmark, dict) or benchmark.get("schema") != "verovo.route-bench/1":
        raise ValueError("route-compile requires verovo.route-bench/1")
    policy = policy or {}
    if not isinstance(policy, dict):
        raise ValueError("routing policy must be an object")
    max_cost = policy.get("max_cost_per_task_minor")
    if isinstance(max_cost, bool) or not isinstance(max_cost, int) or max_cost <= 0:
        raise ValueError("max_cost_per_task_minor must be a positive integer")
    max_retries = policy.get("max_retries", 0)
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")
    max_latency = policy.get("max_latency_ms", 30000)
    if isinstance(max_latency, bool) or not isinstance(max_latency, int) or max_latency <= 0:
        raise ValueError("max_latency_ms must be a positive integer")
    min_pairs = policy.get("min_pairs", 30)
    if isinstance(min_pairs, bool) or not isinstance(min_pairs, int) or min_pairs < 1:
        raise ValueError("min_pairs must be a positive integer")
    min_pass = _dec(policy.get("min_verified_pass_rate", "0"))
    if min_pass < 0 or min_pass > 1:
        raise ValueError("min_verified_pass_rate must be between 0 and 1")

    eligible = []
    for arm in benchmark.get("arms") or []:
        if arm.get("tasks", 0) < min_pairs or arm.get("cost_per_verified_success") is None:
            continue
        if arm.get("verified_pass_rate") is None or _dec(arm["verified_pass_rate"]) < min_pass:
            continue
        if arm.get("attempt_cost") is None:
            continue
        per_task = _dec(arm["attempt_cost"]) / Decimal(arm["tasks"])
        minor_per_task = per_task * (Decimal(10) ** money.minor_units(benchmark["currency"]))
        if minor_per_task > Decimal(max_cost):
            continue
        eligible.append(arm)
    if not eligible:
        raise ValueError("no benchmark arm meets the routing certification and budget gates")

    def candidate(arm):
        return {
            "candidate_id": arm["arm_id"],
            "provider": arm["provider"],
            "tier": arm["tier"],
            "certified": True,
            "certification": "local_benchmark_certified",
            "evidence_ref": "route-bench:%s#%s" % (benchmark["experiment_id"], arm["arm_id"]),
            "cost_per_verified_success": arm["cost_per_verified_success"],
            "verified_pass_rate": arm["verified_pass_rate"],
        }

    low_cost = sorted(eligible, key=lambda row: (
        _dec(row["cost_per_verified_success"]), -float(row["verified_pass_rate"]), row["arm_id"]))
    expansion = sorted(eligible, key=lambda row: (
        -float(row["verified_pass_rate"]), _dec(row["cost_per_verified_success"]), row["arm_id"]))
    groups = [
        ("restricted_low_cost", low_cost[:1]),
        ("verified_expansion", expansion[:2]),
    ]
    distinct = []
    providers = set()
    for arm in low_cost:
        if arm["provider"] in providers:
            continue
        providers.add(arm["provider"])
        distinct.append(arm)
    if len(distinct) >= 2:
        groups.append(("cross_source_verify", distinct[:3]))

    configurations = []
    for configuration_id, rows in groups:
        configurations.append({
            "configuration_id": configuration_id,
            "task_categories": policy.get("task_categories") or [benchmark["task_type"]],
            "candidates": [candidate(row) for row in rows],
            "top_k": len(rows),
            "max_cost_per_task_minor": max_cost,
            "max_retries": max_retries,
            "max_latency_ms": max_latency,
            "fallback_configuration_id": (
                None if configuration_id == "restricted_low_cost" else "restricted_low_cost"
            ),
            "control_receipt_required": True,
        })
    created_at = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    activated = bool(activate_by.strip())
    source = json.dumps(benchmark, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    profile = {
        "schema": ROUTING_PROFILE_SCHEMA,
        "profile_id": str(policy.get("profile_id") or "route-%s" % benchmark["experiment_id"]),
        "version": str(policy.get("version") or "1"),
        "status": "active" if activated else "draft",
        "created_at": created_at,
        "currency": benchmark["currency"],
        "source_benchmark": {
            "experiment_id": benchmark["experiment_id"],
            "tariff_version": benchmark["tariff_version"],
            "source_sha256": "sha256:" + hashlib.sha256(source).hexdigest(),
            "minimum_pairs": min_pairs,
            "minimum_verified_pass_rate": str(min_pass),
        },
        "configurations": configurations,
        "fallback": {
            "configuration_id": "restricted_low_cost",
            "terminal_action": "safe_reject",
            "triggers": ["cost_overrun", "timeout", "retry_exhausted", "uncertified_tool"],
            "control_receipt_required": True,
        },
        "activation": {
            "require_named_human": True,
            "activated_by": activate_by.strip() if activated else None,
            "activated_at": created_at if activated else None,
            "production_config_overwritten": False,
        },
        "boundary": (
            "A compiled menu from one local priced and accepted benchmark. Draft or active JSON does not "
            "contact a gateway, change production routing or prove future performance. Budget, timeout, "
            "retry and certification breaches require a deterministic fallback receipt."
        ),
    }
    return validate_routing_profile(profile)
