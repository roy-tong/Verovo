"""Normalize real external telemetry files into candidate Verovo observations."""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List

SCHEMA = "verovo.telemetry-observation/1"
BATCH_SCHEMA = "verovo.telemetry-batch/1"
BOUNDARY = ("遥测数据是候选观察，不是已核验账单；缺失成本/币种保持 unknown，"
            "不跨币种求和，也不替代买方审计")


class TelemetryBatchError(ValueError):
    """An unreadable source container that invalidates the whole batch."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join(_text(item) for item in value if _text(item))
    return str(value).strip()


def _int(value: Any):
    if value is None or _text(value) == "":
        return None
    if isinstance(value, bool):
        raise ValueError("token count must be a non-negative integer")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError("token count must be a non-negative integer: %r" % (value,))
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        raise ValueError("token count must be a non-negative integer: %r" % (value,))
    return int(number)


def _cost(value: Any):
    if value is None or _text(value) == "":
        return None
    if isinstance(value, bool):
        raise ValueError("cost must be a finite non-negative decimal")
    try:
        number = Decimal(_text(value))
    except (InvalidOperation, ValueError):
        raise ValueError("cost must be a finite non-negative decimal: %r" % (value,))
    if not number.is_finite() or number < 0:
        raise ValueError("cost must be a finite non-negative decimal: %r" % (value,))
    if number == 0:
        return "0"
    return format(number, "f")


def _first(row: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_container(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return None
    if text[0] not in "[{":
        return value
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("candidate observation contains invalid JSON") from exc


def _candidate_id_list(value: Any, field: str):
    value = _json_container(value)
    if value is None:
        return None
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError("%s must be an array of non-empty candidate IDs" % field)
    result = [item.strip() for item in value]
    if len(set(result)) != len(result):
        raise ValueError("%s must not contain duplicate candidate IDs" % field)
    return result


def _candidate_slots(value: Any, field: str):
    value = _json_container(value)
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 1:
            raise ValueError("%s slots must be 1-based integers" % field)
        return value
    if not isinstance(value, dict):
        raise ValueError("%s must be a candidate-to-slot object" % field)
    result = {}
    for candidate, slot in value.items():
        if not isinstance(candidate, str) or not candidate.strip():
            raise ValueError("%s contains an empty candidate ID" % field)
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise ValueError("%s slots must be 1-based integers" % field)
        result[candidate.strip()] = slot
    return result


def _survival(value: Any, field: str):
    value = _json_container(value)
    if isinstance(value, dict):
        return {str(candidate): _survival(item, field) for candidate, item in value.items()}
    if value is None or isinstance(value, bool):
        return value
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("%s must be a boolean or a ratio between 0 and 1" % field) from exc
    if not number.is_finite() or number < 0 or number > 1:
        raise ValueError("%s must be a boolean or a ratio between 0 and 1" % field)
    return int(number) if number == number.to_integral_value() else float(number)


def _cited(value: Any):
    value = _json_container(value)
    if isinstance(value, dict):
        return {str(candidate): _cited(item) for candidate, item in value.items()}
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "yes", "1"):
        return True
    if text in ("false", "no", "0"):
        return False
    raise ValueError("cited_in_output must be a boolean or candidate-to-boolean object")


def _candidate_fields(source: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    def get(field):
        return source.get(prefix + field)

    selection_source = _text(get("selection_source")).lower() or None
    if selection_source and selection_source not in ("agent", "router", "forced", "user"):
        raise ValueError("selection_source must be agent, router, forced or user")
    return {
        "candidate_id": _text(get("candidate_id")) or None,
        "retrieved_candidate_ids": _candidate_id_list(get("retrieved_candidate_ids"), "retrieved_candidate_ids"),
        "presented_candidate_ids": _candidate_id_list(get("presented_candidate_ids"), "presented_candidate_ids"),
        "presentation_order": _candidate_slots(get("presentation_order"), "presentation_order"),
        "selection_source": selection_source,
        "selected_candidate_id": _text(get("selected_candidate_id")) or None,
        "merged_context_retained": _survival(get("merged_context_retained"), "merged_context_retained"),
        "merged_context_order": _candidate_slots(get("merged_context_order"), "merged_context_order"),
        "cited_in_output": _cited(get("cited_in_output")),
        "hit_candidate_ids": _candidate_id_list(get("hit_candidate_ids"), "hit_candidate_ids"),
    }


def _row(source: str, *, operation_id: Any = "", model: Any = "",
         input_tokens=None, output_tokens=None, cost: Any = None,
         currency: Any = "", observed_at: Any = "", provenance=None,
         grain: str = "event", external_ids=None,
         source_record_id: Any = "", trace_id: Any = "", span_id: Any = "",
         request_id: Any = "", attempt_id: Any = "", economic_operation_id: Any = "",
         task_id: Any = "", run_id: Any = "", candidate=None) -> Dict[str, Any]:
    amount = _cost(cost)
    identifiers = external_ids or {}
    economic = _text(economic_operation_id) or _text(operation_id)
    source_record = _text(source_record_id) or economic
    identity_status = "identified" if economic else ("candidate" if source_record else "missing")
    return {
        "schema": SCHEMA, "source": source,
        # Semantic isolation (R12): ``operation_id`` is non-empty ONLY when an
        # explicit ``economic_operation_id`` is present. Raw spans, requests,
        # sessions, runs and daily rows keep their identity in ``source_record_id``
        # and typed protocol fields (span_id/request_id/run_id).
        "operation_id": economic, "model": _text(model),
        "source_record_id": source_record,
        "trace_id": _text(trace_id), "span_id": _text(span_id),
        "request_id": _text(request_id), "attempt_id": _text(attempt_id),
        "economic_operation_id": economic,
        "task_id": _text(task_id), "run_id": _text(run_id),
        "input_tokens": _int(input_tokens), "output_tokens": _int(output_tokens),
        "cost": amount, "currency": _text(currency).upper(),
        "unknown_cost": amount is None,
        "observed_at": _text(observed_at), "ingested_at": _now(),
        "grain": str(grain), "external_ids": identifiers,
        "charge_id": _text(identifiers.get("charge_id")),
        "identity_status": identity_status,
        "identity_kind": (
            "economic_operation" if economic else
            "source_candidate" if source_record else "missing"),
        "provenance": provenance or {}, "boundary": BOUNDARY,
        **(candidate or _candidate_fields({})),
    }


def _otel_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in value:
            return value[key]
    return value


def _otel_attributes(span: Dict[str, Any]) -> Dict[str, Any]:
    raw = span.get("attributes")
    if isinstance(raw, dict):
        return raw
    if raw is not None and not isinstance(raw, list):
        raise TelemetryBatchError("OTel attributes must be an array or object")
    result = {}
    for item in raw or []:
        if isinstance(item, dict) and _text(item.get("key")):
            result[_text(item["key"])] = _otel_value(item.get("value"))
    return result


def _nano_time(value: Any) -> str:
    if value in (None, ""):
        return ""
    try:
        seconds = Decimal(str(value)) / Decimal(1_000_000_000)
        return datetime.fromtimestamp(float(seconds), timezone.utc).isoformat()
    except (InvalidOperation, ValueError, OverflowError, OSError):
        raise ValueError("invalid OTel startTimeUnixNano: %r" % (value,))


def from_otel_span(span: Dict[str, Any]) -> Dict[str, Any]:
    attrs = _otel_attributes(span)
    span_id = _first(span, "span_id", "spanId") or ""
    trace_id = _first(span, "trace_id", "traceId") or ""
    return _row(
        "otel", source_record_id=span_id, span_id=span_id, trace_id=trace_id,
        economic_operation_id=_first(attrs, "verovo.economic_operation_id"),
        model=_first(attrs, "gen_ai.request.model", "gen_ai.response.model"),
        input_tokens=_first(attrs, "gen_ai.usage.input_tokens", "gen_ai.usage.prompt_tokens"),
        output_tokens=_first(attrs, "gen_ai.usage.output_tokens", "gen_ai.usage.completion_tokens"),
        cost=_first(attrs, "verovo.cost", "gen_ai.usage.cost"),
        currency=_first(attrs, "verovo.currency"),
        observed_at=_nano_time(span.get("startTimeUnixNano")) if span.get("startTimeUnixNano") else
        _first(span, "start_time", "timestamp", "startTime"),
        provenance={"source": "otel-genai", "attributes": sorted(attrs)[:20]},
        grain="span", external_ids={
            "span_id": _text(span_id), "trace_id": _text(trace_id),
            "charge_id": _text(_first(attrs, "verovo.charge_id", "charge_id")),
        },
        candidate=_candidate_fields(attrs, "verovo."),
    )


def from_litellm(row: Dict[str, Any]) -> Dict[str, Any]:
    usage = row.get("usage") if isinstance(row.get("usage"), dict) else {}
    request_id = _first(row, "request_id", "requestId", "id") or ""
    candidate_source = dict(row.get("metadata") or {}) if isinstance(row.get("metadata"), dict) else {}
    candidate_source.update(row)
    return _row(
        "litellm", source_record_id=request_id, request_id=request_id,
        economic_operation_id=row.get("economic_operation_id"),
        model=row.get("model"),
        input_tokens=_first(row, "prompt_tokens", "input_tokens") if
        _first(row, "prompt_tokens", "input_tokens") is not None else _first(usage, "prompt_tokens", "input_tokens"),
        output_tokens=_first(row, "completion_tokens", "output_tokens") if
        _first(row, "completion_tokens", "output_tokens") is not None else _first(usage, "completion_tokens", "output_tokens"),
        cost=_first(row, "response_cost", "cost", "spend"),
        currency=_first(row, "currency"),
        observed_at=_first(row, "startTime", "start_time", "timestamp"),
        provenance={"source": "litellm-usage"}, grain="request",
        external_ids={"request_id": _text(request_id), "charge_id": _text(row.get("charge_id"))},
        candidate=_candidate_fields(candidate_source),
    )


def from_ccusage(row: Dict[str, Any]) -> Dict[str, Any]:
    session = _first(row, "session", "sessionId", "session_id")
    external_id = _first(row, "id", "message_id", "messageId")
    grain = "session" if session else ("day" if row.get("date") and not external_id else "event")
    date = _text(row.get("date"))
    account = _text(_first(row, "account", "account_id", "user", "email", "username"))
    model = _text(_first(row, "model", "models"))
    if session or external_id:
        source_record_id = _text(session or external_id)
    elif date:
        # A bare date collides across accounts and models; preserve fixed
        # positional slots (source, account, model, date) so missing account vs
        # missing model can never collide into the same source_record_id.
        acct_slot = account.replace(":", "_") if account else "-"
        model_slot = model.replace(":", "_") if model else "-"
        source_record_id = f"ccusage:{acct_slot}:{model_slot}:{date}"
    else:
        source_record_id = ""
    has_usd = row.get("costUSD") is not None
    return _row(
        "ccusage", source_record_id=source_record_id,
        economic_operation_id=row.get("economic_operation_id"),
        model=_first(row, "model", "models"),
        input_tokens=_first(row, "input_tokens", "inputTokens"),
        output_tokens=_first(row, "output_tokens", "outputTokens"),
        cost=_first(row, "cost", "total_cost", "totalCost", "costUSD"),
        currency=_first(row, "currency") or ("USD" if has_usd else ""),
        observed_at=_first(row, "date", "timestamp"),
        provenance={"source": "ccusage"}, grain=grain,
        external_ids={"session_id": _text(session), "message_id": _text(external_id),
                      "charge_id": _text(row.get("charge_id"))},
        candidate=_candidate_fields(row),
    )


def from_ovo_eval(row: Dict[str, Any]) -> Dict[str, Any]:
    """Import one product run from the shared evaluation contract as telemetry."""
    if row.get("schema") != "ovo.eval-run/1":
        raise ValueError("expected an OVO evaluation run")
    product = row.get("product")
    product = product.get("name") if isinstance(product, dict) else None
    if product not in {"askovo", "growovo", "verovo", "folovo", "vidovo", "adovo"}:
        raise ValueError("expected a named OVO product")
    run_id = _text(row.get("run_id"))
    case_id = _text(row.get("case_id"))
    experiment_id = _text(row.get("experiment_id"))
    started_at = _text(row.get("started_at"))
    if not run_id or not case_id or not experiment_id or not started_at:
        raise ValueError("OVO run requires experiment, case, run and start identities")
    if row.get("run_status") not in {"COMPLETED", "ERROR", "TIMEOUT", "BLOCKED"}:
        raise ValueError("OVO run must be terminal")
    metrics = row.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("OVO run metrics must be an object")
    money = metrics.get("total_cost")
    currency = _text(metrics.get("cost_currency")).upper()
    if money is not None and (len(currency) != 3 or not currency.isascii() or not currency.isalpha()):
        # A number with no denomination is not a monetary observation.
        money = None
        currency = ""
    host = row.get("host")
    observed = _row(
        "ovo-eval",
        source_record_id=json.dumps([product, experiment_id, run_id], separators=(",", ":")),
        run_id=run_id, task_id=case_id,
        model=host.get("model") if isinstance(host, dict) else "",
        input_tokens=metrics.get("input_tokens"), output_tokens=metrics.get("output_tokens"),
        cost=money, currency=currency, observed_at=started_at, grain="run",
        external_ids={"product": product, "case_id": case_id, "run_id": run_id,
                      "experiment_id": experiment_id},
        provenance={"source": "ovo-eval", "run_status": row["run_status"],
                    "input_class": (row.get("environment") or {}).get("input_class")
                    if isinstance(row.get("environment"), dict) else None,
                    "financialized": False, "buyer_acceptance_verified": False},
    )
    for key in ("human_minutes", "wall_seconds"):
        if metrics.get(key) is not None:
            observed[key] = _cost(metrics[key])
    effort = metrics.get("human_effort_minutes")
    if effort is not None:
        if not isinstance(effort, dict) or set(effort) != {"supervision", "confirmation", "rework", "acceptance"}:
            raise ValueError("expected the four OVO human time phases")
        phases = {name: _cost(value) for name, value in effort.items()}
        if ("human_minutes" not in observed or any(value is None for value in phases.values()) or
                abs(sum(Decimal(value) for value in phases.values()) -
                    Decimal(observed["human_minutes"])) > Decimal("0.00000001")):
            raise ValueError("OVO human time phases do not match the total")
        observed["human_effort_minutes"] = phases
    return observed


def from_ovo_task_result(row: Dict[str, Any]) -> Dict[str, Any]:
    if row.get("schema") != "ovo.task-result/1":
        raise ValueError("expected an OVO task result")
    product, task_id, status = (_text(row.get(key)) for key in ("product", "task_id", "status"))
    if product not in {"askovo", "growovo", "verovo", "folovo", "vidovo", "adovo"} or not task_id:
        raise ValueError("task result requires a named OVO product and task ID")
    if status not in {"running", "waiting_external", "needs_decision", "partial_result",
                      "completed", "unable_to_complete"}:
        raise ValueError("task result has invalid status")
    snapshot = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":"),
                                        ensure_ascii=False).encode("utf-8")).hexdigest()
    observed = _row("ovo-task-result", source_record_id=snapshot,
                    task_id=task_id, grain="task_snapshot",
                    external_ids={"product": product, "task_id": task_id},
                    provenance={"source": "ovo-task-result", "task_status": status,
                                "financialized": False, "buyer_acceptance_verified": False})
    effort = row.get("human_effort_minutes")
    if effort is not None:
        phases = {"supervision", "confirmation", "rework", "acceptance"}
        if not isinstance(effort, dict) or set(effort) != phases:
            raise ValueError("expected the four OVO human time phases")
        values = {name: _cost(value) for name, value in effort.items()}
        if any(value is None for value in values.values()):
            raise ValueError("OVO human time phases must be finite non-negative decimals")
        observed["human_effort_minutes"] = values
    return observed


def from_ovo_capability_usage(row: Dict[str, Any]) -> Dict[str, Any]:
    from . import ovo_telemetry_adapter as adapter
    return adapter.from_capability_usage(row)


def from_ovo_result_receipt(row: Dict[str, Any]) -> Dict[str, Any]:
    from . import ovo_telemetry_adapter as adapter
    return adapter.from_result_receipt(row)


def from_ovo_acceptance_record(row: Dict[str, Any]) -> Dict[str, Any]:
    from . import ovo_telemetry_adapter as adapter
    return adapter.from_acceptance_record(row)


def from_ovo_execution_usage(row: Dict[str, Any]) -> Dict[str, Any]:
    """Bridge an ``ovo.execution-usage/1`` record into a candidate observation.

    Resource quantities only: ``financialized`` stays ``False`` and product
    acceptance never certifies buyer verification.
    """
    resource_units = (
        ("wall_seconds", "s"),
        ("cpu_seconds", "s"),
        ("gpu_seconds", "s"),
        ("energy_kwh", "kWh"),
        ("tokens_in", "token"),
        ("tokens_out", "token"),
        ("storage_bytes", "byte"),
    )
    if not isinstance(row, dict) or row.get("schema") != "ovo.execution-usage/1":
        raise ValueError("record schema must be ovo.execution-usage/1")
    for field in ("usage_id", "task_id", "run_id", "step_id", "product", "occurred_at"):
        if not _text(row.get(field)):
            raise ValueError(f"record.{field} must be a non-empty string")
    if not isinstance(row.get("provider"), dict) or not _text(row["provider"].get("provider_ref")):
        raise ValueError("record.provider.provider_ref is required")
    if not _text(row["provider"].get("capability_id")):
        raise ValueError("record.provider.capability_id is required")
    if not isinstance(row.get("resources"), dict) or "wall_seconds" not in row["resources"]:
        raise ValueError("record.resources.wall_seconds is required")
    for metric, _unit in resource_units:
        val = row["resources"].get(metric)
        if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0):
            raise ValueError(f"record.resources.{metric} must be a non-negative number")
    if not isinstance(row.get("attempts"), dict):
        raise ValueError("record.attempts must be an object")
    for af in ("count", "retries", "failures"):
        av = row["attempts"].get(af)
        if isinstance(av, bool) or not isinstance(av, int) or av < 0:
            raise ValueError(f"record.attempts.{af} must be a non-negative integer")
    if not isinstance(row.get("outcome"), dict):
        raise ValueError("record.outcome must be an object")
    record = row
    usage_id = _text(record["usage_id"])
    task_id = _text(record["task_id"])
    run_id = _text(record["run_id"])
    step_id = _text(record["step_id"])
    product = _text(record["product"])
    provider = record["provider"]
    resources = record["resources"]
    attempts = record["attempts"]
    outcome = record["outcome"]
    timing = record.get("timing") if isinstance(record.get("timing"), dict) else {}
    observed_at = _text(record.get("occurred_at")) or _text(timing.get("started_at"))
    observed = _row(
        "ovo-execution-usage",
        operation_id="",
        source_record_id=usage_id,
        economic_operation_id="",
        task_id=task_id,
        run_id=run_id,
        model=_text(provider.get("provider_ref")),
        input_tokens=resources.get("tokens_in"),
        output_tokens=resources.get("tokens_out"),
        cost=None,
        currency="",
        observed_at=observed_at,
        grain="execution_usage",
        external_ids={
            "usage_id": usage_id,
            "task_id": task_id,
            "run_id": run_id,
            "step_id": step_id,
            "product": product,
            "provider_ref": _text(provider.get("provider_ref")),
            "capability_id": _text(provider.get("capability_id")),
        },
        provenance={
            "source": "ovo-execution-usage",
            "candidate_kind": "execution_usage",
            "outcome_status": _text(outcome.get("status")),
            "acceptance_state": _text(outcome.get("acceptance_state")),
            "provider_side_evidence": True,
            "financialized": False,
            "buyer_acceptance_verified": False,
        },
        candidate=_candidate_fields(record),
    )
    observed["wall_seconds"] = _cost(resources.get("wall_seconds"))
    observed["resources"] = {
        metric: resources[metric]
        for metric, _unit in resource_units
        if resources.get(metric) is not None
    }
    observed["attempts"] = {
        "count": int(attempts["count"]),
        "retries": int(attempts["retries"]),
        "failures": int(attempts["failures"]),
    }
    observed["retry_count"] = int(attempts["retries"])
    if record.get("cost_refs"):
        observed["cost_refs"] = [_text(ref) for ref in record["cost_refs"] if _text(ref)]
    return observed


PARSERS = {"otel": from_otel_span, "litellm": from_litellm, "ccusage": from_ccusage,
           "ovo-eval": from_ovo_eval, "ovo-task-result": from_ovo_task_result,
           "ovo-capability-usage": from_ovo_capability_usage,
           "ovo-result-receipt": from_ovo_result_receipt,
           "ovo-acceptance-record": from_ovo_acceptance_record,
           "ovo-execution-usage": from_ovo_execution_usage}

from .telemetry_vendor_formats import (  # noqa: E402
    VENDOR_PARSERS as _VENDOR_PARSERS,
    VENDOR_SOURCE_VERSIONS as _VENDOR_SOURCE_VERSIONS,
    vendor_source_rows as _vendor_source_rows,
)
PARSERS.update(_VENDOR_PARSERS)


def _fingerprint(row: Dict[str, Any]) -> str:
    content = dict(row)
    content.pop("ingested_at", None)
    provenance = dict(content.get("provenance") or {})
    provenance.pop("location", None)
    content["provenance"] = provenance
    return json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _reject(rejects: List[Dict[str, Any]], category: str, code: str,
            location: Any, raw: Any, message: str, order: int) -> Dict[str, Any]:
    reject = {
        "category": category, "code": code, "location": location,
        "raw": raw, "message": message, "_order": order,
    }
    rejects.append(reject)
    return reject


def normalize(rows: List[Dict[str, Any]], source: str, *, locations=None,
              strict: bool = True) -> Dict[str, Any]:
    parser = PARSERS.get(str(source))
    if parser is None:
        raise ValueError("unknown telemetry source: %s" % source)
    rows = list(rows or [])
    if locations is not None and len(locations) != len(rows):
        raise ValueError("telemetry locations must align with raw rows")

    envelopes = []
    rejects: List[Dict[str, Any]] = []
    for index, raw in enumerate(rows):
        location = locations[index] if locations is not None else {"index": index}
        if not isinstance(raw, dict):
            message = "unsupported telemetry record: expected an object"
            if strict:
                raise ValueError(message)
            _reject(rejects, "unsupported", "unsupported_record", location, raw, message, index)
            continue
        try:
            parsed = parser(raw)
        except TelemetryBatchError:
            raise
        except ValueError as exc:
            if strict:
                raise
            code = ("invalid_numeric" if any(token in str(exc) for token in
                    ("cost", "token count", "startTimeUnixNano")) else "invalid_record")
            _reject(rejects, "invalid", code, location, raw, str(exc), index)
            continue
        parsed["provenance"] = dict(parsed.get("provenance") or {})
        parsed["provenance"]["location"] = location
        envelopes.append((index, raw, location, parsed))

    all_grains = {row["grain"] for _, _, _, row in envelopes}
    if len(all_grains) > 1:
        raise ValueError("mixed telemetry grain in one batch: %s" % ", ".join(sorted(all_grains)))

    observations = []
    identities = {}
    anonymous_fingerprints = set()
    for index, raw, location, parsed in envelopes:
        record_key = _text(parsed.get("source_record_id")) or _text(parsed.get("economic_operation_id"))
        identity = ((parsed["grain"], record_key) if record_key else None)
        if identity is None:
            fingerprint = _fingerprint(parsed)
            if fingerprint in anonymous_fingerprints:
                message = "duplicate anonymous telemetry content"
                if strict:
                    raise ValueError(message)
                _reject(rejects, "duplicate", "exact_duplicate", location, raw, message, index)
                continue
            anonymous_fingerprints.add(fingerprint)
            observations.append(parsed)
            continue
        if identity in identities:
            first = identities[identity]
            if _fingerprint(first) == _fingerprint(parsed):
                message = "duplicate telemetry identity: %s" % (identity,)
                if strict:
                    raise ValueError(message)
                _reject(rejects, "duplicate", "exact_duplicate", location, raw, message, index)
                continue
            message = "telemetry identity conflict: %s has changed content" % (identity,)
            if strict:
                raise ValueError(message)
            _reject(rejects, "invalid", "identity_conflict", location, raw, message, index)
            continue
        if identity is not None:
            identities[identity] = parsed
        observations.append(parsed)

    rejects.sort(key=lambda row: row["_order"])
    for reject in rejects:
        reject.pop("_order", None)

    grains = {row["grain"] for row in observations}
    counts = {
        "raw": len(rows), "accepted": len(observations),
        "duplicates": sum(row["category"] == "duplicate" for row in rejects),
        "invalid": sum(row["category"] == "invalid" for row in rejects),
        "unsupported": sum(row["category"] == "unsupported" for row in rejects),
    }
    return {
        "schema": BATCH_SCHEMA, "source": source, "observations": observations,
        "count": len(observations), "grains": sorted(grains), "rejects": rejects,
        "source_version": {**{ 
            "otel": "otel-span", "litellm": "litellm-request",
                           "ccusage": "ccusage-row", "ovo-eval": "ovo-eval-run",
                           "ovo-task-result": "ovo-task-result",
                           "ovo-capability-usage": "ovo-capability-usage-v2",
                           "ovo-result-receipt": "ovo-result-receipt",
                           "ovo-acceptance-record": "ovo-acceptance-record",
                           "ovo-execution-usage": "ovo-execution-usage"},
         **_VENDOR_SOURCE_VERSIONS}[source],
        "boundary": BOUNDARY, **counts,
    }


def _shared_document(path: Path):
    try:
        return importlib.import_module("ovo_content.documents").parse(path)
    except ImportError:
        pass
    for parent in Path(__file__).resolve().parents:
        root = parent / "ovo-lab"
        if not (root / "ovo_content" / "documents.py").is_file():
            continue
        text = str(root)
        added = text not in sys.path
        if added:
            sys.path.insert(0, text)
        try:
            return importlib.import_module("ovo_content.documents").parse(path)
        except ImportError:
            if added and text in sys.path:
                sys.path.remove(text)
    return None


def _read_file(path: Path, source: str):
    document = _shared_document(path)
    if document is not None:
        if path.suffix.lower() == ".csv":
            tables = document.get("tables") or []
            rows = tables[0] if tables else []
            if not rows:
                return [], "csv", []
            rows = [dict(zip(rows[0], row)) for row in rows[1:]]
            return rows, "csv", [{"row": index + 2} for index in range(len(rows))]
        raw = document.get("text") or ""
    else:
        raw = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".csv":
            rows = list(csv.DictReader(raw.splitlines()))
            return rows, "csv", [{"row": index + 2} for index in range(len(rows))]
    if path.suffix.lower() == ".jsonl":
        jsonl = path.read_text(encoding="utf-8-sig")
        lines = [(index, line) for index, line in enumerate(jsonl.splitlines(), 1) if line.strip()]
        value = [json.loads(line) for _, line in lines]
        locations = [{"line": index} for index, _ in lines]
        return value, "jsonl", locations
    value = json.loads(raw)
    return value, "json", None


def _array_locations(rows, locations, prefix=""):
    if locations is not None:
        return locations
    return [{"pointer": "%s/%d" % (prefix, index)} for index in range(len(rows))]


def _source_rows(value: Any, source: str, locations=None):
    if source in _VENDOR_PARSERS:
        return _vendor_source_rows(value, source, locations)
    if source == "otel" and isinstance(value, dict) and "resourceSpans" in value:
        resources = value["resourceSpans"]
        if not isinstance(resources, list):
            raise ValueError("unrecognized otel telemetry export shape: resourceSpans must be an array")
        rows = []
        row_locations = []
        for resource_index, resource in enumerate(resources):
            resource_pointer = "/resourceSpans/%d" % resource_index
            if not isinstance(resource, dict) or not isinstance(resource.get("scopeSpans", []), list):
                raise ValueError("unrecognized otel telemetry export shape at %s" % resource_pointer)
            for scope_index, scope in enumerate(resource.get("scopeSpans") or []):
                scope_pointer = "%s/scopeSpans/%d" % (resource_pointer, scope_index)
                if not isinstance(scope, dict) or not isinstance(scope.get("spans", []), list):
                    raise ValueError("unrecognized otel telemetry export shape at %s" % scope_pointer)
                for span_index, span in enumerate(scope.get("spans") or []):
                    rows.append(span)
                    row_locations.append({"pointer": "%s/spans/%d" % (scope_pointer, span_index)})
        return rows, "otel-resource-spans", row_locations
    if source == "ccusage" and isinstance(value, dict):
        for key in ("daily", "sessions", "blocks"):
            if isinstance(value.get(key), list):
                return (value[key], "ccusage-" + key,
                        _array_locations(value[key], None, "/" + key))
    if isinstance(value, list):
        return value, source + "-array", _array_locations(value, locations)
    if isinstance(value, dict):
        single_schemas = {
            "ovo-eval": ("ovo.eval-run/1", "ovo-eval-run"),
            "ovo-task-result": ("ovo.task-result/1", "ovo-task-result"),
            "ovo-capability-usage": ("ovo.capability-usage/2", "ovo-capability-usage-v2"),
            "ovo-result-receipt": ("ovo.result-receipt/1", "ovo-result-receipt"),
            "ovo-acceptance-record": ("ovo.acceptance-record/1", "ovo-acceptance-record"),
            "ovo-execution-usage": ("ovo.execution-usage/1", "ovo-execution-usage"),
        }
        if source in single_schemas:
            expected_schema, version_name = single_schemas[source]
            if value.get("schema") == expected_schema:
                return [value], version_name, [{"pointer": ""}]
        if source == "litellm" and _first(value, "request_id", "requestId", "id") is not None:
            return [value], "litellm-row", [{"pointer": ""}]
        if source == "ccusage" and _first(value, "session", "sessionId", "id", "date") is not None:
            return [value], "ccusage-row", [{"pointer": ""}]
        for key in ("rows", "logs", "data", "spans", "records"):
            if isinstance(value.get(key), list):
                return (value[key], source + "-" + key,
                        _array_locations(value[key], None, "/" + key))
        if source == "otel" and (value.get("spanId") or value.get("span_id")):
            return [value], "otel-span", [{"pointer": ""}]
    raise ValueError("unrecognized %s telemetry export shape" % source)


def load(path: Path, source: str, *, strict: bool = True) -> Dict[str, Any]:
    """Read a real OTel/LiteLLM/ccusage JSON, JSONL or CSV export."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError("telemetry file not found: %s" % path)
    value, file_format, locations = _read_file(path, source)
    rows, version, locations = _source_rows(value, source, locations)
    batch = normalize(rows, source, locations=locations, strict=strict)
    resolved = str(path.resolve())
    batch.update({
        "source_version": version, "source_file": resolved,
        "source_format": file_format,
        "source_sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
    })
    for observation in batch["observations"]:
        location = observation["provenance"].get("location") or {}
        suffix = location.get("pointer") if isinstance(location, dict) else None
        if suffix is None:
            suffix = json.dumps(location, ensure_ascii=False, sort_keys=True)
        observation["source_ref"] = resolved + "#" + suffix
        observation["source_sha256"] = batch["source_sha256"]
    return batch
