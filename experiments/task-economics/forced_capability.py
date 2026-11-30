"""Forced-capability comparison: run every retrieval backend on every question.

No model, no menu, no routing, no abstention. This isolates backend capability
from the routing behavior measured by the menu experiments.

Usage:
  python3 forced_capability.py PROTOCOL FIQE_ARCHIVE OUT_DIR
"""
import argparse
import csv
import hashlib
import io
import json
import math
import random
import statistics
import zipfile
from collections import defaultdict
from pathlib import Path

import retrieval_pilot as pilot
from score_retrieval import quantile


def load_qrels(data):
    qrels = defaultdict(set)
    with data.open("fiqa/qrels/test.tsv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"), delimiter="\t"):
            if int(row["score"]) > 0:
                qrels[row["query-id"]].add(row["corpus-id"])
    return qrels


def paired(diff, resamples, seed):
    n = len(diff)
    wins, losses = diff.count(1), diff.count(-1)
    rng = random.Random(seed)
    draws = sorted(sum(rng.choices(diff, k=n)) / n for _ in range(resamples))
    p = min(1.0, 2 * sum(math.comb(wins + losses, k) for k in range(min(wins, losses) + 1))
            / 2 ** (wins + losses)) if wins + losses else 1.0
    return {"n": n, "wins": wins, "losses": losses, "ties": n - wins - losses,
            "difference": statistics.mean(diff),
            "paired_bootstrap_95": [quantile(draws, q) for q in (0.025, 0.975)],
            "exact_mcnemar_p": p}


def holm(rows):
    ordered = sorted(rows, key=lambda r: r["exact_mcnemar_p"])
    out, running = {}, 0.0
    for rank, row in enumerate(ordered):
        running = max(running, (len(ordered) - rank) * row["exact_mcnemar_p"])
        out[row["contrast"]] = min(1.0, running)
    for row in rows:
        row["holm_p"] = out[row["contrast"]]
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("protocol")
    ap.add_argument("archive")
    ap.add_argument("out")
    args = ap.parse_args()
    plan = json.loads(Path(args.protocol).read_text(encoding="utf-8"))

    raw = Path(args.archive).read_bytes()
    if (hashlib.md5(raw).hexdigest() != plan["archive_publisher_md5"]
            or hashlib.sha256(raw).hexdigest() != plan["archive_sha256"]):
        raise SystemExit("FiQA archive checksum mismatch")
    data = zipfile.ZipFile(args.archive)
    qrels = load_qrels(data)
    questions = {str(d["_id"]): d["text"] for d in pilot.documents(data, "queries")}
    tasks = sorted(qrels, key=int)
    if len(tasks) != plan["n_tasks"]:
        raise SystemExit(f"Expected {plan['n_tasks']} tasks, found {len(tasks)}")

    db, frequencies = pilot.build_index(data)
    tools = plan["tools"]
    hits = {t: {} for t in tools}
    rows = []
    for qid in tasks:
        for tool in tools:
            ids = pilot.retrieve(db, frequencies, tool, questions[qid], plan["k"])
            matched = sorted(set(ids) & qrels[qid], key=int)
            hit = int(bool(matched))
            hits[tool][qid] = hit
            rows.append({"task_id": qid, "tool": tool, "hit": hit,
                         "returned": len(ids), "matching_ids": "|".join(matched)})

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "outcomes.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["task_id", "tool", "hit", "returned", "matching_ids"])
        w.writeheader()
        w.writerows(rows)

    comparisons = []
    for a, b in plan["contrasts"]:
        diff = [hits[a][q] - hits[b][q] for q in tasks]
        row = paired(diff, plan["bootstrap_resamples"], plan["bootstrap_seed"])
        row["contrast"] = f"{a}-{b}"
        comparisons.append(row)
    comparisons = holm(comparisons)

    summary = {
        "study": plan["study"],
        "n_tasks": len(tasks),
        "k": plan["k"],
        "tools": {t: {"hits": sum(hits[t].values()),
                      "hit_rate": sum(hits[t].values()) / len(tasks)} for t in tools},
        "comparisons": comparisons,
        "routing": None,
        "cost_basis": plan["cost_basis"],
        "scope": plan["scope"],
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    print(json.dumps(summary["tools"], ensure_ascii=False, indent=2))
    for c in comparisons:
        print(f"{c['contrast']}: {c['difference']*100:+.2f}pp "
              f"[{c['paired_bootstrap_95'][0]*100:+.2f},{c['paired_bootstrap_95'][1]*100:+.2f}] "
              f"wins={c['wins']} losses={c['losses']} p={c['exact_mcnemar_p']:.4g} "
              f"holm={c['holm_p']:.4g}")


if __name__ == "__main__":
    main()
