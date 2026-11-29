"""Can the use-count choice and the effect-based choice both be made?"""

import argparse
import json
from pathlib import Path


def batch_record(directory, alternatives):
    report = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    measure = []
    for arm, tool in zip(("G1", "G2"), alternatives):
        group = report["cohorts"][arm]
        counts = group["tools"][tool]
        measure.append(dict(arm=arm, presented=counts["presented"], calls=counts["selected"],
                            runs_using=counts["selected"], last_batch_runs=counts["selected"],
                            selected_and_hit=counts["selected_and_hit"], hits_itt=group["hits"],
                            assigned=group["assigned"]))
    # Each task can have at most one search. All three count proxies then coincide.
    plan = json.loads((directory / "protocol.json").read_text(encoding="utf-8"))
    if plan["max_searches_per_run"] != 1 or measure[0]["assigned"] != measure[1]["assigned"]:
        raise ValueError("This diagnostic assumes a single decision and equal-size task arms")
    rate_gap = measure[0]["calls"]/measure[0]["assigned"] - measure[1]["calls"]/measure[1]["assigned"]
    use_choice = "A" if rate_gap > 0 else "B" if rate_gap < 0 else "tie"
    effect = next(r for r in report["paired_comparisons"] if r["contrast"] == "G1-G2")
    low, high = effect["paired_bootstrap_95"]
    effect_choice = "A" if low > 0 else "B" if high < 0 else "unresolved"
    evaluable = use_choice != "tie" and effect_choice != "unresolved"
    return dict(study=plan["study"], arms=measure, choice_by_use=use_choice,
                paired_hit_rate_difference=effect["difference"], unadjusted_interval=[low, high],
                choice_by_exploratory_interval=effect_choice, both_decidable=evaluable,
                disagree=(use_choice != effect_choice) if evaluable else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("open_menu", type=Path)
    parser.add_argument("masked_menu", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    records = [batch_record(args.open_menu, ("phrase", "focused")),
               batch_record(args.masked_menu, ("alternative", "alternative"))]
    comparisons = [row["disagree"] for row in records if row["both_decidable"]]
    result = dict(batches=records, total_cohorts=len(records), comparable_cohorts=len(comparisons),
                  disagreement_rate=sum(comparisons)/len(comparisons) if comparisons else None)
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
