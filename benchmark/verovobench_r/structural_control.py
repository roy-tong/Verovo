"""Fit a public-schema lookup on development groups and score held-out groups."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import gate2


def signature(view):
    units = tuple(sorted({line["unit"] for line in view["invoice"]["lines"]}))
    return tuple(sorted(view)), units, tuple(sorted(view.get("contract", {})))


def cents(value):
    return int(Decimal(str(value)) * 100)


def credit_bounds(view):
    terms = view["contract"]
    resolved = defaultdict(set)
    for event in view["events"]:
        if event["outcome"] == "resolved":
            resolved[event["operation_id"]].add(event["handoff"])
    gross = sum(cents(terms["units"]["assisted_resolution" if True in flags else "resolution"])
                for flags in resolved.values())
    credit = terms["credits"]
    maximum = min(credit["max_credits_per_period"], view["state"]["opening_credit_credits"])
    return gross - maximum * cents(credit["credit_value_usd"]), gross


def main(paper):
    data = paper / "数据"
    folder = data / "买方度量-v1.2"
    references = data / "买方度量-v1.0-20261129/账单基线/credit_amount_reference.csv"
    with references.open() as f:
        reference = {r["case"]: r for r in csv.DictReader(f)}
    fit = defaultdict(Counter)
    cases = []
    checked = set()
    for w in gate2.build(18)[0]:
        group = int(w["base_group_id"].rsplit("B", 1)[1])
        if group < 4:
            continue
        for tier in gate2.LEVELS:
            view = gate2.public_input(w, tier)
            key = signature(view)
            label = w["evidence_truth"][tier]["existence"]
            if group < 12:
                fit[key][label] += 1
            else:
                cases.append((w["instance_id"], tier, key, label))
            if tier == "E3" and w["instance_id"] in reference:
                ref = reference[w["instance_id"]]
                low, high = credit_bounds(view)
                invoice = cents(view["invoice"]["total"])
                assert (low, high, invoice) == tuple(int(ref[k]) for k in
                    ("permissible_bill_low_cents","permissible_bill_high_cents","invoice_cents"))
                assert (invoice < low) == (ref["price_breach"] == "True")
                if invoice < low:
                    assert (invoice-high, invoice-low) == tuple(int(ref[k]) for k in
                        ("delta_low_if_breach_cents","delta_high_if_breach_cents"))
                checked.add(w["instance_id"])
    assert len(checked) == len(reference) == 24
    rows = []
    for case, tier, key, truth in cases:
        votes = fit[key]
        leaders = [k for k in votes if votes[k] == max(votes.values())]
        choice = leaders[0] if len(leaders) == 1 else "INSUFFICIENT_EVIDENCE"
        rows.append(dict(case=case, tier=tier, truth=truth, predicted=choice))
    with (folder / "structure.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    summary = dict(credit_checked=len(checked), n=len(rows),
                   correct=sum(r["truth"] == r["predicted"] for r in rows),
                   unsupported=sum(r["truth"] == "INSUFFICIENT_EVIDENCE" and
                                   r["predicted"] != r["truth"] for r in rows))
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    main(parser.parse_args().paper)
