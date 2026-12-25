#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VEROVO = ROOT.parent
sys.path.insert(0, str(VEROVO / "healthcheck"))
from verovo_healthcheck import identity_chain_kernel as ti  # noqa: E402

TARGET = Path(__file__).resolve().parent / "vectors.jsonl"


def base_mappings():
    return {
        "requests": [
            {"id": "req-1", "source": "litellm", "request_id": "r1", "attempt_id": "a1"},
            {"id": "req-2", "source": "litellm", "request_id": "r2", "attempt_id": "a2"},
        ],
        "spans": [{"id": "span-1", "source": "otel", "span_id": "s1", "attempt_id": "a3"}],
        "attempts": [
            {"attempt_id": "a1", "operation_id": "op1"},
            {"attempt_id": "a2", "operation_id": "op1"},
            {"attempt_id": "a3", "operation_id": "op2"},
        ],
        "operations": [{"operation_id": "op1", "task_id": "t1"}, {"operation_id": "op2", "task_id": "t2"}],
        "tasks": [{"task_id": "t1"}, {"task_id": "t2"}],
    }


def observation(source="litellm", field="request_id", value="r1", **extra):
    row = {"source": source, "external_ids": {field: value} if field else {}}
    row.update(extra)
    return row


def cases():
    out = []
    def add(name, docs, mappings):
        out.append({"id": name, "input": {"documents": docs, "mappings": mappings}})

    add("empty", [], base_mappings())
    add("basic-r1", [observation(value="r1")], base_mappings())
    add("basic-span", [observation("otel", "span_id", "s1")], base_mappings())
    add("missing-external", [observation(field="", value="")], base_mappings())
    add("unmapped-request", [observation(value="none")], base_mappings())
    for field, name in (("requests", "request"), ("spans", "span")):
        m = base_mappings()
        key = "request_id" if field == "requests" else "span_id"
        m[field].append(dict(m[field][0], id="duplicate", **{key: m[field][0][key]}))
        add(f"ambiguous-{name}", [observation("litellm" if field == "requests" else "otel", key, m[field][0][key])], m)
    for field, source in (("attempts", "attempt"), ("operations", "operation"), ("tasks", "task")):
        for mode in ("missing", "duplicate"):
            m = base_mappings()
            if mode == "missing":
                m[field] = []
            else:
                m[field].append(copy.deepcopy(m[field][0]))
            add(f"{mode}-{source}", [observation(value="r1")], m)
    m = base_mappings(); m["attempts"][0]["economic_operation_id"] = "econ-1"; m["operations"][0]["economic_operation_id"] = "econ-1"
    add("economic-operation-preference", [observation(value="r1")], m)
    add("unicode-and-numeric-ids", [observation("来源", "request_id", 42), observation("litellm", "request_id", "用户")], {
        "requests": [{"id": "r-unicode", "source": "来源", "request_id": "42", "attempt_id": "a1"},
                     {"id": "r-cjk", "source": "litellm", "request_id": "用户", "attempt_id": "a1"}],
        "attempts": [{"attempt_id": "a1", "operation_id": "op1"}],
        "operations": [{"operation_id": "op1", "task_id": "t1"}], "tasks": [{"task_id": "t1"}],
    })
    i = 0
    while len(out) < 130:
        m = base_mappings()
        source = ["litellm", "otel", "source:%d" % (i % 4)][i % 3]
        ext = "r%d" % (i % 2 + 1)
        m["requests"].append({"id": "extra-%d" % i, "source": source, "request_id": ext, "attempt_id": "a%d" % (i % 2 + 1)})
        if i % 4 == 0:
            m["tasks"].append({"task_id": "t1"})
        if i % 5 == 0:
            m["attempts"].append({"attempt_id": "a1", "operation_id": "op2"})
        docs = [observation(source, "request_id", ext), observation(source, "request_id", "missing-%d" % i)]
        if i % 2: docs.reverse()
        add(f"generated-{i:03d}", docs, m)
        i += 1
    return out


def rendered():
    lines = []
    for case in cases():
        result = ti._identity_chain_python(copy.deepcopy(case["input"]))
        canonical = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        lines.append(json.dumps(dict(case, canonical=canonical), ensure_ascii=False, sort_keys=True))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--coverage", action="store_true")
    args = parser.parse_args()
    expected = rendered()
    if args.check:
        actual = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
        if actual != expected:
            print("vectors.jsonl is stale", file=sys.stderr)
            return 1
        print(f"identity vectors match Python ({len(cases())} vectors)")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(expected, encoding="utf-8")
    print(f"wrote {len(cases())} vectors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
