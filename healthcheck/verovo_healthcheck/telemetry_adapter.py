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


def _row(source: str, *, operation_id: Any = "", model: Any = "",
         input_tokens=None, output_tokens=None, cost: Any = None,
         currency: Any = "", observed_at: Any = "", provenance=None,
         grain: str = "event", external_ids=None) -> Dict[str, Any]:
    amount = _cost(cost)
    return {
        "schema": SCHEMA, "source": source,
        "operation_id": _text(operation_id), "model": _text(model),
        "input_tokens": _int(input_tokens), "output_tokens": _int(output_tokens),
        "cost": amount, "currency": _text(currency).upper(),
        "unknown_cost": amount is None,
        "observed_at": _text(observed_at), "ingested_at": _now(),
        "grain": str(grain), "external_ids": external_ids or {},
        "identity_status": "identified" if _text(operation_id) else "missing",
        "provenance": provenance or {}, "boundary": BOUNDARY,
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
        "otel", operation_id=span_id,
        model=_first(attrs, "gen_ai.request.model", "gen_ai.response.model"),
        input_tokens=_first(attrs, "gen_ai.usage.input_tokens", "gen_ai.usage.prompt_tokens"),
        output_tokens=_first(attrs, "gen_ai.usage.output_tokens", "gen_ai.usage.completion_tokens"),
        cost=_first(attrs, "verovo.cost", "gen_ai.usage.cost"),
        currency=_first(attrs, "verovo.currency"),
        observed_at=_nano_time(span.get("startTimeUnixNano")) if span.get("startTimeUnixNano") else
        _first(span, "start_time", "timestamp", "startTime"),
        provenance={"source": "otel-genai", "attributes": sorted(attrs)[:20]},
        grain="span", external_ids={"span_id": _text(span_id), "trace_id": _text(trace_id)},
    )


def from_litellm(row: Dict[str, Any]) -> Dict[str, Any]:
    usage = row.get("usage") if isinstance(row.get("usage"), dict) else {}
    request_id = _first(row, "request_id", "requestId", "id") or ""
    return _row(
        "litellm", operation_id=request_id, model=row.get("model"),
        input_tokens=_first(row, "prompt_tokens", "input_tokens") if
        _first(row, "prompt_tokens", "input_tokens") is not None else _first(usage, "prompt_tokens", "input_tokens"),
        output_tokens=_first(row, "completion_tokens", "output_tokens") if
        _first(row, "completion_tokens", "output_tokens") is not None else _first(usage, "completion_tokens", "output_tokens"),
        cost=_first(row, "response_cost", "cost", "spend"),
        currency=_first(row, "currency"),
        observed_at=_first(row, "startTime", "start_time", "timestamp"),
        provenance={"source": "litellm-usage"}, grain="request",
        external_ids={"request_id": _text(request_id)},
    )


def from_ccusage(row: Dict[str, Any]) -> Dict[str, Any]:
    session = _first(row, "session", "sessionId", "session_id")
    external_id = _first(row, "id", "message_id", "messageId")
    grain = "session" if session else ("day" if row.get("date") and not external_id else "event")
    operation_id = session or external_id or row.get("date") or ""
    has_usd = row.get("costUSD") is not None
    return _row(
        "ccusage", operation_id=operation_id,
        model=_first(row, "model", "models"),
        input_tokens=_first(row, "input_tokens", "inputTokens"),
        output_tokens=_first(row, "output_tokens", "outputTokens"),
        cost=_first(row, "cost", "total_cost", "totalCost", "costUSD"),
        currency=_first(row, "currency") or ("USD" if has_usd else ""),
        observed_at=_first(row, "date", "timestamp"),
        provenance={"source": "ccusage"}, grain=grain,
        external_ids={"session_id": _text(session), "message_id": _text(external_id)},
    )


PARSERS = {"otel": from_otel_span, "litellm": from_litellm, "ccusage": from_ccusage}


def normalize(rows: List[Dict[str, Any]], source: str) -> Dict[str, Any]:
    parser = PARSERS.get(str(source))
    if parser is None:
        raise ValueError("unknown telemetry source: %s" % source)
    observations = [parser(row) for row in rows or [] if isinstance(row, dict)]
    grains = {row["grain"] for row in observations}
    if len(grains) > 1:
        raise ValueError("mixed telemetry grain in one batch: %s" % ", ".join(sorted(grains)))
    identities = set()
    for row in observations:
        if not row["operation_id"]:
            continue
        identity = (row["grain"], row["operation_id"], row["model"])
        if identity in identities:
            raise ValueError("duplicate telemetry identity: %s" % (identity,))
        identities.add(identity)
    return {
        "schema": BATCH_SCHEMA, "source": source, "observations": observations,
        "count": len(observations), "grains": sorted(grains),
        "source_version": {"otel": "otel-span", "litellm": "litellm-request",
                           "ccusage": "ccusage-row"}[source],
        "boundary": BOUNDARY,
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
                return [], "csv"
            return [dict(zip(rows[0], row)) for row in rows[1:]], "csv"
        raw = document.get("text") or ""
    else:
        raw = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".csv":
            return list(csv.DictReader(raw.splitlines())), "csv"
    if path.suffix.lower() == ".jsonl":
        if document is not None:
            return json.loads(raw), "jsonl"
        return [json.loads(line) for line in raw.splitlines() if line.strip()], "jsonl"
    value = json.loads(raw)
    return value, "json"


def _source_rows(value: Any, source: str):
    if source == "otel" and isinstance(value, dict) and value.get("resourceSpans"):
        rows = []
        for resource in value["resourceSpans"]:
            for scope in resource.get("scopeSpans") or []:
                rows.extend(scope.get("spans") or [])
        return rows, "otel-resource-spans"
    if source == "ccusage" and isinstance(value, dict):
        for key in ("daily", "sessions", "blocks"):
            if isinstance(value.get(key), list):
                return value[key], "ccusage-" + key
    if isinstance(value, list):
        return value, source + "-array"
    if isinstance(value, dict):
        if source == "litellm" and _first(value, "request_id", "requestId", "id") is not None:
            return [value], "litellm-row"
        if source == "ccusage" and _first(value, "session", "sessionId", "id", "date") is not None:
            return [value], "ccusage-row"
        for key in ("rows", "logs", "data", "spans"):
            if isinstance(value.get(key), list):
                return value[key], source + "-" + key
        if source == "otel" and (value.get("spanId") or value.get("span_id")):
            return [value], "otel-span"
    raise ValueError("unrecognized %s telemetry export shape" % source)


def load(path: Path, source: str) -> Dict[str, Any]:
    """Read a real OTel/LiteLLM/ccusage JSON, JSONL or CSV export."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError("telemetry file not found: %s" % path)
    value, file_format = _read_file(path, source)
    rows, version = _source_rows(value, source)
    batch = normalize(rows, source)
    batch.update({
        "source_version": version, "source_file": str(path.resolve()),
        "source_format": file_format,
        "source_sha256": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
    })
    return batch
