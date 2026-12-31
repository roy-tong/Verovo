"""Production vendor billing/usage export parsers for `telemetry-import`.

Sources: OpenAI Usage & Cost exports, Anthropic Usage & Cost reports, Langfuse
observation exports and AWS Bedrock invocation / daily usage exports.

Invariants (shared with ``telemetry_adapter``):
- cost is parsed with exact Decimal semantics from explicit cost fields only;
  token-only rows keep ``cost=None`` and ``unknown_cost=True`` (never priced from
  guessed tariffs here — tariff repricing belongs to the separate recount lane);
- token sub-counters (cached, cache-creation) stay in ``provenance.token_details``
  and are never summed into `input_tokens`;
- grain is uniform per batch: mixed grains raise in ``normalize``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

VENDOR_SOURCE_VERSIONS = {
    "openai": "openai-usage-cost",
    "anthropic": "anthropic-usage-cost",
    "langfuse": "langfuse-generation",
    "bedrock": "bedrock-usage",
}


def _ta():
    from . import telemetry_adapter as ta
    return ta


def _first(row: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] is not None and str(row[key]) != "":
            return row[key]
    return None


def _fmt_ts(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError("invalid numeric timestamp: %r" % (value,)) from exc
    return str(value).strip()


def _is_day_grain(row: Dict[str, Any]) -> bool:
    date_val = _first(row, "date", "day")
    if isinstance(date_val, str) and len(date_val.strip()) == 10 and date_val.strip()[4] == "-" and date_val.strip()[7] == "-":
        return True
    width = _first(row, "bucket_width", "bucketWidth", "granularity")
    if isinstance(width, str) and width.strip().lower() in ("1d", "day", "daily"):
        return True
    start = _first(row, "start_time", "startTime", "start")
    end = _first(row, "end_time", "endTime", "end")
    if start is not None and end is not None:
        try:
            delta = float(end) - float(start)
            if delta == 86400.0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _cents_to_major(value: Any) -> Optional[str]:
    if value is None or str(value).strip() == "":
        return None
    ta = _ta()
    ta._cost(value)  # validates finite, non-negative Decimal string
    number = Decimal(str(value).strip())
    return format(number / Decimal(100), "f")


def _openai_row(raw: Dict[str, Any]) -> Dict[str, Any]:
    ta = _ta()
    details = raw.get("input_tokens_details") if isinstance(raw.get("input_tokens_details"), dict) else {}
    amount_obj = raw.get("amount") if isinstance(raw.get("amount"), dict) else {}
    cost_val = _first(raw, "cost", "amount_usd")
    if cost_val is None and "value" in amount_obj:
        cost_val = amount_obj.get("value")
    currency = _first(raw, "currency")
    if currency is None and "currency" in amount_obj:
        currency = amount_obj.get("currency")
    input_tokens = _first(raw, "input_tokens", "prompt_tokens")
    output_tokens = _first(raw, "output_tokens", "completion_tokens")
    cached_tokens = _first(raw, "input_cached_tokens", "cached_input_tokens")
    if cached_tokens is None and details:
        cached_tokens = details.get("cached_tokens")

    model = _first(raw, "model", "model_name")
    start_s = _fmt_ts(_first(raw, "start_time", "startTime", "date"))
    end_s = _fmt_ts(_first(raw, "end_time", "endTime", "date"))
    project = _first(raw, "project_id", "project")
    line_item = _first(raw, "line_item", "lineItem", "api_name")
    slot_parts = [_ta()._text(v).replace(":", "_") for v in (start_s, end_s, model, project, line_item)]
    natural_key = ":".join(slot_parts)
    has_slot = any(slot_parts)
    source_id = ("openai:" + natural_key) if has_slot else ""
    breakdown = {"cached_input_tokens": _ta()._int(cached_tokens)} if cached_tokens is not None else {}

    return ta._row(
        "openai",
        source_record_id=source_id,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=cost_val,
        currency=currency or ("USD" if cost_val is not None else ""),
        observed_at=start_s,
        provenance={
            "source": "openai-usage-cost",
            "token_details": breakdown,
            "currency_basis": ("explicit" if _first(raw, "currency") is not None or "currency" in amount_obj
                               else ("openai-cost-api-usd-contract" if cost_val is not None else "unknown")),
        },
        grain="day" if _is_day_grain(raw) else "event",
        external_ids={"project_id": ta._text(project), "line_item": ta._text(line_item)},
    )


def _anthropic_row(raw: Dict[str, Any]) -> Dict[str, Any]:
    ta = _ta()
    amount_cents = _first(raw, "amount", "amount_cents")
    has_amount = amount_cents is not None
    cost_val: Optional[str] = None
    if _first(raw, "cost_usd", "cost") is not None:
        cost_val = _first(raw, "cost_usd", "cost")
    elif has_amount and _first(raw, "input_tokens", "uncached_input_tokens", "output_tokens") is None:
        # Anthropic /v1/organizations/cost_report amounts are integer/decimal cents strings.
        cost_val = _cents_to_major(amount_cents)
    elif _first(raw, "amount_cents") is not None:
        cost_val = _cents_to_major(raw.get("amount_cents"))
    elif amount_cents is not None and _is_anthropic_cost_row(raw):
        cost_val = _cents_to_major(amount_cents)

    input_tokens = _first(raw, "input_tokens")
    uncached_input = _first(raw, "uncached_input_tokens")
    if input_tokens is None:
        input_tokens = uncached_input
    output_tokens = _first(raw, "output_tokens")
    cache_read = _first(raw, "cache_read_input_tokens")
    cache_write = _first(raw, "cache_creation_input_tokens")
    model = _first(raw, "model")
    start_s = _fmt_ts(_first(raw, "start_time", "startTime", "date", "starting_on"))
    end_s = _fmt_ts(_first(raw, "end_time", "endTime", "ending_on"))
    parts = [ta._text(v).replace(":", "_") for v in (start_s, end_s, model, _first(raw, "workspace_id"), _first(raw, "api_key_id"))]
    source_id = ("anthropic:" + ":".join(parts)) if any(parts) else ""

    token_details = {}
    for name, val in (("uncached_input_tokens", uncached_input), ("cache_read_input_tokens", cache_read),
                      ("cache_creation_input_tokens", cache_write)):
        parsed_int = ta._int(val)
        if parsed_int is not None:
            token_details[name] = parsed_int

    return ta._row(
        "anthropic",
        source_record_id=source_id,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=cost_val,
        currency=_first(raw, "currency") or ("USD" if cost_val is not None else ""),
        observed_at=start_s,
        provenance={
            "source": "anthropic-usage-cost",
            "token_details": token_details,
            "currency_basis": ("explicit" if _first(raw, "currency") is not None
                               else ("anthropic-cost-report-usd-contract" if cost_val is not None else "unknown")),
        },
        grain="day" if _is_day_grain(raw) else "event",
        external_ids={"workspace_id": ta._text(raw.get("workspace_id")), "api_key_id": ta._text(raw.get("api_key_id"))},
    )


def _is_anthropic_cost_row(raw: Dict[str, Any]) -> bool:
    # cost_report results carry amount/currency and no token counters at result level.
    return ("amount" in raw or "amount_cents" in raw) and all(
        k not in raw for k in ("input_tokens", "uncached_input_tokens", "output_tokens")
    )


def _langfuse_row(raw: Dict[str, Any]) -> Dict[str, Any]:
    ta = _ta()
    row_type = _first(raw, "type", "observation_type")
    if row_type is not None and str(row_type).strip().upper() not in ("GENERATION",):
        raise ValueError("unsupported Langfuse observation type (expected GENERATION)")
    obs_id = _first(raw, "id", "observation_id", "observationId")
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    cost_details = raw.get("costDetails") if isinstance(raw.get("costDetails"), dict) else {}
    usage_details = raw.get("usageDetails") if isinstance(raw.get("usageDetails"), dict) else {}

    input_tokens = _first(raw, "inputTokens", "input_tokens")
    if input_tokens is None:
        input_tokens = _first(usage, "input", "inputTokens", "input_tokens") or _first(usage_details, "input")
    output_tokens = _first(raw, "outputTokens", "output_tokens")
    if output_tokens is None:
        output_tokens = _first(usage, "output", "outputTokens", "output_tokens") or _first(usage_details, "output")

    cost_val = _first(raw, "calculatedTotalCost", "totalCost", "total_cost", "cost")
    if cost_val is None:
        cost_val = _first(usage, "cost")
    if cost_val is None:
        cost_val = _first(cost_details, "total")

    return ta._row(
        "langfuse",
        source_record_id=obs_id or "",
        request_id=obs_id or "",
        trace_id=_first(raw, "traceId", "trace_id"),
        model=_first(raw, "model", "modelId", "model_id"),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=cost_val,
        currency=_first(raw, "currency", "currencyCode") or ("USD" if cost_val is not None else ""),
        observed_at=_fmt_ts(_first(raw, "startTime", "start_time", "timestamp", "createdAt")),
        provenance={
            "source": "langfuse-generation",
            "cost_basis": ("langfuse_reported_cost_unverified" if cost_val is not None else "absent_unknown_cost"),
        },
        grain="request",
        external_ids={"trace_id": ta._text(_first(raw, "traceId", "trace_id"))},
    )


def _bedrock_row(raw: Dict[str, Any]) -> Dict[str, Any]:
    ta = _ta()
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    request_id = _first(raw, "requestId", "request_id", "invocationId")
    is_day = _is_day_grain(raw) and request_id is None
    input_tokens = _first(raw, "inputTokenCount", "input_tokens", "inputTokens")
    if input_tokens is None:
        input_tokens = _first(usage, "inputTokens", "input_tokens")
    output_tokens = _first(raw, "outputTokenCount", "output_tokens", "outputTokens")
    if output_tokens is None:
        output_tokens = _first(usage, "outputTokens", "output_tokens")
    cost_val = _first(raw, "cost_usd", "UnblendedCost", "unblended_cost", "cost")

    model = _first(raw, "modelId", "model_id", "model")
    date_s = _fmt_ts(_first(raw, "timestamp", "event_timestamp", "date", "day", "LineItemUsageStartDate"))
    if request_id is not None:
        source_id = "bedrock-req:" + ta._text(request_id)
        grain = "request"
    elif is_day:
        model_slot = ta._text(model).replace(":", "_") or "-"
        source_id = "bedrock-day:%s:%s" % (model_slot, ta._text(date_s))
        grain = "day"
    else:
        source_id = ""
        grain = "event"

    return ta._row(
        "bedrock",
        source_record_id=source_id,
        request_id=request_id or "",
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=cost_val,
        currency=_first(raw, "currency", "UnblendedCostUnit", "line_item_currency") or ("USD" if cost_val is not None else ""),
        observed_at=date_s,
        provenance={"source": "bedrock-usage", "cost_basis": "explicit_column" if cost_val is not None else "absent_unknown_cost"},
        grain=grain,
        external_ids={"request_id": ta._text(request_id), "region": ta._text(_first(raw, "region", "awsRegion"))},
    )


VENDOR_PARSERS = {
    "openai": _openai_row,
    "anthropic": _anthropic_row,
    "langfuse": _langfuse_row,
    "bedrock": _bedrock_row,
}


def _flatten_results_envelope(value: Dict[str, Any], source: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    data = value.get("data")
    if not isinstance(data, list):
        raise ValueError("unrecognized %s API envelope: data must be an array" % source)
    rows: List[Dict[str, Any]] = []
    locations: List[Dict[str, Any]] = []
    for b_idx, bucket in enumerate(data):
        if not isinstance(bucket, dict):
            raise ValueError("bucket at /data/%d must be an object" % b_idx)
        results = bucket.get("results")
        if isinstance(results, list):
            for r_idx, item in enumerate(results):
                if not isinstance(item, dict):
                    raise ValueError("result at /data/%d/results/%d must be an object" % (b_idx, r_idx))
                merged = dict(item)
                for k in ("start_time", "end_time", "starting_on", "ending_on"):
                    if k not in merged and k in bucket:
                        merged[k] = bucket[k]
                if "bucket_width" in bucket and "bucket_width" not in merged:
                    merged["bucket_width"] = bucket["bucket_width"]
                rows.append(merged)
                locations.append({"pointer": "/data/%d/results/%d" % (b_idx, r_idx)})
        else:
            # Flat data rows (e.g. Langfuse /api/public/observations data array).
            rows.append(bucket)
            locations.append({"pointer": "/data/%d" % b_idx})
    return rows, locations


def vendor_source_rows(value: Any, source: str, locations=None):
    ta = _ta()
    if isinstance(value, dict):
        if isinstance(value.get("data"), list) and source in ("openai", "anthropic", "langfuse"):
            if source == "langfuse" and not any(isinstance(b, dict) and "results" in b for b in value["data"]):
                rows = value["data"]
                return rows, source + "-data", ta._array_locations(rows, None, "/data")
            rows, locs = _flatten_results_envelope(value, source)
            return rows, source + "-api-buckets", locs
        for key in ("results", "rows", "logs", "records", "observations"):
            if isinstance(value.get(key), list):
                rows = value[key]
                return rows, source + "-" + key, ta._array_locations(rows, None, "/" + key)
        single_markers = {
            "openai": ("model", "input_tokens", "amount", "start_time"),
            "anthropic": ("model", "input_tokens", "uncached_input_tokens", "amount"),
            "langfuse": ("id", "traceId", "type"),
            "bedrock": ("requestId", "inputTokenCount", "modelId"),
        }
        if any(k in value for k in single_markers.get(source, ())):
            return [value], source + "-row", [{"pointer": ""}]
    if isinstance(value, list):
        return value, source + "-array", ta._array_locations(value, locations)
    raise ValueError("unrecognized %s telemetry export shape" % source)
