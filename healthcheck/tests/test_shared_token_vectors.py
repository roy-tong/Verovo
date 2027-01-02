"""Cross-engine parity checks against shared token-accounting vectors."""
import json
import os
import tempfile
import unittest

from _support import REPO_ROOT
from verovo_healthcheck.codex import parse_session

VECTOR_PATH = os.path.join(
    REPO_ROOT, "conformance", "vectors", "token-accounting-vectors.json")


def _load_vector_set():
    with open(VECTOR_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _parse_input(text):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "rollout.jsonl")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return parse_session(path)


class SharedTokenVectorTests(unittest.TestCase):
    def test_vector_set_metadata(self):
        data = _load_vector_set()
        self.assertEqual(
            data.get("vector_set_id"), "token-accounting-vectors-20270102-v1")
        vectors = data["vectors"]
        self.assertGreaterEqual(len(vectors), 14)
        ids = [v["id"] for v in vectors]
        self.assertEqual(len(ids), len(set(ids)))

    def test_cli_expected_for_every_vector(self):
        for vector in _load_vector_set()["vectors"]:
            with self.subTest(vector=vector["id"]):
                expected = vector.get("cli_expected") or vector["cli"]
                rec = _parse_input(vector["input"])
                self.assertEqual(rec.token_invalid, expected["token_invalid"])
                self.assertEqual(len(rec.tokens), expected["valid_snapshots"])
                last = rec.tokens[-1] if rec.tokens else None
                self.assertEqual(
                    last.total_tokens if last else None,
                    expected["last_snapshot_total"])
                if "last_snapshot_input" in expected:
                    self.assertIsNotNone(last)
                    self.assertEqual(
                        last.input_tokens, expected["last_snapshot_input"])
                if "last_snapshot_output" in expected:
                    self.assertIsNotNone(last)
                    self.assertEqual(
                        last.output_tokens, expected["last_snapshot_output"])
                if "anomaly_contains" in expected:
                    needle = expected["anomaly_contains"]
                    self.assertTrue(
                        any(needle in a for a in rec.anomalies),
                        "expected anomaly containing %r, got %r" % (needle, rec.anomalies))

    def test_mixed_event_envelope_last_snapshot_projection(self):
        vectors = {v["id"]: v for v in _load_vector_set()["vectors"]}
        rec = _parse_input(vectors["mixedEventEnvelope"]["input"])
        self.assertFalse(rec.token_invalid)
        self.assertEqual(len(rec.tokens), 2)
        last = rec.tokens[-1]
        self.assertEqual(last.input_tokens + last.output_tokens, 240000)

    def test_identical_repeat_is_not_a_conflict(self):
        line = json.dumps({
            "type": "event_msg",
            "timestamp": "2027-01-02T00:00:01Z",
            "payload": {
                "type": "token_count",
                "info": {"total_token_usage": {
                    "input_tokens": 100, "output_tokens": 20, "total_tokens": 120}},
            },
        })
        rec = _parse_input(line + "\n" + line.replace('"2027-01-02T00:00:01Z"', '"2027-01-02T00:00:02Z"') + "\n")
        self.assertFalse(rec.token_invalid)
        self.assertEqual(len(rec.tokens), 2)
        self.assertFalse(any("conflicting cumulative" in a for a in rec.anomalies))


if __name__ == "__main__":
    unittest.main()
