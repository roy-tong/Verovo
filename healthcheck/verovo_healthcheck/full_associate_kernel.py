from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from . import task_economics
from .telemetry_identity import BOUNDARY, _documents


def kernel_binary(explicit: Optional[str] = None) -> str:
    requested = explicit or os.environ.get("VEROVO_KERNEL_BINARY") or os.environ.get("OVO_KERNEL_BINARY")
    if requested:
        return str(requested)
    name = "verovo-kernel.exe" if os.name == "nt" else "verovo-kernel"
    package_dir = Path(__file__).resolve().parent
    repo_target = Path(__file__).resolve().parents[2] / "kernel-rs" / "target"
    candidates = [package_dir / "_kernel" / name, repo_target / "release" / name, repo_target / "debug" / name]
    for candidate in candidates:
        if candidate.is_file() and (os.name == "nt" or os.access(str(candidate), os.X_OK)):
            return str(candidate)
    return ""


def _assemble_pre(pre: Dict[str, Any]) -> Dict[str, Any]:
    economics = []
    for item in pre["economics_inputs"]:
        result = task_economics.evaluate(item["case"])
        for finding in item["charge_findings"]:
            if finding not in result["findings"]:
                result["findings"].append(finding)
        economics.append({"task_id": item["task_id"], "grain": item["grain"],
                          "currency": item["currency"], "case": item["case"], "result": result})
    return {
        "kind": "verovo.telemetry-identity-projection",
        "objects": pre["objects"], "edges": pre["edges"], "associations": pre["associations"],
        "economics": economics, "open_items": pre["open_items"],
        "unallocated_charges": pre["unallocated_charges"], "counts": pre["counts"],
        "boundary": BOUNDARY,
    }


def _assert_pre_matches(python_result: Dict[str, Any], pre: Dict[str, Any]) -> None:
    for key in ("objects", "edges", "associations", "open_items", "unallocated_charges", "counts", "boundary"):
        expected = BOUNDARY if key == "boundary" else python_result[key]
        if pre[key] != expected:
            raise AssertionError("Verovo associate Python/Rust mismatch in %s" % key)
    inputs = pre["economics_inputs"]
    if len(inputs) != len(python_result["economics"]):
        raise AssertionError("Verovo associate economics partition count mismatch")
    for expected, item in zip(python_result["economics"], inputs):
        for key in ("task_id", "grain", "currency", "case"):
            if expected[key] != item[key]:
                raise AssertionError("Verovo associate Python/Rust mismatch in economics.%s" % key)
        for finding in item["charge_findings"]:
            if finding not in expected["result"]["findings"]:
                raise AssertionError("Verovo associate missing charge finding in Rust pre-economics")


def run_associate(batch_or_documents: Any, mappings: Dict[str, Any], python_fn: Callable[[Any, Dict[str, Any]], Dict[str, Any]], *,
                  backend: Optional[str] = None, binary: Optional[str] = None,
                  timeout: float = 180.0) -> Dict[str, Any]:
    mode = str(backend or os.environ.get("VEROVO_ASSOCIATE_BACKEND") or os.environ.get("OVO_KERNEL_BACKEND") or "python").strip().lower()
    if mode not in ("python", "rust", "shadow"):
        raise ValueError("backend must be python, rust or shadow")
    if mode == "python":
        return python_fn(batch_or_documents, mappings)
    try:
        from ovo_acceptance import kernel_bridge
    except ImportError:
        kernel_bridge = None
    if kernel_bridge is None:
        return python_fn(batch_or_documents, mappings)
    payload = {"documents": _documents(batch_or_documents), "mappings": mappings}
    envelope = kernel_bridge.call("associate-pre-economics", payload, lambda _payload: None,
                                 binary=kernel_binary(binary), backend="rust", timeout=timeout)
    if envelope.get("status") == "FALLBACK" or not envelope.get("result"):
        return python_fn(batch_or_documents, mappings)
    pre = envelope["result"]
    if mode == "shadow":
        python_result = python_fn(batch_or_documents, mappings)
        _assert_pre_matches(python_result, pre)
        return python_result
    return _assemble_pre(pre)
