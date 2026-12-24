#!/usr/bin/env python3
"""Freeze the published FiQA ALL-arm replay into self-contained Verovo test fixtures."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "healthcheck"))

from verovo_healthcheck import tool_metrics

EXPECTED_REPLICATION_SHA256 = "383f8574b2c7ee361cfcf641ffb3136ba13d3d36330216b996da3eb60165516f"
EXPECTED = {
    "first_page_hits": 42,
    "all_candidates_hits": 49,
    "retained_top5_hits": 41,
    "added_hits": 4,
    "merge_displaced_hits": 5,
    "slot_1_selection_rate": "141/144",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--qrels", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(parents=True)
    records, relevant, provenance = tool_metrics.load_fiqa_archive(
        args.archive, args.qrels, expected_replication_sha256=EXPECTED_REPLICATION_SHA256)
    selected = [row for row in records if row.get("arm") == "ALL"]
    selected_ids = {row["task_id"] for row in selected}
    result = tool_metrics.fiqa_funnel(selected, relevant, provenance=provenance)
    actual = {
        "first_page_hits": result["first_page_hits"],
        "all_candidates_hits": result["all_candidates_hits"],
        "retained_top5_hits": result["retained_top5_hits"],
        "added_hits": result["added_hits"],
        "merge_displaced_hits": result["merge_displaced_hits"],
        "slot_1_selection_rate": result["slot_1_selection_rate"]["display"],
    }
    if actual != EXPECTED or len(selected) != 144:
        raise ValueError("frozen FiQA source did not reproduce expected metrics: %s" % actual)

    decisions_path = out / "fiqa-all-decisions.jsonl"
    qrels_path = out / "fiqa-qrels-all.tsv"
    manifest_path = out / "fiqa-source-manifest.json"
    decisions_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in selected),
        encoding="utf-8")
    qrels_lines = ["query-id\tcorpus-id\tscore"]
    for task_id in sorted(selected_ids, key=int):
        for corpus_id in sorted(relevant.get(task_id) or [], key=int):
            qrels_lines.append("%s\t%s\t1" % (task_id, corpus_id))
    qrels_path.write_text("\n".join(qrels_lines) + "\n", encoding="utf-8")
    manifest = {
        "schema": "verovo.fiqa-frozen-source-manifest/1",
        "dataset": "BEIR FiQA test split with frozen local replay (arm=ALL)",
        "source_files": provenance,
        "task_count": len(selected),
        "expected": EXPECTED,
        "fixture_sha256": {
            decisions_path.name: sha256(decisions_path),
            qrels_path.name: sha256(qrels_path),
        },
        "boundary": "Observed frozen research replay; it is not a live buyer period and does not establish buyer acceptance.",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "expected": EXPECTED, "task_count": len(selected)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
