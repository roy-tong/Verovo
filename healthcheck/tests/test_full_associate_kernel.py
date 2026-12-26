from __future__ import annotations

import json
from pathlib import Path
import unittest

from verovo_healthcheck import telemetry_identity
from verovo_healthcheck.full_associate_kernel import kernel_binary


class FullAssociateKernelTest(unittest.TestCase):
    def test_245_vectors_through_public_associate(self):
        binary = kernel_binary()
        if not binary:
            self.skipTest("optional Verovo Rust kernel binary not built")
        path = Path(__file__).resolve().parents[2] / "kernel-rs" / "conformance" / "associate-vectors.json"
        vectors = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(245, len(vectors))
        for vector in vectors:
            with self.subTest(vector=vector["id"]):
                got = telemetry_identity.associate(vector["documents"], vector["mappings"], backend="rust", binary=binary)
                expected = telemetry_identity.associate(vector["documents"], vector["mappings"], backend="python")
                self.assertEqual(expected, got)

    def test_shadow_and_missing_binary_fallback(self):
        binary = kernel_binary()
        if not binary:
            self.skipTest("optional Verovo Rust kernel binary not built")
        path = Path(__file__).resolve().parents[2] / "kernel-rs" / "conformance" / "associate-vectors.json"
        vector = json.loads(path.read_text(encoding="utf-8"))[0]
        expected = telemetry_identity.associate(vector["documents"], vector["mappings"], backend="python")
        self.assertEqual(expected, telemetry_identity.associate(vector["documents"], vector["mappings"], backend="shadow", binary=binary))
        self.assertEqual(expected, telemetry_identity.associate(vector["documents"], vector["mappings"], backend="rust", binary="/missing/verovo-kernel"))


if __name__ == "__main__":
    unittest.main()
