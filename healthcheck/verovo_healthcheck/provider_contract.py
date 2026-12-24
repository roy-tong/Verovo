"""Validate REA-inspired Provider Manifests and compute local admission."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List


DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
SNAPSHOT_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
INTEGRATION_MODES = {"file", "process", "http", "embedded"}
CHECK_STATUSES = {"pass", "fail", "unknown"}
CLEANUP_STATUSES = {"released", "retained", "unknown"}
COVERAGE_STATUSES = {"complete", "partial", "unknown"}
LIMIT_FIELDS = ("input_bytes", "output_bytes", "depth", "cpu_seconds", "timeout_ms")
COVERAGE_COUNTS = ("matched", "unmatched", "duplicates", "rejected", "omitted")


class ProviderContractError(ValueError):
    pass


def _object(value: Any, required: List[str], optional: List[str], label: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ProviderContractError("%s must be an object" % label)
    for field in required:
        if field not in value:
            raise ProviderContractError("%s.%s: missing required field" % (label, field))
    unknown = set(value) - set(required) - set(optional)
    if unknown:
        raise ProviderContractError("%s: unknown field %s" % (label, sorted(unknown)[0]))
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProviderContractError("%s must be a non-empty string" % label)
    return value


def _integer(value: Any, label: str, positive: bool) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProviderContractError("%s must be an integer" % label)
    if positive and value <= 0:
        raise ProviderContractError("%s must be positive" % label)
    if not positive and value < 0:
        raise ProviderContractError("%s must be non-negative" % label)
    return value


def _validate(document: Any) -> Dict[str, Any]:
    root = _object(document, [
        "schema",
        "adapter_id",
        "engine",
        "source",
        "readiness_checks",
        "limits",
        "coverage",
        "cleanup",
        "raw_snapshot_refs",
        "normalization_rule_version",
    ], [], "manifest")
    if root["schema"] != "verovo.provider-manifest/0.1":
        raise ProviderContractError("schema must be verovo.provider-manifest/0.1")
    _text(root["adapter_id"], "adapter_id")

    engine = _object(root["engine"], ["id", "version", "integration_mode"], ["executable_sha256"], "engine")
    _text(engine["id"], "engine.id")
    _text(engine["version"], "engine.version")
    if engine["integration_mode"] not in INTEGRATION_MODES:
        raise ProviderContractError("engine.integration_mode is unsupported")
    digest = engine.get("executable_sha256")
    if engine["integration_mode"] == "process" and digest is None:
        raise ProviderContractError("engine.executable_sha256 is required for process engines")
    if digest is not None and (not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest)):
        raise ProviderContractError("engine.executable_sha256 must be 64 lowercase hex characters")

    source = _object(root["source"], [
        "party", "control_domain", "collector_party", "collection_method",
    ], [], "source")
    for field in ("party", "control_domain", "collector_party", "collection_method"):
        _text(source[field], "source.%s" % field)

    checks = root["readiness_checks"]
    if not isinstance(checks, list) or not checks:
        raise ProviderContractError("readiness_checks must be a non-empty array")
    for index, check_value in enumerate(checks):
        label = "readiness_checks[%d]" % index
        check = _object(check_value, ["check_id", "status", "required", "observed"], [], label)
        _text(check["check_id"], "%s.check_id" % label)
        if check["status"] not in CHECK_STATUSES:
            raise ProviderContractError("%s.status is unsupported" % label)
        if not isinstance(check["required"], bool):
            raise ProviderContractError("%s.required must be boolean" % label)
        _text(check["observed"], "%s.observed" % label)

    limits = _object(root["limits"], list(LIMIT_FIELDS), [], "limits")
    for field in LIMIT_FIELDS:
        _integer(limits[field], "limits.%s" % field, positive=True)

    coverage = _object(root["coverage"], ["status"] + list(COVERAGE_COUNTS), [], "coverage")
    if coverage["status"] not in COVERAGE_STATUSES:
        raise ProviderContractError("coverage.status is unsupported")
    for field in COVERAGE_COUNTS:
        _integer(coverage[field], "coverage.%s" % field, positive=False)

    cleanup = _object(root["cleanup"], ["status"], ["reason"], "cleanup")
    if cleanup["status"] not in CLEANUP_STATUSES:
        raise ProviderContractError("cleanup.status is unsupported")
    if "reason" in cleanup:
        _text(cleanup["reason"], "cleanup.reason")

    refs = root["raw_snapshot_refs"]
    if not isinstance(refs, list) or not refs:
        raise ProviderContractError("raw_snapshot_refs must be a non-empty array")
    for ref in refs:
        if not isinstance(ref, str) or not SNAPSHOT_RE.fullmatch(ref):
            raise ProviderContractError("raw_snapshot_refs must contain sha256 digests")
    if len(set(refs)) != len(refs):
        raise ProviderContractError("raw_snapshot_refs must be unique")
    _text(root["normalization_rule_version"], "normalization_rule_version")
    return root


def evaluate_manifest(document: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a manifest and return local admission without contacting an engine."""
    manifest = _validate(document)
    reasons = []
    admission = "admit"
    cleanup_status = manifest["cleanup"]["status"]
    if cleanup_status != "released":
        admission = "refuse"
        reasons.append("cleanup status is %s; a new run is not admitted" % cleanup_status)
    for check in manifest["readiness_checks"]:
        if check["status"] == "pass":
            continue
        reason = "%s check %s: %s" % (
            "required" if check["required"] else "optional",
            check["check_id"],
            check["status"],
        )
        reasons.append(reason)
        if check["required"]:
            admission = "refuse"
        elif admission != "refuse":
            admission = "degrade"
    return {
        "schema": "verovo.provider-admission/0.1",
        "adapter_id": manifest["adapter_id"],
        "admission": admission,
        "reasons": reasons,
        "coverage": dict(manifest["coverage"]),
        "cleanup_status": cleanup_status,
        "live_engine_contacted": False,
    }


def load_manifest(path: str) -> Dict[str, Any]:
    """Read and evaluate one local JSON manifest."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderContractError("cannot read manifest: %s" % exc) from exc
    return evaluate_manifest(document)


PROVIDER_DIAGNOSTIC_SCHEMA = "verovo.provider-distribution-diagnostic/1"


def _provider_flag(row, field, provider_id):
    value = row.get(field)
    if isinstance(value, dict):
        if provider_id not in value:
            return None
        value = value[provider_id]
    elif str(row.get("selected_candidate_id") or "") != provider_id:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value > 0
    text = str(value or "").strip().lower()
    if text in ("true", "yes", "1"):
        return True
    if text in ("false", "no", "0"):
        return False
    return None


def build_distribution_diagnostic(case, provider_id, *, authorized_by):
    if not isinstance(case, dict) or case.get("schema") != "verovo.provider-diagnostic-input/1":
        raise ProviderContractError("case schema must be verovo.provider-diagnostic-input/1")
    if not str(authorized_by or "").strip():
        raise ProviderContractError("named buyer authorization is required")
    authorization = case.get("buyer_authorization")
    if not isinstance(authorization, dict) \
            or authorization.get("redaction") != "hash_only" \
            or authorization.get("commercial_separation") is not True:
        raise ProviderContractError("buyer_authorization requires hash_only redaction and commercial_separation=true")
    if not str(provider_id or "").strip():
        raise ProviderContractError("provider_id is required")
    rows = case.get("decision_opportunities")
    if not isinstance(rows, list) or not rows:
        raise ProviderContractError("decision_opportunities must be a non-empty array")

    task_ids = set()
    retrieved = set()
    selected = set()
    executed = set()
    merged = set()
    accepted = set()
    unknown = {stage: set() for stage in ("retrieved", "selected", "executed", "merged_context", "accepted")}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ProviderContractError("decision_opportunities[%d] must be an object" % index)
        task_id = str(row.get("task_id") or "").strip()
        if not task_id:
            raise ProviderContractError("every decision requires task_id")
        task_ids.add(task_id)
        retrieved_ids = row.get("retrieved_candidate_ids")
        if not isinstance(retrieved_ids, list):
            unknown["retrieved"].add(task_id)
        elif provider_id in retrieved_ids:
            retrieved.add(task_id)
        selected_id = str(row.get("selected_candidate_id") or "")
        if not selected_id:
            unknown["selected"].add(task_id)
        elif selected_id == provider_id:
            selected.add(task_id)
        executed_ids = row.get("executed_candidate_ids")
        if isinstance(executed_ids, list):
            if provider_id in executed_ids:
                executed.add(task_id)
        elif selected_id == provider_id and row.get("execution_status") is not None:
            if str(row["execution_status"]).lower() in ("ok", "success", "succeeded", "completed"):
                executed.add(task_id)
        elif selected_id == provider_id:
            unknown["executed"].add(task_id)
        retained = _provider_flag(row, "merged_context_retained", provider_id)
        if retained is True:
            merged.add(task_id)
        elif retained is None and selected_id == provider_id:
            unknown["merged_context"].add(task_id)
        cited = _provider_flag(row, "cited_in_output", provider_id)
        verified = row.get("verified_success")
        if cited is True and verified is True:
            accepted.add(task_id)
        elif (cited is None or not isinstance(verified, bool)) and selected_id == provider_id:
            unknown["accepted"].add(task_id)

    total = len(task_ids)
    stage_rows = []
    previous = 0
    for stage_id, label, observed in (
        ("retrieved", "召回", retrieved),
        ("selected", "选中", selected),
        ("executed", "执行", executed),
        ("merged_context", "上下文合并", merged),
        ("accepted", "最终采纳", accepted),
    ):
        count = len(observed & task_ids)
        loss = max(previous - count, 0) if stage_id != "retrieved" else total - count
        if unknown[stage_id] & task_ids:
            loss = None
        stage_rows.append({
            "stage": stage_id,
            "label": label,
            "tasks": count,
            "share_of_comparable_tasks": count / total if total else None,
            "loss_from_previous_stage": loss,
            "unobservable_tasks": len(unknown[stage_id] & task_ids),
        })
        previous = count
    recommendations = []
    parameters = (
        ("retrieved", "retrieval_coverage_and_source_registration", "扩大已授权来源覆盖后冻结同题集复测"),
        ("selected", "candidate_relevance_and_presentation", "检查候选相关性与呈现顺序，使用槽位轮换复测"),
        ("executed", "execution_reliability", "按错误码拆分执行失败后复测"),
        ("merged_context", "context_quota_and_dedup", "固定返回做合并配额消融，再用新 holdout 复测"),
        ("accepted", "answer_citation_and_verified_quality", "检查引用与业务验收差距后复测"),
    )
    for stage_id, parameter, action in parameters:
        row = next(item for item in stage_rows if item["stage"] == stage_id)
        if row["loss_from_previous_stage"] is not None and row["loss_from_previous_stage"] > 0:
            recommendations.append({"stage": stage_id, "retest_parameter": parameter, "action": action})
    canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "schema": PROVIDER_DIAGNOSTIC_SCHEMA,
        "provider_id": provider_id,
        "comparable_tasks": total,
        "task_set_sha256": "sha256:" + hashlib.sha256(canonical).hexdigest(),
        "stages": stage_rows,
        "retest_recommendations": recommendations,
        "privacy": {
            "projection": "aggregate_counts_only",
            "raw_task_ids_included": False,
            "queries_prompts_or_buyer_text_included": False,
            "authorized_by": authorized_by.strip(),
        },
        "commercial_separation": {
            "paid_placement": False,
            "payment_can_change_natural_order": False,
            "diagnostic_payment_changes_benchmark": False,
        },
        "boundary": "Blinded aggregate diagnostics only. Counts are limited to the authorized comparable set; unobservable stages are not failures or zero.",
    }
