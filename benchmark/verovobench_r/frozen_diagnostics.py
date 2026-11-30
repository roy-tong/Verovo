"""Reconcile the v1.2 archived predictions and compute fixed-suite diagnostics."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import gate2
from structural_control import signature

D, N, U = "DISCREPANCY", "NO_DISCREPANCY", "INSUFFICIENT_EVIDENCE"
LABELS = [D, N, U]


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def analyze(paper):
    data = paper / "数据"
    batch = data / "买方度量-v1.2"
    truth = {}
    predictions = defaultdict(dict)
    for r in rows(batch / "structure.csv"):
        key = r["case"], r["tier"]
        assert key not in truth
        truth[key] = r["truth"]
        predictions["lookup"][key] = r["predicted"]
    for folder, model in [(batch / "billing-7b", "Qwen2.5-7B"),
                          (data / "买方度量-v1.0-20261129/账单模型", "Qwen2.5-0.5B")]:
        for r in rows(folder / "predictions.csv"):
            key = r["case"], r["level"]
            assert truth[key] == r["truth"]
            if model.endswith("0.5B") and r["method"] != model:
                continue
            values = predictions[r["method"]]
            assert key not in values and r["predicted"] in LABELS
            values[key] = r["predicted"]
    assert len(truth) == 216 and all(v.keys() == truth.keys() for v in predictions.values())
    matrices = {}
    for method, values in predictions.items():
        matrices[method] = [[sum(truth[k] == a and values[k] == b for k in truth)
                             for b in LABELS] for a in LABELS]
    # Restrict comparisons to the richest evidence tier. Pair each compliant
    # variant with every anomalous variant in its own base group.
    groups = defaultdict(list)
    signatures = {}
    for world in gate2.build(18)[0]:
        key = world["instance_id"], "E3"
        if key in truth:
            groups[world["base_group_id"]].append(key)
            signatures[key] = signature(gate2.public_input(world, "E3"))
    pairs = []
    for group, keys in sorted(groups.items()):
        for a, b in combinations(keys, 2):
            if {truth[a], truth[b]} == {D, N}:
                pairs.append(dict(group=group, cases=[a[0], b[0]],
                                  same_signature=signatures[a] == signatures[b],
                                  both_correct={m:v[a] == truth[a] and v[b] == truth[b]
                                                for m,v in predictions.items()}))
    swaps = Counter()
    for k, label in truth.items():
        if label != U:
            small = predictions["Qwen2.5-0.5B"][k] == label
            large = predictions["Qwen2.5-7B"][k] == label
            swaps[f"{int(small)}{int(large)}"] += 1
    hits = defaultdict(dict)
    for r in rows(batch / "forced/outcomes.csv"):
        tools = hits[r["task_id"]]
        assert r["tool"] not in tools
        tools[r["tool"]] = int(r["hit"])
    mask = {r["task"] for r in rows(batch / "routing.csv")}
    assert len(hits) == 648 and len(mask) == 96 and mask <= hits.keys()
    joint = {tool:dict(Counter(f"{v['lexical']}{v[tool]}" for v in hits.values()))
             for tool in ("phrase","focused")}
    return dict(label_order=LABELS, truth_counts=dict(Counter(truth.values())),
                confusion_rows_truth_columns_prediction=matrices, sufficient_model_swaps=swaps,
                e3_pairs=pairs, forced_joint_baseline_then_alternative=joint,
                masked_always_baseline=sum(hits[k]["lexical"] for k in mask))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    print(json.dumps(analyze(parser.parse_args().paper), indent=2, sort_keys=True))
