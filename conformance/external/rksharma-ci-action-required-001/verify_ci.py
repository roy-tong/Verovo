#!/usr/bin/env python3
"""CI test-execution evidence verifier for rksharma-ci-action-required-001.

Python standard library only. Decides the claim "CI executed test jobs and
they passed", using repo verdict vocabulary PASS / FAIL / UNPROVABLE:

- PASS (test_execution="verified"): status lookup ok, workflow status
  "completed", workflow conclusion "success", at least one completed test
  job, every returned test job completed successfully, and the returned job
  list is complete (jobs_total_count, when present, equals len(jobs)).
- FAIL (test_execution="failed"): at least one completed test job has
  conclusion failure/timed_out, the job list is complete and the status
  lookup succeeded. A failed workflow conclusion alone with zero completed
  test jobs is not evidence of a test failure.
- UNPROVABLE (test_execution="unverified"): missing status lookup success,
  workflow not completed, conclusion != "success" without a demonstrated
  failing test job (e.g. action_required, neutral, skipped, cancelled, null),
  zero completed test jobs (under any conclusion, including "success" and
  "failure"), or incomplete job pagination. Never guessed into PASS or FAIL.

Usage:
  python3 verify_ci.py            # verify fixture records against expected.json
  python3 verify_ci.py --check    # same, non-zero exit on any mismatch
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent

FAILURE_CONCLUSIONS = ("failure", "timed_out")


def verify_record(record: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(record, dict):
        raise TypeError("record must be a JSON object")

    lookup = record.get("status_lookup")
    status = record.get("status")
    conclusion = record.get("conclusion")
    jobs = record.get("jobs")
    jobs_total_count = record.get("jobs_total_count")

    jobs_present = isinstance(jobs, list)
    job_list = jobs if jobs_present else []
    test_jobs = [j for j in job_list
                 if isinstance(j, dict) and j.get("is_test_job", True)]
    completed_test_jobs = [j for j in test_jobs if j.get("status") == "completed"]
    succeeded_test_jobs = [j for j in completed_test_jobs
                           if j.get("conclusion") == "success"]
    failed_test_jobs = [j for j in completed_test_jobs
                        if j.get("conclusion") in FAILURE_CONCLUSIONS]

    pagination_incomplete = (
        jobs_total_count is not None
        and (not isinstance(jobs_total_count, int)
             or isinstance(jobs_total_count, bool)
             or jobs_total_count != len(job_list))
    )

    reasons: List[str] = []
    if lookup != "ok":
        reasons.append("status_lookup_failed")
    if status != "completed":
        reasons.append("workflow_not_completed")
    if not jobs_present:
        reasons.append("jobs_list_missing")
    if pagination_incomplete:
        reasons.append("job_list_incomplete")

    workflow_finished_ok = lookup == "ok" and status == "completed"
    if workflow_finished_ok and conclusion != "success":
        reasons.append("conclusion_%s" % (conclusion if conclusion else "missing"))
    if jobs_present and not pagination_incomplete and not completed_test_jobs:
        reasons.append("no_test_jobs_executed")
    if failed_test_jobs and "test_job_failed" not in reasons:
        reasons.append("test_job_failed")

    result_base = {
        "record_id": record.get("id"),
        "status_lookup": lookup,
        "workflow_status": status,
        "workflow_conclusion": conclusion,
        "jobs_returned": len(job_list) if jobs_present else None,
        "test_jobs_total": len(test_jobs) if jobs_present else None,
        "test_jobs_completed": len(completed_test_jobs) if jobs_present else None,
        "test_jobs_succeeded": len(succeeded_test_jobs) if jobs_present else None,
    }

    if reasons and any(r in reasons for r in (
            "status_lookup_failed", "workflow_not_completed", "jobs_list_missing",
            "job_list_incomplete")):
        verdict, test_execution = "UNPROVABLE", "unverified"
    elif (conclusion == "success"
          and completed_test_jobs
          and len(completed_test_jobs) == len(test_jobs)
          and len(succeeded_test_jobs) == len(test_jobs)
          and not failed_test_jobs):
        verdict, test_execution = "PASS", "verified"
        reasons = []
    elif failed_test_jobs:
        verdict, test_execution = "FAIL", "failed"
    else:
        verdict, test_execution = "UNPROVABLE", "unverified"

    return {
        **result_base,
        "verdict": verdict,
        "test_execution": test_execution,
        "reasons": reasons,
    }


def load_fixture():
    doc = json.loads((HERE / "records.json").read_text(encoding="utf-8"))
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    return doc["records"], expected["expected"]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    records, expected = load_fixture()
    results = [verify_record(r) for r in records]
    mismatches = []
    for result in results:
        want = expected.get(result["record_id"])
        if want is None or result != want:
            mismatches.append({"record_id": result["record_id"], "expected": want, "actual": result})

    output = {
        "fixture": "rksharma-ci-action-required-001",
        "synthetic": True,
        "all_match_expected": not mismatches,
        "results": results,
        "mismatches": mismatches,
    }
    sys.stdout.write(json.dumps(output, indent=2, sort_keys=True) + "\n")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
