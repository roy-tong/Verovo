# Verovo v1.12.0 — 2026-12-12

## Added

- Top-level telemetry identity fields (`source_record_id`, `trace_id`, `span_id`, `request_id`, `attempt_id`, `economic_operation_id`, `task_id`, `run_id`) and explicit `run_id` retention.
- C-01 contract builders for buyer tasks.

## Changed

- Buyer-ledger ownership tests cover real wheel installs, upgrades and bidirectional uninstall against the unified distribution.

## Verification

- 918 healthcheck tests and 452 buyer-ledger tests pass.
- Boundary: candidate telemetry is not a verified bill; economic operations require explicit identity.
