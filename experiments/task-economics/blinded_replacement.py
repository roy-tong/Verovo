"""Matched-menu follow-up on FiQA questions excluded from the first pilot."""

import argparse
import csv
import hashlib
import io
import itertools
import json
import random
import sqlite3
from pathlib import Path

from retrieval_pilot import archive, build_index, check_model, decision, documents, read_lines, retrieve, write_lines


def assign(data, plan, prior):
    if hashlib.sha256(prior.read_bytes()).hexdigest() != plan["prior_assignments_sha256"]:
        raise ValueError("First pilot assignment file differs")
    used = {row["task_id"] for row in read_lines(prior)}
    with data.open("fiqa/qrels/test.tsv") as f:
        population = {row["query-id"] for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"), delimiter="\t")}
    rng = random.Random(plan["seed"])
    n = plan["n_tasks"]
    tasks = rng.sample(sorted(population - used, key=int), n)
    orders = list(itertools.permutations(plan["arms"]))
    if n % len(orders) or n % 2:
        raise ValueError("Unbalanced study size")
    orders *= n // len(orders)
    placements = [False, True] * (n // 2)
    rng.shuffle(orders)
    rng.shuffle(placements)
    for task, arms, alternative_first in zip(tasks, orders, placements):
        menu = ["alternative", "base"] if alternative_first else ["base", "alternative"]
        for slot, arm in enumerate(arms, start=1):
            yield dict(task_id=task, run_id=f"blind-{task}-{slot}", slot=slot, arm=arm, presented=menu)


def run(data, assignments, plan, directory):
    from mlx_lm import load

    model, tokenizer = load(str(directory))
    queries = {q["_id"]: q["text"] for q in documents(data, "queries")}
    db, frequencies = build_index(data)
    prompt_by_task = {}
    try:
        for row in assignments:
            key, task, menu = row["run_id"], row["task_id"], row["presented"]
            selected, logits, digest = decision(model, tokenizer, queries[task], menu, plan)
            if prompt_by_task.setdefault(task, (digest, selected)) != (digest, selected):
                raise ValueError(f"Prompt or model selection differs across masked conditions for task {task}")
            backend = None if selected is None else plan["backends"][row["arm"]][selected]
            status, ids, error = "abstained", [], None
            if backend is not None:
                try:
                    ids = retrieve(db, frequencies, backend, queries[task], plan["k"])
                    status = "completed"
                except sqlite3.Error as exc:
                    status, error = "error", type(exc).__name__
            yield dict(**row, decision_id=key+"-choice", eligible=plan["arms"][row["arm"]],
                       retrieved_candidates=None, decision_authority="model", choice_mode="exclusive",
                       selected=selected, backend=backend, option_logits=logits, prompt_token_sha256=digest,
                       operation_id=key+"-retrieve" if selected else None, attempt_id=key+"-1" if selected else None,
                       status=status, error_type=error, document_ids=ids, supplier_charge=None, total_cost=None)
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["assign", "run"])
    for field in ("protocol", "archive", "prior", "assignments"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--output", type=Path)
    a = parser.parse_args()
    plan = json.loads(a.protocol.read_text(encoding="utf-8"))
    with archive(a.archive, plan) as data:
        if a.stage == "assign":
            write_lines(a.assignments, assign(data, plan, a.prior))
        else:
            if not a.output or not a.model_dir:
                parser.error("run requires --model-dir and --output")
            check_model(a.model_dir, a.protocol.parent.parent / "model.sha256")
            write_lines(a.output, run(data, read_lines(a.assignments), plan, a.model_dir))
