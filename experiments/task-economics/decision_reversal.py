"""Compare which tools lead the review queue under three counting rules."""

import argparse
import gzip
import hashlib
import itertools
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from retail_metrics import INPUTS, write_csv


METRICS = ("runs_with_tool", "runs_in_last_batch", "calls")
SEED = 20261129
RESAMPLES = 2000


def counters():
    return {m: Counter() for m in METRICS}


def task_groups(source):
    groups = defaultdict(lambda: defaultdict(counters))
    memberships = defaultdict(set)
    for model, digest in INPUTS.items():
        name = f"{model}_retail_default_gpt-4.1-2025-04-14_4trials.json.gz"
        raw = gzip.decompress((source/name).read_bytes())
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected input {name}")
        dataset = json.loads(raw)
        for sim in dataset["simulations"]:
            task = sim["task_id"]
            key = (model,sim["trial"])
            if key in memberships[task]:
                raise ValueError("Duplicate run within task")
            memberships[task].add(key)
            batches = [m["tool_calls"] for m in sim["messages"] if m["role"] == "assistant" and m.get("tool_calls")]
            calls = [c["name"] for batch in batches for c in batch]
            last = {c["name"] for c in batches[-1]} if batches else set()
            for cohort in ("pooled", model):
                stats = groups[cohort][task]
                stats["calls"].update(calls)
                stats["runs_with_tool"].update(set(calls))
                stats["runs_in_last_batch"].update(last)
    expected = {(model, i) for model in INPUTS for i in range(4)}
    if len(memberships) != 114 or any(group != expected for group in memberships.values()):
        raise ValueError("Incomplete task blocks")
    return groups


def leaders(scores):
    highest = max(scores.values(), default=0)
    return {name for name, value in scores.items() if highest and value == highest}


def status(left, right):
    if not left or not right:
        return "unrankable"
    if left == right:
        return "same_top_set"
    if left.isdisjoint(right):
        return "necessarily_changed"
    return "depends_on_tie"


def quantile(sorted_samples, level):
    pos = (len(sorted_samples)-1)*level
    index = int(pos)
    return sorted_samples[index]+(pos-index)*(sorted_samples[min(index+1, len(sorted_samples)-1)]-sorted_samples[index])


def summary(rows):
    counts = Counter(r["status"] for r in rows)
    decisions = [r["status"] for r in rows if r["status"] != "unrankable"]
    n = len(decisions)
    record = dict(cohorts=len(rows), rankable=n, **{k: counts[k] for k in
                  ("necessarily_changed", "depends_on_tie", "same_top_set", "unrankable")})
    low, high, interval = None, None, None
    if n:
        low = counts["necessarily_changed"]/n
        high = (counts["necessarily_changed"]+counts["depends_on_tie"])/n
        rng = random.Random(SEED)
        # Equal ordered base tasks and seed give the same indices in all contrasts.
        draws = sorted(rng.choices(decisions, k=n).count("necessarily_changed")/n for _ in range(RESAMPLES))
        interval = [quantile(draws, q) for q in (0.025, 0.975)]
    return dict(**record, necessary_rate=low, tie_sensitive_upper=high, necessary_rate_bootstrap_95=interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    all_rows, results = [], []
    for cohort, tasks in sorted(task_groups(args.raw_dir).items()):
        for left, right in itertools.combinations(METRICS, 2):
            rows = []
            for task, metrics in sorted(tasks.items(), key=lambda x: int(x[0])):
                a, b = leaders(metrics[left]), leaders(metrics[right])
                rows.append(dict(cohort=cohort, task_id=task, metric_left=left, metric_right=right,
                                 top_left="|".join(sorted(a)), top_right="|".join(sorted(b)), status=status(a,b)))
            all_rows.extend(rows)
            results.append(dict(cohort=cohort, metric_left=left, metric_right=right, **summary(rows)))
    args.destination.mkdir(parents=True, exist_ok=True)
    write_csv(args.destination / "decision_by_task.csv", all_rows)
    content = dict(primary=["runs_with_tool", "runs_in_last_batch"], resamples=RESAMPLES, seed=SEED, results=results)
    (args.destination / "decision_summary.json").write_text(json.dumps(content, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
