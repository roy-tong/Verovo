# Verovo v1.11.0 — 2026-12-12

## Added

- Telemetry observations separate `source_record_id`, `trace_id`, `span_id`, `request_id`, `attempt_id`, `economic_operation_id`, `task_id` and `run_id`; ccusage day identity is account+model+date.
- `verovo-buyer-ledger` is a thin compatibility distribution; the unified `verovo` wheel owns `buyer_ledger` and `verovo-ledger`.

## Changed

- Requires `ovo-lab>=1.0.0`; shared runtime and install checks are aligned with the 1.0 family release.

## Verification

- 918 healthcheck tests and 452 buyer-ledger tests pass.
- Boundary: candidate telemetry is not a verified bill; missing evidence stays UNPROVABLE, and economic operations require an explicit identity.
