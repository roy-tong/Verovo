"""Incrementality evidence — statistics, not verdicts (BP r28 p15 third question).

"没有 Agent，这笔交易是否本来也会发生？" is a causal question. Rules cannot
answer it; this module does not pretend to. What it supplies is the honest
statistical layer UNDER such a claim: treatment vs holdout rates, a pooled
two-proportion z-test, and a Newcombe hybrid-score confidence interval for
the difference — the same estimator family the lab's honest-statistics layer
uses, standard library only.

Hard claim boundary, printed on every output: this is evidence ABOUT a
difference, never a billing verdict. A PASS/FAIL is not produced here, by
design — that is the BP's line between 规则判定 and 因果推断, kept visible.

Guards: tiny or one-sided samples return `insufficient_evidence` rather than
a confident-looking p-value; groups are named, never imputed.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import random
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import evidence_review


class IncrementalityError(ValueError):
    pass


def load_groups(path: str, group_col: str = "group",
                outcome_col: str = "converted") -> Dict[str, List[int]]:
    """rows: group in {treatment, holdout}, outcome 0/1."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = [f.strip().lower() for f in (reader.fieldnames or [])]
        if group_col not in fields or outcome_col not in fields:
            raise IncrementalityError(
                "need %r and %r columns; got: %s"
                % (group_col, outcome_col, ", ".join(reader.fieldnames or [])))
        groups: Dict[str, List[int]] = {"treatment": [], "holdout": []}
        for i, row in enumerate(reader):
            row = {(k or "").strip().lower(): (v or "").strip()
                   for k, v in row.items()}
            group = row.get(group_col, "")
            if group not in groups:
                raise IncrementalityError(
                    "line %d: group %r is neither treatment nor holdout"
                    % (i + 2, group))
            outcome = row.get(outcome_col, "").lower()
            if outcome not in ("0", "1", "yes", "no", "true", "false"):
                raise IncrementalityError(
                    "line %d: outcome %r is not a 0/1 value" % (i + 2, outcome))
            groups[group].append(1 if outcome in ("1", "yes", "true") else 0)
    return groups


def _wilson_interval(successes: int, n: int,
                     z: float = 1.959963984540054) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _newcombe_diff_interval(s1: int, n1: int, s2: int, n2: int,
                            z: float = 1.959963984540054) -> Tuple[float, float]:
    """Newcombe hybrid-score interval for p1 - p2 (method 10)."""
    l1, u1 = _wilson_interval(s1, n1, z)
    l2, u2 = _wilson_interval(s2, n2, z)
    d = (s1 / n1 if n1 else 0.0) - (s2 / n2 if n2 else 0.0)
    lower = d - math.sqrt((s1 / n1 - l1) ** 2 + (u2 - s2 / n2) ** 2) if n1 and n2 else -1.0
    upper = d + math.sqrt((u1 - s1 / n1) ** 2 + (s2 / n2 - l2) ** 2) if n1 and n2 else 1.0
    return (max(-1.0, lower), min(1.0, upper))


def analyze(groups: Dict[str, List[int]]) -> Dict[str, Any]:
    t, h = groups["treatment"], groups["holdout"]
    n1, n2 = len(t), len(h)
    s1, s2 = sum(t), sum(h)
    result: Dict[str, Any] = {
        "schema": "verovo.research/incrementality-evidence",
        "schema_version": "0.1.0",
        "treatment": {"n": n1, "converted": s1,
                      "rate": round(s1 / n1, 4) if n1 else None},
        "holdout": {"n": n2, "converted": s2,
                    "rate": round(s2 / n2, 4) if n2 else None},
        "claim_boundary": "statistical evidence about a difference; never a "
                          "billing verdict — rules judge billing, statistics "
                          "speak only here",
    }
    if n1 < 1 or n2 < 1:
        result["verdict_band"] = "insufficient_evidence"
        result["note"] = "one group has no observations; nothing is estimated"
        return result

    p1, p2 = s1 / n1, s2 / n2
    diff = p1 - p2
    pooled = (s1 + s2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    z_value = (diff / se) if se > 0 else None
    p_value = (2 * (1 - 0.5 * (1 + math.erf(abs(z_value) / math.sqrt(2)))) 
               if z_value is not None else None)
    lo, hi = _newcombe_diff_interval(s1, n1, s2, n2)

    result["difference"] = {
        "rate_difference": round(diff, 4),
        "ci95_newcombe": [round(lo, 4), round(hi, 4)],
        "pooled_z": round(z_value, 4) if z_value is not None else None,
        "p_value_two_sided": (round(p_value, 6)
                              if p_value is not None else None),
    }
    if n1 < 30 or n2 < 30:
        result["verdict_band"] = "insufficient_evidence"
        result["note"] = ("n < 30 per arm: the interval is reported but no "
                          "confidence language is earned; plan the next round "
                          "before quoting this")
    elif lo > 0:
        result["verdict_band"] = "positive_difference"
    elif hi < 0:
        result["verdict_band"] = "negative_difference"
    else:
        result["verdict_band"] = "no_detectable_difference"
        result["note"] = "the interval covers zero — say exactly that, no more"
    return result


def report_text(result: Dict[str, Any]) -> str:
    W = 58
    out = ["Incrementality evidence — treatment vs holdout", "=" * W]
    for side in ("treatment", "holdout"):
        g = result[side]
        rate = ("%.1f%%" % (g["rate"] * 100)) if g["rate"] is not None else "—"
        out.append("%-11s n=%-5d converted=%-5d rate=%s"
                   % (side, g["n"], g["converted"], rate))
    out.append("")
    if "difference" in result:
        d = result["difference"]
        out.append("difference: %+.1fpp  CI95 [%+.1fpp, %+.1fpp] (Newcombe)"
                   % (d["rate_difference"] * 100,
                      d["ci95_newcombe"][0] * 100, d["ci95_newcombe"][1] * 100))
        if d.get("p_value_two_sided") is not None:
            out.append("two-sided p (pooled z): %.6f" % d["p_value_two_sided"])
    out.append("band: %s" % result["verdict_band"])
    if result.get("note"):
        out.append(result["note"])
    out.append("")
    out.append(result["claim_boundary"] + ".")
    return "\n".join(out)


CONTENT_AUDIT_SCHEMA = "verovo.content-audit/1"


def load_content_case(path):
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise IncrementalityError("content audit case must be an object")
    return document


def _quality(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise IncrementalityError("%s must be a finite number" % field)
    return float(value)


def _run_removal_job(task, cluster_id, document_ids, job, process_runner):
    if isinstance(job, list):
        job = {"argv": job}
    if not isinstance(job, dict) or not isinstance(job.get("argv"), list) \
            or not job["argv"] or any(not isinstance(arg, str) or not arg for arg in job["argv"]):
        raise IncrementalityError("removal job requires a non-empty argv array")
    timeout = job.get("timeout_seconds", 10)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 120:
        raise IncrementalityError("removal job timeout_seconds must be in (0, 120]")
    output_cap = job.get("max_output_bytes", 65536)
    if isinstance(output_cap, bool) or not isinstance(output_cap, int) or output_cap < 1:
        raise IncrementalityError("removal job max_output_bytes must be positive")
    command_sha = hashlib.sha256(json.dumps(job["argv"], separators=(",", ":")).encode("utf-8")).hexdigest()
    process_id = "content-removal-%s-%s-%s" % (
        hashlib.sha256(str(task["task_id"]).encode("utf-8")).hexdigest()[:8],
        hashlib.sha256(cluster_id.encode("utf-8")).hexdigest()[:8],
        command_sha[:10])
    env = {
        "PATH": os.environ.get("PATH", ""),
        "VEROVO_CONTENT_AUDIT_TASK_ID": str(task["task_id"]),
        "VEROVO_CONTENT_AUDIT_CLUSTER_ID": cluster_id,
        "VEROVO_REMOVED_DOCUMENT_IDS": ",".join(document_ids),
    }
    with tempfile.TemporaryDirectory(prefix="verovo-content-removal-") as work_dir:
        outcome = process_runner(argv=job["argv"], cwd=work_dir, env=env, timeout=timeout)
    stdout = outcome.get("stdout") or b""
    stderr = outcome.get("stderr") or b""
    if isinstance(stdout, str):
        stdout = stdout.encode("utf-8")
    if isinstance(stderr, str):
        stderr = stderr.encode("utf-8")
    error = str(outcome.get("error") or "")
    exit_code = outcome.get("exit_code")
    receipt = {
        "process_id": process_id,
        "task_sha256": hashlib.sha256(str(task["task_id"]).encode("utf-8")).hexdigest(),
        "command_sha256": "sha256:" + command_sha,
        "exit_code": exit_code,
        "stdout_sha256": "sha256:" + hashlib.sha256(stdout).hexdigest(),
        "stderr_sha256": "sha256:" + hashlib.sha256(stderr).hexdigest(),
        "external_api_calls": "not_observed",
    }
    if error or exit_code != 0:
        receipt["error"] = error or "nonzero_exit"
        return None, receipt
    if len(stdout) > output_cap:
        receipt["error"] = "output_limit_exceeded"
        return None, receipt
    try:
        parsed = json.loads(stdout.decode("utf-8"))
        quality = _quality(parsed.get("quality_score"), "removal job quality_score")
    except (ValueError, UnicodeDecodeError, IncrementalityError) as exc:
        receipt["error"] = "invalid_removal_output"
        return None, receipt
    result = {"quality_score": quality}
    if isinstance(parsed.get("verified_success"), bool):
        result["verified_success"] = parsed["verified_success"]
    receipt["status"] = "completed"
    return result, receipt


def content_audit(case, *, process_runner=None):
    if not isinstance(case, dict) or case.get("schema") != "verovo.content-audit-input/1":
        raise IncrementalityError("case schema must be verovo.content-audit-input/1")
    if not str(case.get("audit_id") or "").strip():
        raise IncrementalityError("audit_id is required")
    raw_documents = case.get("documents")
    if not isinstance(raw_documents, list) or not raw_documents:
        raise IncrementalityError("documents must be a non-empty full in-window census")
    documents = []
    seen = set()
    for raw in raw_documents:
        row = evidence_review.content_declaration(raw)
        if row["document_id"] in seen:
            raise IncrementalityError("duplicate document_id %s" % row["document_id"])
        seen.add(row["document_id"])
        documents.append(row)
    by_document = {row["document_id"]: row for row in documents}
    clusters = {}
    for row in documents:
        cluster = clusters.setdefault(row["same_origin_cluster"], {
            "cluster_id": row["same_origin_cluster"], "documents": [],
            "max_inclusion_weight": 0.0, "originality": set(),
        })
        cluster["documents"].append(row)
        cluster["max_inclusion_weight"] = max(cluster["max_inclusion_weight"], row["inclusion_weight"])
        cluster["originality"].add(row["originality"])
    sampling = case.get("sampling") if isinstance(case.get("sampling"), dict) else {}
    default_q = sampling.get("default_probability", 0.1)
    stratum_q = sampling.get("stratum_probabilities") or {}
    for cluster in clusters.values():
        if "suspected_geo" in cluster["originality"]:
            stratum = "suspected_geo"
        elif cluster["max_inclusion_weight"] >= 0.8:
            stratum = "high_weight"
        else:
            stratum = "standard"
        q = stratum_q.get(stratum, default_q)
        if isinstance(q, bool) or not isinstance(q, (int, float)) or not 0 <= q <= 1:
            raise IncrementalityError("sampling probabilities must be between 0 and 1")
        cluster["stratum"] = stratum
        cluster["sample_probability"] = float(q)
    seed = sampling.get("seed", 20261223)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise IncrementalityError("sampling seed must be an integer")
    rng = random.Random(seed)
    for cluster_id in sorted(clusters):
        clusters[cluster_id]["selected"] = rng.random() < clusters[cluster_id]["sample_probability"]

    tasks = case.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise IncrementalityError("tasks must be a non-empty array with recorded removal reruns")
    cluster_rows = []
    for cluster_id, cluster in sorted(clusters.items()):
        base = {
            "cluster_id": cluster_id,
            "document_count": len(cluster["documents"]),
            "max_inclusion_weight": cluster["max_inclusion_weight"],
            "originality": sorted(cluster["originality"]),
            "stratum": cluster["stratum"],
            "sample_probability": cluster["sample_probability"],
            "selected": cluster["selected"],
        }
        if not cluster["selected"]:
            cluster_rows.append({**base, "status": "not_sampled"})
            continue
        relevant = []
        cluster_document_ids = {row["document_id"] for row in cluster["documents"]}
        for task in tasks:
            if not isinstance(task, dict) or not isinstance(task.get("document_ids"), list):
                raise IncrementalityError("every task needs document_ids")
            if any(document_id in cluster_document_ids for document_id in task["document_ids"]):
                relevant.append(task)
        if not relevant:
            cluster_rows.append({**base, "status": "UNCHECKED", "reason": "no task used this cluster"})
            continue
        baseline_scores = []
        removal_scores = []
        baseline_success = []
        removal_success = []
        missing = 0
        receipts = []
        for task in relevant:
            unknown_documents = set(task["document_ids"]) - set(by_document)
            if unknown_documents:
                raise IncrementalityError("task references documents outside the census")
            baseline = task.get("baseline")
            job = (task.get("removal_jobs") or {}).get(cluster_id)
            if not isinstance(baseline, dict):
                missing += 1
                continue
            if job is not None:
                authorization = case.get("authorization") if isinstance(case.get("authorization"), dict) else {}
                if authorization.get("local_only") is not True or not str(authorization.get("authorized_by") or "").strip():
                    raise IncrementalityError("executing removal_jobs requires authorization.authorized_by and local_only=true")
                if process_runner is None:
                    raise IncrementalityError("executing removal_jobs requires an explicit process_runner")
                removed_ids = sorted(set(task["document_ids"]) & cluster_document_ids)
                removal, receipt = _run_removal_job(
                    task, cluster_id, removed_ids, job, process_runner)
                receipts.append(receipt)
            else:
                removal = (task.get("removal_results") or {}).get(cluster_id)
            if not isinstance(removal, dict):
                missing += 1
                continue
            baseline_scores.append(_quality(baseline.get("quality_score"), "baseline quality"))
            removal_scores.append(_quality(removal.get("quality_score"), "removal quality"))
            if isinstance(baseline.get("verified_success"), bool) and isinstance(removal.get("verified_success"), bool):
                baseline_success.append(baseline["verified_success"])
                removal_success.append(removal["verified_success"])
        if missing or not baseline_scores:
            cluster_rows.append({
                **base, "status": "UNCHECKED", "missing_rerun_tasks": missing,
                "execution_receipts": receipts,
            })
            continue
        baseline_mean = sum(baseline_scores) / len(baseline_scores)
        removal_mean = sum(removal_scores) / len(removal_scores)
        value_delta = baseline_mean - removal_mean
        success_delta = None
        if len(baseline_success) == len(relevant) and len(removal_success) == len(relevant):
            success_delta = (
                sum(int(value) for value in baseline_success) / len(baseline_success)
                - sum(int(value) for value in removal_success) / len(removal_success)
            )
        classification = ("positive_contribution" if value_delta > 0 else
                          "negative_misleading" if value_delta < 0 else "high_window_zero_gain")
        cluster_rows.append({
            **base,
            "status": "measured",
            "tasks": len(relevant),
            "baseline_quality": baseline_mean,
            "removal_quality": removal_mean,
            "decision_quality_gain": value_delta,
            "verified_success_gain": success_delta,
            "classification": classification,
            "execution_receipts": receipts,
        })

    strata_rows = []
    for stratum in ("standard", "high_weight", "suspected_geo"):
        population = [row for row in cluster_rows if row["stratum"] == stratum]
        if not population:
            continue
        measured = [row for row in population if row["status"] == "measured"]
        selected_missing = [row for row in population if row["selected"] and row["status"] != "measured"]
        estimate = sum(row["decision_quality_gain"] / row["sample_probability"] for row in measured) if measured else None
        strata_rows.append({
            "stratum": stratum,
            "population_clusters": len(population),
            "selected_clusters": sum(row["selected"] for row in population),
            "measured_clusters": len(measured),
            "estimator": "horvitz_thompson_inverse_probability",
            "estimated_total_decision_quality_gain": estimate,
            "status": "partial" if selected_missing else "measured" if measured else "UNCHECKED",
        })
    fraud_rows = [{
        "cluster_id": row["cluster_id"],
        "classification": row["classification"],
        "decision_quality_gain": row["decision_quality_gain"],
        "max_inclusion_weight": row["max_inclusion_weight"],
        "review_required": True,
    } for row in cluster_rows if row["status"] == "measured"
        and row["max_inclusion_weight"] >= 0.5 and row["decision_quality_gain"] <= 0]
    complete_estimates = [row for row in strata_rows if row["estimated_total_decision_quality_gain"] is not None]
    executed_job_count = sum(len(row.get("execution_receipts") or []) for row in cluster_rows)
    return {
        "schema": CONTENT_AUDIT_SCHEMA,
        "audit_id": case["audit_id"],
        "census": documents,
        "clusters": cluster_rows,
        "sampling": {
            "seed": seed,
            "pre_registered": sampling.get("pre_registered") is True,
            "estimator": "stratified_cluster_sampling_with_inverse_probability_weights",
        },
        "value_audit": {
            "by_stratum": strata_rows,
            "estimated_total_decision_quality_gain": (
                sum(row["estimated_total_decision_quality_gain"] for row in complete_estimates)
                if complete_estimates else None
            ),
            "status": "partial" if any(row["status"] == "partial" for row in strata_rows)
                      else "measured" if complete_estimates else "UNCHECKED",
        },
        "fraud_geo_audit": fraud_rows,
        "exploratory_holdout_required": sampling.get("pre_registered") is not True,
        "counterfactual_source": (
            "executed_local_removal_jobs_with_command_and_output_hashes" if executed_job_count
            else "recorded_same_origin_cluster_removal_reruns"
        ),
        "executed_removal_jobs": executed_job_count,
        "boundary": (
            "The census covers every supplied in-window document without raw text. Removal results come from "
            "executed local jobs when receipts are present and otherwise from supplied recorded results. "
            "Inverse-probability estimates use only measured sampled clusters; failed or missing reruns remain "
            "UNCHECKED. suspected_geo is a review signal, not a fraud verdict."
        ),
    }


def render_content_audit(payload):
    lines = ["# Content source audit — %s" % payload["audit_id"], ""]
    lines.append("- Full in-window documents: %d; same-origin clusters: %d" % (
        len(payload["census"]), len(payload["clusters"])))
    for row in payload["value_audit"]["by_stratum"]:
        lines.append("- %s: %s; gain estimate=%s" % (
            row["stratum"], row["status"], row["estimated_total_decision_quality_gain"]))
    lines.append("- Fraud/GEO review clusters: %d" % len(payload["fraud_geo_audit"]))
    lines.append("- Exploratory holdout required: %s" % payload["exploratory_holdout_required"])
    lines += ["", payload["boundary"]]
    return "\n".join(lines) + "\n"
