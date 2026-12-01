"""Recompute the release statistics from the unpacked v1.2 evidence, using only the standard library."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

TIERS = ("E0", "E1", "E2", "E3")
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
FULL = ("invoice_arithmetic", "always_defer", "lookup", "Qwen2.5-0.5B", "Qwen2.5-7B",
        "Flash no-CoT", "Pro no-CoT", "V4.1 Flash no-CoT", "Flash low", "public_evidence_rules")
API = {"Flash no-CoT":"flash-no-cot", "Pro no-CoT":"pro-no-cot", "V4.1 Flash no-CoT":"v41-flash-no-cot",
       "Flash low":"flash-low", "Pro low":"pro-low-e3", "V4.1 Flash low":"v41-flash-low-e3",
       "Flash medium":"flash-medium-e3", "Flash high":"flash-high-e3"}


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def interval(counts, denominator, fixed_mix):
    """Exact discrete percentile bootstrap for equally sized base groups; tails are inclusive."""
    strata = defaultdict(list)
    for group, value in counts.items():
        strata[group.split("-")[0] if fixed_mix else "all"].append(value)
    mass = Counter({0:1})
    for values in strata.values():
        weights = Counter(values)
        for _ in values:
            updated = Counter()
            for total, n in mass.items():
                for k, freq in weights.items():
                    updated[total+k] += n*freq
            mass = updated
    def quantile(percent):
        cumulative = 0
        threshold = sum(mass.values()) * percent
        for total, weight in sorted(mass.items()):
            cumulative += weight
            if cumulative * 1000 >= threshold:
                return total
    return [quantile(25)/denominator, quantile(975)/denominator]


def describe(counts, denominator):
    return {"count":sum(counts.values()), "n":denominator,
            "fixed_mix_95":interval(counts, denominator, True),
            "pooled_95":interval(counts, denominator, False)}


def analyze(root):
    base = root / "data/baseline"
    source = rows(base/"structure.csv")
    payment = {(r["case"],r["tier"]):r["truth"] for r in source}
    assert len(payment)==len(source)==216
    cases = [json.loads(l) for l in (root/"track_b_v2/cases.jsonl").read_text().splitlines() if l.strip()]
    twins = {c["case"] for c in cases if c["gold"]["verdict_unique"]!=c["gold"]["verdict_permitted"]}
    truth = {k:INSUFFICIENT if k[0] in twins and k[1]=="E3" else v for k,v in payment.items()}
    assert len(twins)==6 and sum(v!=payment[k] for k,v in truth.items())==6
    group_for = {key:key[0].split("#")[0] for key in truth}
    sizes = Counter(group_for.values())
    assert len(sizes)==18 and set(sizes.values())=={12}
    assert sorted(Counter(g.split("-")[0] for g in sizes).values())==[6,6,6]
    pairs = json.loads((base/"diagnostics.json").read_text())["e3_pairs"]
    assert Counter(p["group"] for p in pairs)==Counter({g:2 for g in sizes})
    assert len({tuple(sorted(p["cases"])) for p in pairs})==36
    for p in pairs:
        assert all(group_for[c,"E3"]==p["group"] for c in p["cases"])
    predictions = defaultdict(dict)
    hashes = {}
    def add(method,r):
        key = r["case"], r.get("tier") or r["level"]
        assert key not in predictions[method] and r["truth"]==payment[key]
        predictions[method][key] = r["predicted"]
        if r.get("prompt_sha256"):
            assert hashes.setdefault(key,r["prompt_sha256"])==r["prompt_sha256"]
    for r in source:
        add("lookup",r)
    for r in rows(base/"predictions-7b.csv"):
        add(r["method"],r)
    for r in rows(base/"predictions-05b.csv"):
        if r["method"]=="Qwen2.5-0.5B":
            add(r["method"],r)
    for method,filename in API.items():
        recorded = rows(root/"data/api"/(filename+".csv"))
        assert len({r["request_id"] for r in recorded})==len(recorded) and all(r["request_id"] for r in recorded)
        for r in recorded:
            add(method,r)
    assert len(set(hashes.values()))==180 and set(hashes)==set(truth)
    e3keys = {k for k in truth if k[1]=="E3"}
    totals, paired, methods = {},{},{}
    def checked_counts(pred, labels):
        return {g:sum(pred[c,"E3"]==labels[c,"E3"] and pred[d,"E3"]==labels[d,"E3"]
                      for p in pairs if p["group"]==g for c,d in [p["cases"]]) for g in sizes}
    for m,pred in predictions.items():
        assert set(pred)==(set(truth) if m in FULL else e3keys)
        correct = {k:int(truth[k]==v) for k,v in pred.items()}
        totals[m] = {g:sum(v for k,v in correct.items() if group_for[k]==g) for g in sizes}
        paired[m] = checked_counts(pred,truth)
        by_hash = defaultdict(list)
        for k,hit in correct.items():
            by_hash[hashes[k]].append(hit)
        methods[m] = {"accuracy":describe(totals[m],len(pred)), "pair_pass":describe(paired[m],36),
                      "prompt_equal_accuracy":float(sum(Fraction(sum(x),len(x)) for x in by_hash.values())/len(by_hash)),
                      "payment_correct":sum(v==payment[k] for k,v in pred.items()),
                      "payment_pairs":sum(checked_counts(pred,payment).values()),
                      "tier_correct":{t:sum(v for k,v in correct.items() if k[1]==t) for t in sorted({k[1] for k in pred})}}
    comparisons = {}
    for a,b in [("Flash low","lookup"),("Flash low","Flash no-CoT"),("Flash low","Qwen2.5-7B"),
                ("lookup","Qwen2.5-7B"),("public_evidence_rules","lookup")]:
        comparisons[a+" vs "+b] = {metric:describe({g:values[a][g]-values[b][g] for g in sizes},n)
                                   for metric,values,n in [("accuracy",totals,216),("pair_pass",paired,36)]}
    errors = Counter(k[0].split("-")[0] for k in e3keys if predictions["Flash low"][k]!=truth[k])
    joint = {s:dict(Counter(f"{int(predictions['Flash low'][k]==v)}{int(predictions['lookup'][k]==v)}"
                    for k,v in truth.items() if (v==INSUFFICIENT)==insufficient))
             for s,insufficient in [("sufficient",False),("insufficient",True)]}
    tiers = {t:{mode:dict(Counter(v for k,v in labels.items() if k[1]==t))
                for mode,labels in [("verification",truth),("payment",payment)]} for t in TIERS}
    return {"methods":methods, "paired_contrasts":comparisons, "tier_truth":tiers,
            "flash_low_E3_errors":dict(errors), "flash_low_lookup_joint_correct":joint}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replication",type=Path)
    args=parser.parse_args()
    print(json.dumps(analyze(args.replication),indent=2,sort_keys=True))
