"""Map OVO capability-usage events into Verovo candidate observations.

This adapter deliberately keeps Verovo's grain discipline:

* an OVO event is an observation, not automatically an Operation;
* a span or invocation is not automatically an Attempt;
* delivery is not acceptance, and acceptance is not buyer-verified value;
* unknown cost stays unknown and is never filled with zero.

The output uses the same candidate row shape as ``telemetry_adapter._row`` so it
can go through the existing normalization and batch path.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from .telemetry_adapter import BATCH_SCHEMA, _candidate_fields, _row, _text

SCHEMA = "verovo.telemetry-observation/1"
BOUNDARY = ("OVO 运行事件是 Provider-side Evidence，不是买方核验；"
            "Span/调用不等于 Operation/Attempt，交付不等于验收，验收不等于经济价值。")

_ATTEMPT_START = {"capability.invoked"}
_ATTEMPT_END = {"capability.completed", "capability.failed", "capability.blocked",
                "capability.fallback"}
_OUTCOME = {"delivery.ready", "delivery.accepted", "delivery.rejected"}
_TASK = {"task.started", "task.blocked", "task.delivered", "task.failed",
         "job.submitted", "job.started", "job.interrupted", "job.recovered",
         "job.delivered", "job.failed"}


def _candidate_kind(event_type: str) -> str:
    if event_type in _ATTEMPT_START:
        return "attempt_started"
    if event_type in _ATTEMPT_END:
        return "attempt_completed"
    if event_type in _OUTCOME:
        return "outcome_candidate"
    if event_type in _TASK:
        return "task_observation"
    return "usage_observation"


def from_capability_usage(row: Dict[str, Any]) -> Dict[str, Any]:
    if row.get("schema") != "ovo.capability-usage/2":
        raise ValueError("expected an ovo.capability-usage/2 event")
    identity = row.get("identity")
    collection = row.get("collection")
    execution = row.get("execution")
    if not isinstance(identity, dict) or not isinstance(collection, dict) \
            or not isinstance(execution, dict):
        raise ValueError("OVO event is missing identity, collection or execution")
    event_id = _text(row.get("event_id"))
    trace_id = _text(identity.get("trace_id"))
    span_id = _text(identity.get("span_id"))
    if not event_id or not trace_id or not span_id:
        raise ValueError("OVO event requires event, trace and span identity")
    event_type = _text(row.get("event_type"))
    if not event_type:
        raise ValueError("OVO event requires an event type")
    product = _text((row.get("product") or {}).get("name"))
    invocation = _text(identity.get("invocation_id"))
    declared_attempt = _text(identity.get("attempt_id"))
    if declared_attempt:
        attempt_id = declared_attempt
        attempt_source = "declared"
    else:
        attempt_id = "attempt_" + hashlib.sha256(
            "|".join((product, trace_id, span_id, invocation)).encode("utf-8")).hexdigest()[:24]
        attempt_source = "derived"
    observed_at = _text(row.get("observed_at")) or _text(row.get("occurred_at"))
    observed = _row(
        "ovo-capability-usage",
        operation_id="",  # never group events into an Operation without evidence
        source_record_id=event_id,
        trace_id=trace_id,
        span_id=span_id,
        attempt_id=attempt_id,
        economic_operation_id="",
        task_id=_text(identity.get("task_id")),
        run_id=_text(identity.get("run_id")),
        observed_at=observed_at,
        grain="event",
        external_ids={
            "event_id": event_id,
            "attempt_id": attempt_id,
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": _text(identity.get("parent_span_id")),
            "invocation_id": _text(identity.get("invocation_id")),
            "task_id": _text(identity.get("task_id")),
            "run_id": _text(identity.get("run_id")),
            "installation_ref": _text(identity.get("installation_ref")),
            "product": product,
            "product_version": _text((row.get("product") or {}).get("version")),
            "capability_id": _text(row.get("capability_id")),
            "scenario_id": _text(row.get("scenario_id")),
            "source_instance_id": _text(collection.get("source_instance_id")),
            "source_sequence": collection.get("source_sequence"),
        },
        provenance={
            "source": "ovo-capability-usage",
            "candidate_kind": _candidate_kind(event_type),
            "event_type": event_type,
            "product_event": _text(row.get("product_event")),
            "execution_status": _text(execution.get("status")),
            "consent_scope": _text((row.get("consent") or {}).get("scope")),
            "run_bound": bool(_text(identity.get("run_id"))),
            "task_bound": bool(_text(identity.get("task_id"))),
            "attempt_bound": event_type in (_ATTEMPT_START | _ATTEMPT_END),
            "attempt_id": attempt_id,
            "attempt_source": attempt_source,
            "operation_bound": False,
            "provider_side_evidence": True,
            "buyer_acceptance_verified": False,
            "financialized": False,
        },
        candidate=_candidate_fields(row),
    )
    observed["candidate_kind"] = _candidate_kind(event_type)
    observed["duration_ms"] = execution.get("duration_ms")
    observed["retry_count"] = int(execution.get("retry_count") or 0)
    observed["fallback_code"] = _text(execution.get("fallback_code"))
    observed["error_code"] = _text(execution.get("error_code"))
    observed["collection_health"] = {
        "source_instance_id": _text(collection.get("source_instance_id")),
        "source_sequence": int(collection.get("source_sequence") or 0),
        "sequence_epoch": _text(collection.get("sequence_epoch")),
        "dropped_since_last_report": int(collection.get("dropped_since_last_report") or 0),
    }
    return observed


def from_result_receipt(row: Dict[str, Any]) -> Dict[str, Any]:
    if row.get("schema") != "ovo.result-receipt/1":
        raise ValueError("expected an ovo.result-receipt/1 document")
    receipt_id = _text(row.get("receipt_id"))
    if not receipt_id:
        raise ValueError("result receipt requires a receipt id")
    observed = _row(
        "ovo-result-receipt",
        operation_id="",
        source_record_id=receipt_id,
        economic_operation_id="",
        task_id=_text(row.get("task_id")),
        run_id=_text(row.get("run_id")),
        observed_at=_text(row.get("observed_at")) or _text(row.get("occurred_at")),
        grain="outcome",
        external_ids={
            "receipt_id": receipt_id,
            "task_id": _text(row.get("task_id")),
            "run_id": _text(row.get("run_id")),
            "subject_ref": ("subject_" + hashlib.sha256(
                _text(row.get("subject_id")).encode("utf-8")).hexdigest()[:24]
                if _text(row.get("subject_id")) else ""),
            "origin_product": _text(row.get("origin_product")),
            "origin_version": _text(row.get("origin_version")),
        },
        provenance={
            "source": "ovo-result-receipt",
            "candidate_kind": "outcome_candidate",
            "assertion": _text(row.get("assertion")),
            "qualification": _text(row.get("qualification")),
            "verification_state": _text(row.get("verification_state")),
            "subject_pseudonymized": bool(_text(row.get("subject_id"))),
            "human_review": _text(row.get("human_review")),
            "provider_side_evidence": True,
            "buyer_acceptance_verified": False,
            "financialized": False,
        },
    )
    observed["candidate_kind"] = "outcome_candidate"
    return observed


def from_acceptance_record(row: Dict[str, Any]) -> Dict[str, Any]:
    if row.get("schema") != "ovo.acceptance-record/1":
        raise ValueError("expected an ovo.acceptance-record/1 document")
    acceptance_id = _text(row.get("acceptance_id"))
    if not acceptance_id:
        raise ValueError("acceptance record requires an acceptance id")
    observed = _row(
        "ovo-acceptance-record",
        operation_id="",
        source_record_id=acceptance_id,
        trace_id=_text(row.get("trace_id")),
        economic_operation_id="",
        observed_at=_text(row.get("checked_at")),
        grain="acceptance",
        external_ids={
            "acceptance_id": acceptance_id,
            "contract_id": _text(row.get("contract_id")),
            "deliverable_id": _text(row.get("deliverable_id")),
            "trace_id": _text(row.get("trace_id")),
            "criterion": _text(row.get("criterion")),
        },
        provenance={
            "source": "ovo-acceptance-record",
            "candidate_kind": "outcome_evidence",
            "verdict": _text(row.get("verdict")),
            "checked_by": _text(row.get("checked_by")),
            "provider_side_evidence": True,
            "buyer_acceptance_verified": False,
            "financialized": False,
        },
    )
    observed["candidate_kind"] = "outcome_evidence"
    return observed


def to_batch(observations: List[Dict[str, Any]], *, source: str) -> Dict[str, Any]:
    grains = sorted({str(row.get("grain") or "unknown") for row in observations})
    return {
        "schema": BATCH_SCHEMA,
        "source": source,
        "observations": observations,
        "count": len(observations),
        "grains": grains,
        "rejects": [],
        "boundary": BOUNDARY,
    }
