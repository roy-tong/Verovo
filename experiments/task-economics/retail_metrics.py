"""Recount both successful and unsuccessful tau2 retail simulations from frozen inputs."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path


INPUTS = {
    "gpt-4.1-2025-04-14": "5fc5b96ada0fe46a463eaed98d1bfed9947fe073bac052290162dae18d71394e",
    "claude-3-7-sonnet-20250219": "ed41dbd18c080154156484e3a0122c095e324a11367a640d88e15956daed7b9d",
}
GROUPS = ("all", "pass", "fail")


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(raw_dir, destination):
    groups = defaultdict(Counter)
    tool_counts = defaultdict(Counter)
    runs = []
    all_ids = set()
    cohort = None
    for model, expected in INPUTS.items():
        path = raw_dir / f"{model}_retail_default_gpt-4.1-2025-04-14_4trials.json.gz"
        data = gzip.decompress(path.read_bytes())
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Source bytes differ for {model}")
        record = json.loads(data, parse_float=Decimal)
        tasks = {t["id"]: t for t in record["tasks"]}
        trials = {(s["task_id"], s["trial"]): s["seed"] for s in record["simulations"]}
        expected_keys = {(t, i) for t in tasks for i in range(4)}
        if set(trials) != expected_keys or len(trials) != len(record["simulations"]):
            raise ValueError("Incomplete or repeated task/trial")
        config = record["info"].copy()
        config["agent_info"] = {k: v for k, v in config["agent_info"].items() if k != "llm"}
        design = (tasks, trials, config)
        if cohort is not None and design != cohort:
            raise ValueError("Task definitions, seeds or settings differ")
        cohort = design
        for sim in sorted(record["simulations"], key=lambda s: (int(s["task_id"]), s["trial"])):
            reward = sim["reward_info"]
            score = reward["reward"]
            parts = reward["reward_breakdown"]
            if reward["reward_basis"] != ["DB", "COMMUNICATE"] or score not in (0, 1) or score != parts["DB"] * parts["COMMUNICATE"]:
                raise ValueError("Unrecognized grading rule")
            identifier = sim["id"]
            if identifier in all_ids:
                raise ValueError("Duplicate run")
            all_ids.add(identifier)
            batches = [m["tool_calls"] for m in sim["messages"] if m["role"] == "assistant" and m.get("tool_calls")]
            calls = [c for batch in batches for c in batch]
            replies = [m for m in sim["messages"] if m["role"] == "tool"]
            ids = [c["id"] for c in calls]
            if (not all(ids) or len(ids) != len(set(ids)) or Counter(ids) != Counter(r["id"] for r in replies)
                    or any(c["requestor"] != "assistant" for c in calls)
                    or any(r["requestor"] != "assistant" or type(r["error"]) is not bool for r in replies)):
                raise ValueError(f"Unlinked request or response in {identifier}")
            counts = Counter(c["name"] for c in calls)
            final = {c["name"] for c in batches[-1]} if batches else set()
            errors = sum(r["error"] for r in replies)
            stats = dict(runs=1, calls=len(calls), error_replies=errors,
                         no_tool=int(not calls), with_error=int(errors > 0),
                         called_no_error=int(bool(calls) and errors == 0),
                         multi_call_last=int(bool(batches) and len(batches[-1]) > 1))
            runs.append(dict(model=model, task_id=sim["task_id"], trial=sim["trial"], run_id=identifier,
                             passed=int(score), calls=len(calls), error_replies=errors,
                             unique_tools=len(counts), final_tools="|".join(sorted(final))))
            for group in ("all", "pass" if score else "fail"):
                groups[group].update(stats)
                for name, number in counts.items():
                    tool_counts[group, name].update(calls=number, runs_with_tool=1, runs_in_last_batch=int(name in final))

    names = sorted({name for _, name in tool_counts})
    rows = []
    for group in GROUPS:
        for name in names:
            stats = tool_counts[group, name]
            rows.append(dict(cohort=group, tool=name, assigned_runs=groups[group]["runs"],
                             calls=stats["calls"], runs_with_tool=stats["runs_with_tool"],
                             runs_in_last_batch=stats["runs_in_last_batch"]))
        if sum(tool_counts[group, n]["calls"] for n in names) != groups[group]["calls"]:
            raise ValueError("Call total differs")
        if sum(groups[group][k] for k in ("no_tool", "with_error", "called_no_error")) != groups[group]["runs"]:
            raise ValueError("Error states do not partition runs")
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(destination / "retail_runs.csv", runs)
    write_csv(destination / "retail_tools.csv", rows)
    write_csv(destination / "retail_cohorts.csv", [dict(cohort=g, **groups[g]) for g in GROUPS])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    summarize(args.raw_dir, args.destination)
