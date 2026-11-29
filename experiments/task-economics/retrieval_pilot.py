"""Assign and run the small, frozen, local FiQA tool-availability experiment."""

import argparse
import csv
import hashlib
import io
import itertools
import json
import os
import random
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter
from pathlib import Path


STOP = set("a an and are as at be by can do does for from how i in is it my of on or that the this to what when which why with".split())


def archive(path, plan):
    raw = path.read_bytes()
    if (hashlib.md5(raw).hexdigest() != plan["archive_publisher_md5"] or
            hashlib.sha256(raw).hexdigest() != plan["archive_sha256"]):
        raise ValueError("Archive differs from the publisher's checksum")
    return zipfile.ZipFile(path)


def make_assignments(data, plan):
    # The only information read for assignment is membership in the public test split.
    with data.open("fiqa/qrels/test.tsv") as src:
        rows = csv.DictReader(io.TextIOWrapper(src, encoding="utf-8"), delimiter="\t")
        population = sorted({row["query-id"] for row in rows}, key=int)
    arms = list(plan["arms"])
    n = plan["n_tasks"]
    orders = list(itertools.permutations(arms))
    if n % len(orders) or n % 2:
        raise ValueError("The randomized block design needs balanced periods and placements")
    rng = random.Random(plan["seed"])
    tasks = rng.sample(population, n)
    periods = orders * (n // len(orders))
    position = [False, True] * (n // 2)
    rng.shuffle(periods)
    rng.shuffle(position)
    assignments = []
    for task, order, extra_first in zip(tasks, periods, position):
        for slot, arm in enumerate(order, start=1):
            menu = plan["arms"][arm].copy()
            if extra_first:
                menu.reverse()
            assignments.append(dict(task_id=task, run_id=f"fiqa-{task}-{slot}", slot=slot,
                                    arm=arm, presented=menu))
    return assignments


def documents(data, name):
    with data.open(f"fiqa/{name}.jsonl") as handle:
        for line in handle:
            yield json.loads(line)


def build_index(data):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE answers USING fts5(text, tokenize='unicode61')")
    db.executemany("INSERT INTO answers(rowid,text) VALUES (?,?)",
                   ((int(d["_id"]), d["text"]) for d in documents(data, "corpus")))
    db.execute("CREATE VIRTUAL TABLE vocabulary USING fts5vocab(answers, row)")
    frequencies = dict(db.execute("SELECT term, doc FROM vocabulary"))
    db.execute("PRAGMA query_only = ON")
    return db, frequencies


def retrieve(db, frequencies, tool, question, k):
    tokens = [w for w in re.findall(r"[a-z0-9]+", question.lower()) if w not in STOP][:24]
    words = list(dict.fromkeys(tokens))
    if tool == "focused":
        words = sorted((w for w in words if w in frequencies), key=lambda w: (frequencies[w], w))[:3]
    elif tool == "phrase":
        words.extend(dict.fromkeys(f"{a} {b}" for a, b in zip(tokens, tokens[1:])))
    elif tool != "lexical":
        raise ValueError(f"Unknown tool {tool}")
    if not words:
        return []
    expression = " OR ".join(f'"{word}"' for word in words)
    rows = db.execute("SELECT rowid FROM answers WHERE answers MATCH ? ORDER BY bm25(answers), rowid LIMIT ?",
                      (expression, k))
    return [str(row[0]) for row in rows]


def decision(model, tokenizer, question, menu, plan):
    import mlx.core as mx

    options = dict(zip("AB", menu))
    labels = list(options) + ["N"]
    lines = [f"{letter}: {plan['descriptions'][name]}" for letter, name in options.items()]
    lines.append("N: " + plan["abstain_description"])
    messages = [{"role": "system", "content": plan["system_prompt"]},
                {"role": "user", "content": "Question: " + question + "\nOptions:\n" + "\n".join(lines)}]
    tokens = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)
    option_tokens = [tokenizer.encode(letter, add_special_tokens=False) for letter in labels]
    if any(len(ids) != 1 for ids in option_tokens):
        raise ValueError("Choice letters are not single tokens")
    logits = model(mx.array([tokens]))[0, -1, [ids[0] for ids in option_tokens]]
    logits = logits.astype(mx.float32).tolist()
    winner = max(range(len(labels)), key=logits.__getitem__)
    fingerprint = hashlib.sha256(json.dumps(tokens, separators=(",", ":")).encode()).hexdigest()
    return options.get(labels[winner]), dict(zip(labels, logits)), fingerprint


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_lines(path, rows):
    if path.exists():
        raise FileExistsError(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as out:
        tmp = Path(out.name)
        try:
            for record in rows:
                out.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n")
            out.flush()
            os.link(tmp, path)
        finally:
            tmp.unlink()


def check_model(directory, checksum_file):
    for line in checksum_file.read_text(encoding="utf-8").splitlines():
        expected, name = line.split()
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Model asset differs: {name}")


def execute(data, assignments, plan, directory):
    from mlx_lm import load

    model, tokenizer = load(str(directory))
    queries = {str(q["_id"]): q["text"] for q in documents(data, "queries")}
    db, frequencies = build_index(data)
    try:
        for assignment in assignments:
            run = assignment["run_id"]
            menu = assignment["presented"]
            question = queries[assignment["task_id"]]
            selected, logits, prompt_hash = decision(model, tokenizer, question, menu, plan)
            status, result, error_type = "abstained", [], None
            if selected:
                try:
                    result = retrieve(db, frequencies, selected, question, plan["k"])
                    status = "completed"
                except sqlite3.Error as error:
                    status, error_type = "error", type(error).__name__
            yield dict(**assignment, decision_id=run+"-choice", eligible=plan["arms"][assignment["arm"]],
                       retrieved_candidates=None, decision_authority="model", choice_mode="exclusive",
                       selected=selected, option_logits=logits, prompt_token_sha256=prompt_hash,
                       operation_id=run+"-retrieve" if selected else None, attempt_id=run+"-1" if selected else None,
                       status=status, error_type=error_type, document_ids=result,
                       supplier_charge=None, total_cost=None)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["assign", "run"])
    parser.add_argument("protocol", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("assignments", type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan = json.loads(args.protocol.read_text(encoding="utf-8"))
    with archive(args.archive, plan) as data:
        if args.stage == "assign":
            write_lines(args.assignments, make_assignments(data, plan))
            return
        if not args.model_dir or not args.output:
            parser.error("run requires --model-dir and --output")
        check_model(args.model_dir, args.protocol.with_name("model.sha256"))
        assignments = read_lines(args.assignments)
        if Counter(a["arm"] for a in assignments) != Counter({arm: plan["n_tasks"] for arm in plan["arms"]}):
            raise ValueError("Arms are out of balance")
        write_lines(args.output, execute(data, assignments, plan, args.model_dir))


if __name__ == "__main__":
    main()
