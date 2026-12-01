"""Normalize external agent telemetry into Verovo observation candidates.

OTel GenAI spans, LiteLLM usage rows and ccusage rows are *inputs*, not bills.
Missing cost or currency stays unknown; currencies are never summed and no
observation is a verified supplier bill or buyer-audit conclusion.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

SCHEMA = "verovo.telemetry-observation/1"
BATCH_SCHEMA = "verovo.telemetry-batch/1"
BOUNDARY = ("遥测数据是候选观察，不是已核验账单；缺失成本/币种保持 unknown，"
            "不跨币种求和，也不替代买方审计")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int(value: Any):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _cost(value: Any):
    text = _text(value)
    if not text:
        return None
    try:
        float(text)
    except ValueError:
        return None
    return text


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(source: str, *, operation_id: Any = "", model: Any = "",
         input_tokens=None, output_tokens=None, cost: Any = None,
         currency: Any = "", observed_at: Any = "",
         provenance=None) -> Dict[str, Any]:
    amount = _cost(cost)
    return {
        "schema": SCHEMA,
        "source": source,
        "operation_id": _text(operation_id),
        "model": _text(model),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost": amount,
        "currency": _text(currency).upper(),
        "unknown_cost": amount is None,
        "observed_at": _text(observed_at) or _now(),
        "provenance": provenance or {},
        "boundary": BOUNDARY,
    }


def from_otel_span(span: Dict[str, Any]) -> Dict[str, Any]:
    attrs = span.get("attributes") if isinstance(span, dict) else {}
    attrs = attrs if isinstance(attrs, dict) else {}
    return _row(
        "otel",
        operation_id=span.get("span_id") or span.get("trace_id") or "",
        model=attrs.get("gen_ai.request.model") or attrs.get("gen_ai.response.model"),
        input_tokens=_int(attrs.get("gen_ai.usage.input_tokens")),
        output_tokens=_int(attrs.get("gen_ai.usage.output_tokens")),
        cost=attrs.get("verovo.cost") or attrs.get("gen_ai.usage.cost"),
        currency=attrs.get("verovo.currency") or "",
        observed_at=span.get("start_time") or span.get("timestamp") or "",
        provenance={"source": "otel-genai", "attributes": sorted(attrs)[:20]},
    )


def from_litellm(row: Dict[str, Any]) -> Dict[str, Any]:
    return _row(
        "litellm",
        operation_id=row.get("request_id") or row.get("id") or "",
        model=row.get("model"),
        input_tokens=_int(row.get("prompt_tokens")),
        output_tokens=_int(row.get("completion_tokens")),
        cost=(row.get("response_cost") if row.get("response_cost") is not None
              else row.get("cost")),
        currency=row.get("currency") or "",
        observed_at=row.get("startTime") or row.get("start_time") or "",
        provenance={"source": "litellm-usage"},
    )


def from_ccusage(row: Dict[str, Any]) -> Dict[str, Any]:
    return _row(
        "ccusage",
        operation_id=row.get("session") or row.get("id") or "",
        model=row.get("model") or row.get("models"),
        input_tokens=_int(row.get("input_tokens")),
        output_tokens=_int(row.get("output_tokens")),
        cost=row.get("cost") if row.get("cost") is not None else row.get("total_cost"),
        currency=row.get("currency") or "",
        observed_at=row.get("date") or row.get("timestamp") or "",
        provenance={"source": "ccusage"},
    )


PARSERS = {"otel": from_otel_span, "litellm": from_litellm, "ccusage": from_ccusage}


def normalize(rows: List[Dict[str, Any]], source: str) -> Dict[str, Any]:
    parser = PARSERS.get(str(source))
    if parser is None:
        raise ValueError("unknown telemetry source: %s" % source)
    observations = [parser(row) for row in rows or [] if isinstance(row, dict)]
    return {
        "schema": BATCH_SCHEMA,
        "source": source,
        "observations": observations,
        "count": len(observations),
        "boundary": BOUNDARY,
    }
