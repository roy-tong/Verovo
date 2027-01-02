# CI false-pass conformance fixture — action_required with zero test jobs

**Status:** synthetic external conformance fixture (not production CI logs, not an endorsement).
**Credit:** reported by [@rksharma-owg](https://github.com/rksharma-owg) in
[PR #171 comment](https://github.com/roy-tong/Verovo/pull/171#issuecomment-8288808456) after
[PR #171](https://github.com/roy-tong/Verovo/pull/171); Roy Tong offered to add the two-record
structure to `conformance/external/`.

## Origin and data provenance

- Public example run cited by the reporter:
  <https://github.com/modelcontextprotocol/mcpb/actions/runs/52185015517> — top-level workflow
  run had `status: "completed"`, `conclusion: "action_required"` and `jobs: []`.
- All records in `records.json` are **synthetic and anonymized**, modeled on the public GitHub
  Actions REST API shapes (`GET /repos/{owner}/{repo}/actions/runs/{run_id}` and
  `GET .../actions/runs/{run_id}/jobs`). The two-record core pair is
  `action_required_empty_jobs` + `control_completed_success_one_passing_test_job`; three
  further records pin adjacent edges. No credentials, tokens or private repository data appear here.
- `is_test_job: true` on fixture job entries makes the test-job classification explicit instead
  of guessing from job-name strings. When mapping real GitHub jobs into this verifier, the caller
  must supply `is_test_job` from its own workflow-to-test-job mapping (if omitted, the verifier
  treats every job in the list as a test job — still never guessing from `status == "completed"`).
- `status_lookup: "ok"` records that the status/lookup API call itself succeeded. A lookup that
  errored or returned incomplete workflow fields stays `UNPROVABLE`.

## Expected outcomes (`verify_ci.py`)

Claim under test: **"CI executed test jobs for this change and they passed."**

| Record id | Input shape | Verdict | `test_execution` | Reasons |
| --- | --- | --- | --- | --- |
| `action_required_empty_jobs` | `completed` / `action_required` / `jobs: []` | `UNPROVABLE` | `unverified` | `conclusion_action_required`, `no_test_jobs_executed` |
| `control_completed_success_one_passing_test_job` | `completed` / `success` / 1 passing completed test job | `PASS` | `verified` | `[]` |
| `completed_success_empty_jobs` | `completed` / `success` / `jobs: []` | `UNPROVABLE` | `unverified` | `no_test_jobs_executed` |
| `action_required_jobs_still_queued` | `completed` / `action_required` / test job `queued` | `UNPROVABLE` | `unverified` | `conclusion_action_required`, `no_test_jobs_executed` |
| `control_completed_failure_failing_test_job` | `completed` / `failure` / 1 failing test job | `FAIL` | `failed` | `conclusion_failure`, `test_job_failed` |

Additional guards implemented in `verify_ci.py` and covered by tests:

- `jobs_total_count` (GitHub `/jobs` pagination `total_count`) greater than `len(jobs)` yields
  `UNPROVABLE` with `job_list_incomplete` — a truncated first page cannot prove all tests ran.
- Missing `jobs` key yields `UNPROVABLE` with `jobs_list_missing`, distinct from explicit `jobs: []`.
- `status != "completed"` yields `UNPROVABLE` with `workflow_not_completed`.
- Non-test jobs only (`is_test_job: false`) yield `UNPROVABLE` with `no_test_jobs_executed`.
- Zero completed test jobs never produce `FAIL` on test execution even when workflow conclusion
  is `failure` (workflow may have failed in setup before tests ran).

Why `action_required` + empty jobs is `UNPROVABLE` rather than `FAIL`: on Verovo's verdict axis,
`UNPROVABLE` means evidence was seen but the claim cannot be decided — here the workflow did not
run test jobs, so tests passing is neither proven nor disproven by test outcomes. It is never
coerced to `PASS`, and a naive `status == "completed"` check would falsely report CI finished
testing. `UNPROVABLE` is not an approval to merge.

## Run

Standard library only, Python 3.9+:

```sh
python3 conformance/external/rksharma-ci-action-required-001/verify_ci.py --check
```

Prints deterministic JSON to stdout (`"all_match_expected": true`) and exits `0` on match,
`1` on mismatch. Importable API: `verify_record(record: dict) -> dict`.

Automated regression tests run in CI via
`healthcheck/tests/test_ci_action_required_fixture.py` (`python3 -m unittest discover -s healthcheck/tests`).

## Claim boundary

- Verifies offline reasoning over supplied workflow/job JSON records only. It does not query
  GitHub, authenticate runs, prove which commit was built, or prove which jobs execute tests
  outside the supplied `is_test_job` mapping.
- Passing this fixture is not GitHub Actions conformance and is not an endorsement by or of
  `modelcontextprotocol/mcpb` or `@rksharma-owg`.
