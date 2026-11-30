"""Run or replay the archived three-way audit with the named sensitivity model."""
import argparse
import csv
import json
from pathlib import Path

from model_bill_audit import infer, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("run", "score"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--checksums", type=Path)
    parser.add_argument("--device", choices=("cpu","gpu"), default="gpu")
    args = parser.parse_args()
    plan = json.loads((args.folder / "protocol.json").read_text())
    path = args.folder / "decisions.jsonl"
    if args.stage == "run":
        traces = infer(plan, args.model_dir, args.checksums, args.device)
        with path.open("x") as f:
            for trace in traces.values():
                f.write(json.dumps(trace) + "\n")
    else:
        records = [json.loads(line) for line in path.read_text().splitlines()]
        traces = {r["prompt_sha256"]: r for r in records}
        if len(traces) != len(records):
            raise ValueError("Duplicate prompt")
    rows, summary = score(plan, traces)
    original = "Qwen2.5-0.5B"
    label = plan["model_label"]
    summary[label] = summary.pop(original)
    for row in rows:
        if row["method"] == original:
            row["method"] = label
    with (args.folder / "predictions.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (args.folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
