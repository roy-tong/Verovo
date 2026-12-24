"""Paired tool experiments: treatment effect, exact McNemar and proxy comparison.

Each task contributes one control and one treatment observation. The primary
outcome is acceptance; cost and quality are secondary. Fewer than 30 pairs, an
interval covering zero, or a quality guardrail breach produces an inconclusive
result rather than a winner.

Proxy decisions and experimental decisions are compared separately. If no cohort
has a direction on both sides, disagreement is `cannot_estimate`, never 0%.
"""
from __future__ import annotations

import json
import math
import random
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "verovo.paired-experiment/1"
DECISIONS = ("control", "treatment", "inconclusive", "")


class PairedExperimentError(ValueError):
    pass


def _bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "success", "succeeded"):
        return True
    if text in ("0", "false", "no", "failure", "failed", ""):
        return False
    raise PairedExperimentError("%s must be a boolean" % field)


def _dec(value: Any, field: str) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise PairedExperimentError("%s must be a finite number" % field) from exc
    if not number.is_finite() or number < 0:
        raise PairedExperimentError("%s must be a non-negative finite number" % field)
    return number


def _decision(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text not in DECISIONS:
        raise PairedExperimentError("decision must be control, treatment, inconclusive or empty")
    return text


def load_case(path) -> Dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PairedExperimentError("cannot read paired experiment: %s" % exc) from exc
    if not isinstance(document, dict):
        raise PairedExperimentError("paired experiment must be an object")
    return document


def _mcnemar_exact(b: int, c: int) -> Optional[float]:
    discordant = b + c
    if discordant == 0:
        return 1.0
    tail = sum(math.comb(discordant, index) for index in range(min(b, c) + 1))
    return min(1.0, 2 * tail / (2 ** discordant))


def _mean(values: List[Decimal]) -> Optional[float]:
    if not values:
        return None
    return float(sum(values, Decimal("0")) / len(values))


def _percentile(values: List[float], q: float) -> float:
    values = sorted(values)
    if not values:
        raise PairedExperimentError("empty bootstrap sample")
    return values[int(round(q * (len(values) - 1)))]


def _bootstrap(pairs: List[Dict[str, Any]], iterations: int, seed: int) -> Dict[str, Any]:
    rng = random.Random(seed)
    diffs = []
    cost_diffs = []
    quality_diffs = []
    for _ in range(iterations):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        diffs.append(sum(1 for pair in sample if pair["treatment_success"])
                     / len(sample) - sum(1 for pair in sample if pair["control_success"]) / len(sample))
        if all(pair["control_cost"] is not None and pair["treatment_cost"] is not None for pair in sample):
            cost_diffs.append(_mean([pair["treatment_cost"] for pair in sample])
                              - _mean([pair["control_cost"] for pair in sample]))
        if all(pair["control_quality"] is not None and pair["treatment_quality"] is not None for pair in sample):
            quality_diffs.append(_mean([pair["treatment_quality"] for pair in sample])
                                 - _mean([pair["control_quality"] for pair in sample]))
    return {
        "success_rate_ci95": [round(_percentile(diffs, 0.025), 6),
                              round(_percentile(diffs, 0.975), 6)],
        "cost_per_task_ci95": [round(_percentile(cost_diffs, 0.025), 6),
                               round(_percentile(cost_diffs, 0.975), 6)]
        if cost_diffs else None,
        "quality_ci95": [round(_percentile(quality_diffs, 0.025), 6),
                         round(_percentile(quality_diffs, 0.975), 6)]
        if quality_diffs else None,
        "iterations": iterations,
        "seed": seed,
    }


def route_bootstrap(pairs: List[Dict[str, Any]], *, iterations: int = 10000,
                    seed: int = 20261129) -> Dict[str, Any]:
    if not pairs:
        raise PairedExperimentError("route comparison requires at least one pair")
    if iterations < 100 or iterations > 50000:
        raise PairedExperimentError("iterations must be between 100 and 50000")
    rng = random.Random(seed)
    metrics = ("verified_pass_rate", "context_survival_rate", "cost_per_task", "cost_per_verified_success")
    samples = {metric: [] for metric in metrics}
    for _ in range(iterations):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        for metric in metrics:
            differences = []
            for pair in sample:
                control = pair["control"]
                treatment = pair["treatment"]
                if metric == "cost_per_verified_success":
                    if not control["successes"] or not treatment["successes"]:
                        continue
                    left = control["cost"] / control["successes"]
                    right = treatment["cost"] / treatment["successes"]
                elif metric == "context_survival_rate":
                    if control["survival"] is None or treatment["survival"] is None:
                        continue
                    left = Decimal(str(control["survival"]))
                    right = Decimal(str(treatment["survival"]))
                else:
                    left = {
                        "verified_pass_rate": Decimal(control["successes"]) / Decimal(control["n"]),
                        "cost_per_task": control["cost"] / Decimal(control["n"]),
                    }[metric]
                    right = {
                        "verified_pass_rate": Decimal(treatment["successes"]) / Decimal(treatment["n"]),
                        "cost_per_task": treatment["cost"] / Decimal(treatment["n"]),
                    }[metric]
                differences.append(float(right - left))
            if differences:
                samples[metric].append(sum(differences) / len(differences))

    result = {}
    for metric in metrics:
        control_n = sum(pair["control"]["n"] for pair in pairs)
        treatment_n = sum(pair["treatment"]["n"] for pair in pairs)
        if metric == "cost_per_verified_success":
            control_successes = sum(pair["control"]["successes"] for pair in pairs)
            treatment_successes = sum(pair["treatment"]["successes"] for pair in pairs)
            control_cost = sum((pair["control"]["cost"] for pair in pairs), Decimal("0"))
            treatment_cost = sum((pair["treatment"]["cost"] for pair in pairs), Decimal("0"))
            point = (float(treatment_cost / treatment_successes - control_cost / control_successes)
                     if control_successes and treatment_successes else None)
        elif metric == "context_survival_rate":
            eligible = [pair for pair in pairs
                        if pair["control"]["survival"] is not None and pair["treatment"]["survival"] is not None]
            point = (sum(float(pair["treatment"]["survival"] - pair["control"]["survival"])
                         for pair in eligible) / len(eligible)) if eligible else None
        else:
            control_successes = sum(pair["control"]["successes"] for pair in pairs)
            treatment_successes = sum(pair["treatment"]["successes"] for pair in pairs)
            control_cost = sum((pair["control"]["cost"] for pair in pairs), Decimal("0"))
            treatment_cost = sum((pair["treatment"]["cost"] for pair in pairs), Decimal("0"))
            point = {
                "verified_pass_rate": treatment_successes / treatment_n - control_successes / control_n,
                "cost_per_task": float(treatment_cost / treatment_n - control_cost / control_n),
            }[metric]
        values = samples[metric]
        interval = ([round(_percentile(values, 0.025), 6), round(_percentile(values, 0.975), 6)]
                    if values else None)
        status = ("cannot_estimate" if point is None or interval is None else
                  "INCONCLUSIVE" if len(pairs) < 30 or interval[0] <= 0 <= interval[1] else
                  "treatment_higher" if point > 0 else "control_higher" if point < 0 else "INCONCLUSIVE")
        result[metric] = {
            "difference": round(point, 6) if point is not None else None,
            "ci95": interval,
            "status": status,
        }
    return {"n_pairs": len(pairs), "iterations": iterations, "seed": seed, "metrics": result}


def evaluate(case: Dict[str, Any], *, iterations: int = 10000, seed: int = 20261129) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != SCHEMA:
        raise PairedExperimentError("case schema must be %s" % SCHEMA)
    experiment_id = str(case.get("experiment_id") or "").strip()
    if not experiment_id:
        raise PairedExperimentError("experiment_id is required")
    if iterations < 100 or iterations > 50000:
        raise PairedExperimentError("iterations must be between 100 and 50000")
    raw_pairs = case.get("pairs")
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise PairedExperimentError("pairs must be a non-empty array")
    pairs = []
    seen = set()
    for index, raw in enumerate(raw_pairs):
        if not isinstance(raw, dict):
            raise PairedExperimentError("pairs[%d] must be an object" % index)
        task_id = str(raw.get("task_id") or "").strip()
        if not task_id:
            raise PairedExperimentError("pairs[%d].task_id is required" % index)
        if task_id in seen:
            raise PairedExperimentError("duplicate task_id: %s" % task_id)
        seen.add(task_id)
        pairs.append({
            "task_id": task_id,
            "control_success": _bool(raw.get("control_success"), "control_success"),
            "treatment_success": _bool(raw.get("treatment_success"), "treatment_success"),
            "control_cost": _dec(raw.get("control_cost"), "control_cost"),
            "treatment_cost": _dec(raw.get("treatment_cost"), "treatment_cost"),
            "control_quality": _dec(raw.get("control_quality"), "control_quality"),
            "treatment_quality": _dec(raw.get("treatment_quality"), "treatment_quality"),
            "control_latency": _dec(raw.get("control_latency"), "control_latency"),
            "treatment_latency": _dec(raw.get("treatment_latency"), "treatment_latency"),
            "proxy_decision": _decision(raw.get("proxy_decision")),
            "experiment_decision": _decision(raw.get("experiment_decision")),
        })

    n = len(pairs)
    control_successes = sum(1 for pair in pairs if pair["control_success"])
    treatment_successes = sum(1 for pair in pairs if pair["treatment_success"])
    b = sum(1 for pair in pairs if pair["control_success"] and not pair["treatment_success"])
    c = sum(1 for pair in pairs if not pair["control_success"] and pair["treatment_success"])
    diff = (c - b) / n
    p_value = _mcnemar_exact(b, c)
    bootstrap = _bootstrap(pairs, iterations, seed)

    control_costs = [pair["control_cost"] for pair in pairs if pair["control_cost"] is not None]
    treatment_costs = [pair["treatment_cost"] for pair in pairs if pair["treatment_cost"] is not None]
    control_quality = [pair["control_quality"] for pair in pairs if pair["control_quality"] is not None]
    treatment_quality = [pair["treatment_quality"] for pair in pairs if pair["treatment_quality"] is not None]
    cost_diff = (_mean(treatment_costs) - _mean(control_costs)
                 if control_costs and treatment_costs else None)
    quality_diff = (_mean(treatment_quality) - _mean(control_quality)
                    if control_quality and treatment_quality else None)

    quality_floor = _dec(case.get("quality_floor"), "quality_floor")
    quality_breach = (quality_floor is not None and treatment_quality
                      and (_mean(treatment_quality) or 0) < float(quality_floor))

    both_directions = [
        pair for pair in pairs
        if pair["proxy_decision"] in ("control", "treatment")
        and pair["experiment_decision"] in ("control", "treatment")
    ]
    disagreements = sum(
        1 for pair in both_directions
        if pair["proxy_decision"] != pair["experiment_decision"])
    proxy_comparison = {
        "cohorts_with_both_directions": len(both_directions),
        "disagreements": disagreements,
        "decision_disagreement_rate": (disagreements / len(both_directions))
        if both_directions else None,
        "status": "estimated" if both_directions else "cannot_estimate",
        "note": "No disagreement rate is defined when neither side gives a direction.",
    }

    if n < 30:
        status = "insufficient_evidence"
    elif quality_breach:
        status = "quality_breach"
    elif bootstrap["success_rate_ci95"][0] <= 0 <= bootstrap["success_rate_ci95"][1]:
        status = "inconclusive"
    elif diff > 0:
        status = "treatment_better"
    else:
        status = "control_better"

    return {
        "schema": SCHEMA,
        "experiment_id": experiment_id,
        "preregistration_ref": str(case.get("preregistration_ref") or ""),
        "allocation": str(case.get("allocation") or "unspecified"),
        "causality": "paired_randomized" if case.get("allocation") == "randomized"
        else "not_established",
        "status": status,
        "n_pairs": n,
        "success": {
            "control": control_successes,
            "treatment": treatment_successes,
            "control_rate": round(control_successes / n, 6),
            "treatment_rate": round(treatment_successes / n, 6),
            "difference": round(diff, 6),
            "discordant_control_only": b,
            "discordant_treatment_only": c,
            "mcnemar_exact_two_sided_p": round(p_value, 6) if p_value is not None else None,
            "bootstrap_95": bootstrap["success_rate_ci95"],
        },
        "cost": {
            "control_per_task": round(_mean(control_costs), 6) if control_costs else None,
            "treatment_per_task": round(_mean(treatment_costs), 6) if treatment_costs else None,
            "difference_per_task": round(cost_diff, 6) if cost_diff is not None else None,
            "bootstrap_95": bootstrap["cost_per_task_ci95"],
            "currency": str(case.get("currency") or ""),
        },
        "quality": {
            "control_mean": round(_mean(control_quality), 6) if control_quality else None,
            "treatment_mean": round(_mean(treatment_quality), 6) if treatment_quality else None,
            "difference": round(quality_diff, 6) if quality_diff is not None else None,
            "floor": str(quality_floor) if quality_floor is not None else None,
            "breach": bool(quality_breach),
        },
        "proxy_comparison": proxy_comparison,
        "boundary": (
            "Paired local tasks only. A winner requires at least 30 pairs, a success interval excluding zero "
            "and no quality breach. The result is not a population estimate, invoice saving or production "
            "tool preference. Proxy disagreement is undefined when no cohort gives a direction."
        ),
    }


def render(payload: Dict[str, Any]) -> str:
    lines = [
        "# Paired tool experiment — %s" % payload["status"],
        "",
        "- Pairs: %d; allocation: %s; causality: %s" % (
            payload["n_pairs"], payload["allocation"], payload["causality"]),
        "- Success: control %d/%d, treatment %d/%d; difference %+.2f pp" % (
            payload["success"]["control"], payload["n_pairs"],
            payload["success"]["treatment"], payload["n_pairs"],
            payload["success"]["difference"] * 100),
        "- McNemar exact two-sided p: %s" % payload["success"]["mcnemar_exact_two_sided_p"],
        "- Paired bootstrap 95%%: %s" % payload["success"]["bootstrap_95"],
        "- Cost difference per task: %s %s" % (
            payload["cost"]["difference_per_task"], payload["cost"]["currency"]),
        "- Quality breach: %s" % payload["quality"]["breach"],
        "- Proxy disagreement: %s" % (
            "%.1f%%" % (payload["proxy_comparison"]["decision_disagreement_rate"] * 100)
            if payload["proxy_comparison"]["decision_disagreement_rate"] is not None
            else "cannot estimate"),
        "",
        "## Boundary",
        "",
        payload["boundary"],
    ]
    return "\n".join(lines) + "\n"
