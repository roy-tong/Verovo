from __future__ import annotations

from pathlib import Path

from typing import Any, Dict, Optional
from .telemetry_identity import _rows, _text, _external, _object_id, _documents


def run_identity_chains(batch_or_documents: Any, mappings: Dict[str, Any], *,
                        backend: Optional[str] = None,
                        binary: Optional[str] = None) -> Dict[str, Any]:
    import os
    import time

    documents = _documents(batch_or_documents)
    payload = {"documents": documents, "mappings": mappings}
    try:
        from ovo_acceptance import kernel_bridge
    except ImportError:
        kernel_bridge = None

    if kernel_bridge is not None:
        return kernel_bridge.call("identity-chains", payload, _identity_chain_python,
                                  binary=_identity_kernel_binary(binary), backend=backend, timeout=120.0)

    mode = str(backend or os.environ.get("OVO_KERNEL_BACKEND", "python")).strip().lower()
    if mode not in ("python", "rust", "shadow"):
        mode = "python"
    candidate = str(binary or os.environ.get("OVO_KERNEL_BINARY") or _identity_kernel_binary(None) or "")
    reason = "BINARY_MISSING" if not candidate or not Path(candidate).is_file() else "BRIDGE_UNAVAILABLE"
    if mode != "python" or reason == "BINARY_MISSING":
        t0 = time.perf_counter()
        val = _identity_chain_python(payload)
        if mode == "python":
            return {"result": val, "backend": "python", "python_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                    "rust_ms": None, "status": "OK", "match": None, "fallback_reason": None}
        return {"result": val, "backend": "python", "requested_backend": mode, "status": "FALLBACK",
                "match": None, "fallback_reason": reason, "python_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                "rust_ms": None}
    t0 = time.perf_counter()
    val = _identity_chain_python(payload)
    return {"result": val, "backend": "python", "requested_backend": mode, "status": "FALLBACK",
            "match": None, "fallback_reason": "BRIDGE_UNAVAILABLE",
            "python_ms": round((time.perf_counter() - t0) * 1000.0, 3), "rust_ms": None}


def _identity_chain_python(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Pure Request/Span -> Attempt -> Operation -> Task chain projection (no IO/economics)."""
    documents = payload.get("documents") or []
    mappings = payload.get("mappings") or {}
    requests = _rows(mappings, "requests")
    spans = _rows(mappings, "spans")
    attempts = _rows(mappings, "attempts")
    operations = _rows(mappings, "operations")
    tasks = _rows(mappings, "tasks")

    def group(rows, key_fn):
        result = {}
        for idx, row in enumerate(rows):
            result.setdefault(key_fn(row), []).append((idx, row))
        return result

    protocol_indexes = {
        "requests": group(requests, lambda row: (_text(row.get("source")), _external(row, "request_id"))),
        "spans": group(spans, lambda row: (_text(row.get("source")), _external(row, "span_id"))),
    }
    attempt_index = group(attempts, lambda row: _text(row.get("attempt_id")))
    operation_index = group(operations, lambda row: _text(row.get("economic_operation_id")) or _text(row.get("operation_id")))
    task_index = group(tasks, lambda row: _text(row.get("task_id")))
    associations = []

    for index, observation in enumerate(documents):
        source = _text(observation.get("source"))
        field = "request_id" if _external(observation, "request_id") else ("span_id" if _external(observation, "span_id") else "")
        external_value = _external(observation, field) if field else ""
        chain = []
        candidate_ids = []
        status = "associated"
        reason = ""

        def step(rows, kind, node_id):
            nonlocal status, reason
            if len(rows) != 1:
                status = "ambiguous" if rows else "unresolved"
                reason = kind.lower() + ("_ambiguous" if rows else "_not_found")
                candidate_ids.extend(_object_id(kind, row) for _, row in rows)
                return False
            row_index, row = rows[0]
            chain.append({"kind": kind, "id": node_id, "index": row_index})
            return True

        if not field:
            status, reason = "unresolved", "missing_external_id"
        else:
            if step(protocol_indexes["requests" if field == "request_id" else "spans"].get((source, external_value), []),
                    "Request" if field == "request_id" else "Span", ""):
                # Replace object_id with domain object identity after lookup.
                chain[-1]["id"] = _object_id(chain[-1]["kind"], protocol_indexes["requests" if field == "request_id" else "spans"][(source, external_value)][0][1])
                next_attempt = _text(protocol_indexes["requests" if field == "request_id" else "spans"][(source, external_value)][0][1].get("attempt_id"))
                if step(attempt_index.get(next_attempt, []) if next_attempt else [], "Attempt", next_attempt):
                    attempt_row = attempt_index[next_attempt][0][1]
                    next_op = _text(attempt_row.get("economic_operation_id")) or _text(attempt_row.get("operation_id"))
                    if step(operation_index.get(next_op, []) if next_op else [], "Operation", next_op):
                        operation_row = operation_index[next_op][0][1]
                        next_task = _text(operation_row.get("task_id"))
                        step(task_index.get(next_task, []) if next_task else [], "Task", next_task)
        associations.append({
            "index": index, "status": status, "reason": reason,
            "source": source, "field": field, "external_id": external_value,
            "chain": chain, "candidate_ids": candidate_ids,
        })
    counts = {name: sum(row["status"] == name for row in associations)
              for name in ("associated", "unresolved", "ambiguous")}
    counts["observations"] = len(associations)
    return {"associations": associations, "counts": counts}


def _identity_kernel_binary(explicit: Optional[str] = None) -> Optional[str]:
    import os
    from pathlib import Path
    requested = explicit or os.environ.get("OVO_VEROVO_KERNEL_BINARY") or os.environ.get("VEROVO_KERNEL_BINARY")
    if requested:
        return str(requested)
    name = "verovo-kernel.exe" if os.name == "nt" else "verovo-kernel"
    candidates = [str(Path(__file__).resolve().parent / "_kernel" / name)]
    root = Path(__file__).resolve().parents[2] / "kernel-rs" / "target"
    candidates.extend([str(root / "release" / "verovo-kernel"), str(root / "debug" / "verovo-kernel")])
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


