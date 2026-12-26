#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "healthcheck"))
from verovo_healthcheck import telemetry_identity  # noqa: E402

OUT = Path(__file__).resolve().parent / "associate-vectors.json"


def base_case(seed: int):
    rng = random.Random(seed)
    sources = ["litellm", "otel", "custom"]
    source = sources[seed % len(sources)]
    task_count = 1 + seed % 3
    tasks = [{"task_id": "t%d" % i, "type": "research", "group": "g%d" % (i % 2)} for i in range(task_count)]
    operations = [{"operation_id": "op%d" % i, "task_id": "t%d" % (i % task_count)} for i in range(4)]
    attempts = [{"attempt_id": "a%d" % i, "operation_id": "op%d" % (i % 4)} for i in range(5)]
    requests = [{"id": "req%d" % i, "request_id": "req%d" % i, "source": source, "attempt_id": "a%d" % i} for i in range(3)]
    spans = [{"id": "span%d" % i, "span_id": "span%d" % i, "source": source, "attempt_id": "a%d" % (i + 1)} for i in range(2)]
    mappings = {
        "requests": requests, "spans": spans, "attempts": attempts,
        "operations": operations, "tasks": tasks,
        "period": {"start": "2026-12-01", "end": "2026-12-02"},
        "outcomes": [],
    }
    documents = []
    for i in range(8):
        use_span = i % 3 == 1
        ext = {"span_id": "span%d" % (i % 2)} if use_span else {"request_id": "req%d" % (i % 3)}
        doc = {
            "source": source, "source_record_id": "obs-%d" % i,
            "external_ids": ext, "source_ref": "fixture://%d/%d" % (seed, i),
            "grain": ["event", "request", "task"][i % 3],
            "cost": ["0.10", "0.20", None, "0.30"][i % 4],
            "currency": ["USD", "USD", "USD", None][i % 4],
            "charge_id": "c%d" % (i % 3), "run_id": "run-%d" % (i % 2),
        }
        if i % 4 == 2:
            doc["unknown_cost"] = True
        documents.append(doc)
    mode = seed % 12
    if mode == 0:
        mappings["attempts"].append(copy.deepcopy(attempts[0]))
    elif mode == 1:
        mappings["operations"].append(copy.deepcopy(operations[0]))
    elif mode == 2:
        mappings["tasks"].append(copy.deepcopy(tasks[0]))
    elif mode == 3:
        mappings["attempts"] = mappings["attempts"][2:]
    elif mode == 4:
        mappings["observations"] = [{"source": source, "external_ids": {"request_id": "req0"}, "attempt_id": "a3", "source_ref": "direct"}]
    elif mode == 5:
        mappings["observations"] = [{"source": source, "external_ids": {"request_id": "req0"}, "attempt_id": "missing", "source_ref": "direct"}]
        mappings["observations"].append(copy.deepcopy(mappings["observations"][0]))
    elif mode == 6:
        mappings["charge_mappings"] = [{"source": source, "charge_id": "c0", "canonical_charge_id": "canonical-0"}]
        documents[1]["charge_id"] = "c1"
        mappings["charge_mappings"].append({"source": "other", "charge_id": "c1", "canonical_charge_id": "canonical-0"})
        documents[1]["source"] = "other"
        mappings["requests"].append({"id": "req-other", "source": "other", "attempt_id": "a1"})
        documents[1]["external_ids"] = {"request_id": "req-other"}
    elif mode == 7:
        mappings["charge_attributions"] = [{"canonical_charge_id": "canonical-0", "task_id": "t0", "grain": "event", "source_ref": "rule"}]
        mappings["charge_mappings"] = [{"source": source, "charge_id": "c0", "canonical_charge_id": "canonical-0"}]
    elif mode == 8:
        documents[0]["provenance"] = {"location": {"pointer": "/items/0", "中文": "位置"}}
        documents[0]["source_file"] = "batch.jsonl"
        documents[0].pop("source_ref", None)
    elif mode == 9:
        for doc in documents[:2]:
            doc["source"] = "ovo-eval"
    elif mode == 10:
        documents[0]["external_ids"]["request_id"] = ""
        documents[0]["external_ids"]["span_id"] = "span0"
        mappings["spans"].append({"id": "span0", "span_id": "span0", "source": source, "attempt_id": "a4"})
    else:
        for doc in documents:
            if rng.random() < 0.3:
                doc["charge_id"] = "shared"
            if rng.random() < 0.2:
                doc["cost"] = "9.99"
        mappings["charge_attributions"] = [{"source": source, "charge_id": "shared", "task_id": "t1", "grain": "request"}]
    mappings["outcomes"] = [{"task_id": "t0", "status": "success", "source_ref": "outcome/1"}]
    return documents, mappings


def build_vectors():
    vectors = []
    golden_path = ROOT / "healthcheck/tests/fixtures/telemetry_identity_golden.jsonl"
    for line in golden_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        vectors.append({"id": row["name"], "documents": row["documents"], "mappings": row["mappings"]})
    for seed in range(200):
        documents, mappings = base_case(seed)
        vectors.append({"id": "generated-%03d" % seed, "documents": documents, "mappings": mappings})
    for item in vectors:
        full = telemetry_identity.associate(item["documents"], item["mappings"], backend="python")
        item["expected"] = {key: full[key] for key in ("objects", "edges", "associations", "open_items", "unallocated_charges", "counts")}
    return vectors


def main():
    payload = build_vectors()
    if "--check" in sys.argv:
        current = json.loads(OUT.read_text(encoding="utf-8"))
        if current != payload:
            raise SystemExit("associate vectors are stale")
        print("associate vectors match Python (%d vectors)" % len(payload))
        return
    OUT.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("wrote %d vectors to %s" % (len(payload), OUT))


if __name__ == "__main__":
    main()
