# Verovo v1.14.1 — execution-usage import fails closed

Patch release for the Execution Usage Case Bridge. Nothing changes for cases that were already valid.

## Fixed (VER-171)

- Resource quantities must be finite non-negative numbers; NaN and ±Infinity are refused.
- `occurred_at` and `timing.*` must be timezone-aware ISO-8601 stamps; naive stamps are refused instead of guessed into UTC.
- Usage outside the case period is refused (date-only period bounds cover the whole named day), and a record that completes before it starts is refused.
- One `run_id` cannot point to two tasks, products or providers.
- Task windows aggregate earliest start / latest end regardless of input order.
- `build_case_fragment` / `merge_case` re-validate and deduplicate every record by `usage_id`, so an already-built list cannot skip the file-import checks.

Imported quantities remain `financialized: false`; product acceptance stays an open item, never buyer verification.

## Verification

- `cd healthcheck && python3 -m unittest discover -s tests` — 945 tests pass.
- `verovo --version` and wheel metadata both report 1.14.1.
