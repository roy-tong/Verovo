# Verovo v1.5.0

Host-selected optimization review, with an optional adaptive window.

## What changed

- `verovo optimize-loop strategy --dir LOOP --planning '{}'` returns the current review inputs and branches to the host; MCP `optimization_loop_strategy` uses the same implementation.
- The host may return `plan / wait / stop` with phases, alternative, observation and stop conditions. The engine rejects stale basis, unavailable choices and same-phase conflicts.
- A loop contract may declare `adaptive_window: {start, end}`. A changed authorized input inside the window can be reviewed before the ordinary interval.
- A tick records `strategy_decision_id` and rechecks the source hashes and saved decision before review; changed inputs require a new decision.

## Boundary

The loop remains local-only and externally ticked. It does not contact a runtime, apply a rollback, pay a bill, verify a supplier charge or claim a realized saving. A selected review is not a financial, control or delivery conclusion.

## Verification

- 891 healthcheck tests pass.
- No external runtime, supplier bill or buyer acceptance is claimed.
