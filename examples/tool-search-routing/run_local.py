#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "extensions" / "tool_search_adapter"))
sys.path.insert(0, str(ROOT / "healthcheck"))

import verovo_tool_search
import verovo_litellm_adapter
from verovo_healthcheck import task_economics


def main():
    parser = argparse.ArgumentParser(description="Offline Tool Search → presentation log → economics replay")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--configuration", default="cross_source_verify")
    parser.add_argument("--task-type", default="multistep_retrieval")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    if out.exists():
        raise FileExistsError("choose a new output directory")
    out.mkdir(parents=True)
    selected = verovo_tool_search.candidates(args.profile, args.configuration, args.task_type)
    openai = verovo_tool_search.openai_tool_search(args.profile, args.configuration, args.task_type)
    anthropic = verovo_tool_search.anthropic_tool_search(args.profile, args.configuration, args.task_type)
    litellm = verovo_litellm_adapter.litellm_tool_search(args.profile, args.configuration, args.task_type)
    (out / "openai-tools.json").write_text(json.dumps(openai, indent=2) + "\n", encoding="utf-8")
    (out / "anthropic-tool-search.json").write_text(json.dumps(anthropic, indent=2) + "\n", encoding="utf-8")
    (out / "litellm-tools.json").write_text(json.dumps(litellm, indent=2) + "\n", encoding="utf-8")

    observations = []
    for index in range(3):
        row = verovo_tool_search.presentation_observation(selected, "task-%d" % index, "decision-%d" % index)
        first = selected[0]["candidate_id"]
        row.update({
            "selection_source": "agent", "selected_candidate_id": first,
            "merged_context_retained": {first: True}, "cited_in_output": {first: True},
            "hit_candidate_ids": [first],
        })
        observations.append(row)
    (out / "presentation.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in observations), encoding="utf-8")
    case = {
        "case_id": "synthetic-tool-search-routing",
        "currency": "USD",
        "period": {"start": "2026-12-01", "end": "2026-12-31"},
        "tasks": [{"task_id": "task-%d" % index} for index in range(3)],
        "decision_opportunities": observations,
    }
    economics = task_economics.evaluate(case)
    (out / "economics.json").write_text(json.dumps(economics, indent=2) + "\n", encoding="utf-8")
    summary = {
        "status": "PASS", "top_k": len(selected),
        "candidates": [row["candidate_id"] for row in selected],
        "candidate_funnel": economics["candidate_funnel"],
        "external_calls": 0,
    }
    print(json.dumps(summary, indent=2))
    return 0 if len(selected) == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
