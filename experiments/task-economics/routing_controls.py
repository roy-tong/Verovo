"""Compare routing policies within the same masked two-endpoint menu."""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def main(paper):
    data = paper / "数据"
    cohort = data / "检索工具干预-20261129/等长菜单复验"
    large = data / "买方度量-v1.0-20261129/7B同协议/等长菜单复验"
    runs = [json.loads(s) for s in (cohort / "assignments.jsonl").read_text().splitlines()]
    hits = defaultdict(dict)
    for row in read_csv(data / "买方度量-v1.2/forced/outcomes.csv"):
        hits[row["task_id"]][row["tool"]] = int(row["hit"])
    records = []
    for model, folder in [("0.5B", cohort), ("7B", large)]:
        model_runs = {r["run_id"]: r for r in read_csv(folder / "outcomes.csv")}
        assert len(model_runs) == len(runs) == 288
        for run in runs:
            backend = {"G0":"lexical", "G1":"phrase", "G2":"focused"}[run["arm"]]
            opts = {"base": hits[run["task_id"]]["lexical"],
                    "alternative": hits[run["task_id"]][backend]}
            observed = model_runs[run["run_id"]]
            actual = int(observed["graded_hit"])
            assert (observed["task_id"], observed["arm"]) == (run["task_id"], run["arm"])
            if observed["status"] == "abstained":
                assert observed["selected"] == "" and actual == 0
            else:
                assert observed["status"] == "completed"
                assert actual == opts[observed["selected"]]
            records.append(dict(model=model, arm=run["arm"], task=run["task_id"],
                                first=opts[run["presented"][0]], uniform=sum(opts.values()) / 2,
                                oracle=max(opts.values()), actual=actual))
    with (data / "买方度量-v1.2/routing.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, records[0])
        writer.writeheader()
        writer.writerows(records)
    totals = defaultdict(Counter)
    for row in records:
        totals[row["arm"] + "/" + row["model"]].update({k: row[k] for k in ("first","uniform","oracle","actual")})
    return totals


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])),indent=2))
