from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

_sibling_lab = Path(os.environ.get("OVO_LAB_HOME") or Path(__file__).resolve().parents[4] / "ovo-lab")
if (_sibling_lab / "ovo_acceptance" / "kernel_bridge.py").is_file():
    sys.path.insert(0, str(_sibling_lab))

from verovo_healthcheck import telemetry_identity


class KernelBackendTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.binary = Path(os.environ.get("VEROVO_KERNEL_BINARY") or self.repo / "kernel-rs/target/release/verovo-kernel")
        self.vectors_path = self.repo / "kernel-rs/conformance/vectors.jsonl"

    def test_python_identity_projection_is_deterministic(self):
        vector = json.loads(self.vectors_path.read_text(encoding="utf-8").splitlines()[1])
        result = telemetry_identity.project_identity_chains(
            vector["input"]["documents"], vector["input"]["mappings"], backend="python")
        self.assertEqual(json.loads(vector["canonical"]), result["result"])

    def test_missing_binary_falls_back_to_python(self):
        vector = json.loads(self.vectors_path.read_text(encoding="utf-8").splitlines()[1])
        result = telemetry_identity.project_identity_chains(
            vector["input"]["documents"], vector["input"]["mappings"], backend="rust",
            binary=str(self.repo / "kernel-rs/target/nonexistent-binary"))
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("BINARY_MISSING", result["fallback_reason"])

    def test_shadow_bridge_matches_all_130_vectors(self):
        if not self.binary.is_file():
            self.skipTest("optional Verovo Rust kernel binary not built")
        vectors = [json.loads(line) for line in self.vectors_path.read_text(encoding="utf-8").splitlines() if line]
        self.assertGreaterEqual(len(vectors), 120)
        for vector in vectors:
            with self.subTest(vector=vector["id"]):
                result = telemetry_identity.project_identity_chains(
                    vector["input"]["documents"], vector["input"]["mappings"],
                    backend="shadow", binary=str(self.binary))
                self.assertEqual("OK", result["status"])
                self.assertTrue(result["match"])

    def test_rust_backend_matches_python_when_built(self):
        if not self.binary.is_file():
            self.skipTest("optional Verovo Rust kernel binary not built")
        docs = [{"source": "litellm", "external_ids": {"request_id": "r1"}}]
        mappings = {"requests": [{"id": "req1", "source": "litellm", "request_id": "r1", "attempt_id": "a1"}],
                    "attempts": [{"attempt_id": "a1", "operation_id": "op1"}],
                    "operations": [{"operation_id": "op1", "task_id": "t1"}], "tasks": [{"task_id": "t1"}]}
        result = telemetry_identity.project_identity_chains(docs, mappings, backend="rust", binary=str(self.binary))
        self.assertEqual("rust", result["backend"])
        self.assertEqual("associated", result["result"]["associations"][0]["status"])


if __name__ == "__main__":
    unittest.main()
