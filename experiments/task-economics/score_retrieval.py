"""Independently grade an assigned retrieval cohort with publisher relevance labels."""

import argparse
import csv
import hashlib
import io
import json
import math
import random
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


def load_records(path):
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    mapped = {r["run_id"]: r for r in records}
    if len(mapped) != len(records):
        raise ValueError("Duplicate run identifiers")
    return mapped


def reference(archive, plan):
    raw = archive.read_bytes()
    if (hashlib.md5(raw).hexdigest() != plan["archive_publisher_md5"] or
            hashlib.sha256(raw).hexdigest() != plan["archive_sha256"]):
        raise ValueError("Unexpected FiQA archive")
    qrels = defaultdict(set)
    with zipfile.ZipFile(archive) as data, data.open("fiqa/qrels/test.tsv") as f:
        rows = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"), delimiter="\t")
        for row in rows:
            if int(row["score"]) > 0:
                qrels[row["query-id"]].add(row["corpus-id"])
    return qrels


def grade(plan, assigned, observed, qrels):
    if assigned.keys() != observed.keys():
        raise ValueError("Missing or extra run relative to the assignment")
    tasks = defaultdict(dict)
    rows = []
    for run, invitation in assigned.items():
        trace = observed[run]
        task, arm = invitation["task_id"], invitation["arm"]
        menu, choice = invitation["presented"], trace["selected"]
        if (any(trace[key] != value for key, value in invitation.items())
                or sorted(menu) != sorted(plan["arms"][arm])
                or arm in tasks[task] or not qrels.get(task)):
            raise ValueError(f"Invalid assignment or missing positive reference for {run}")
        ids, status = trace["document_ids"], trace["status"]
        if (len(ids) > plan["k"] or len(set(ids)) != len(ids) or any(type(d) is not str for d in ids)
                or (choice is not None and choice not in menu)
                or status not in {"completed", "abstained", "error"}
                or (status == "abstained") != (choice is None)
                or (status != "completed" and ids)
                or bool(trace["attempt_id"]) != (choice is not None)
                or bool(trace["operation_id"]) != (choice is not None)):
            raise ValueError(f"Invalid result or unpresented choice for {run}")
        hits = sorted(set(ids) & qrels[task], key=int)
        passed = int(bool(hits))
        tasks[task][arm] = passed
        rows.append(dict(task_id=task, run_id=run, arm=arm, selected=choice, status=status,
                         graded_hit=passed, matching_ids="|".join(hits), reference_count=len(qrels[task])))
    if len(tasks) != plan["n_tasks"] or any(set(results) != set(plan["arms"]) for results in tasks.values()):
        raise ValueError("Incomplete task blocks")
    return rows, tasks


def quantile(values, fraction):
    pos = fraction * (len(values)-1)
    i = int(pos)
    return values[i] + (pos-i) * (values[min(i+1, len(values)-1)]-values[i])


def paired(tasks, a, b, plan):
    diff = [y[a]-y[b] for _, y in sorted(tasks.items(), key=lambda item: int(item[0]))]
    n = len(diff)
    wins, losses = diff.count(1), diff.count(-1)
    discordance = wins+losses
    rng = random.Random(plan["bootstrap_seed"])
    draws = sorted(sum(rng.choices(diff, k=n))/n for _ in range(plan["bootstrap_resamples"]))
    result = dict(contrast=f"{a}-{b}", task_blocks=n, wins=wins, losses=losses, ties=n-discordance,
                  difference=statistics.mean(diff), paired_bootstrap_95=[quantile(draws,q) for q in (0.025,0.975)])
    if [a, b] == plan["primary_contrast"]:
        result["exact_mcnemar_p"] = min(1., 2*sum(math.comb(discordance, k) for k in range(min(wins,losses)+1))/2**discordance)
    if not discordance:
        result["discordance_one_sided_upper_95"] = 1-0.05**(1/n)
    return result


def report(plan, assigned, observed, qrels, destination):
    rows, tasks = grade(plan, assigned, observed, qrels)
    cohorts = {}
    for arm, tools in plan["arms"].items():
        group = [r for r in rows if r["arm"] == arm]
        present = Counter(tool for r in group for tool in assigned[r["run_id"]]["presented"])
        chosen = Counter(r["selected"] for r in group)
        cohorts[arm] = dict(assigned=len(group), hits=sum(r["graded_hit"] for r in group),
                            abstentions=chosen[None], errors=sum(r["status"] == "error" for r in group),
                            tools={t: dict(presented=present[t], selected=chosen[t],
                                           selected_and_hit=sum(r["selected"] == t and r["graded_hit"] for r in group))
                                   for t in tools},
                            actual_supplier_charge=None, cost_per_accepted_task=None)
    contrasts = [paired(tasks, a, b, plan) for a,b in [plan["primary_contrast"], *plan["secondary_contrasts"]]]
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "outcomes.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    result = dict(study=plan["study"], k=plan["k"], cohorts=cohorts, paired_comparisons=contrasts)
    (destination / "summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("protocol", "archive", "assignments", "decisions", "destination"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    plan = json.loads(a.protocol.read_text(encoding="utf-8"))
    report(plan, load_records(a.assignments), load_records(a.decisions), reference(a.archive, plan), a.destination)
