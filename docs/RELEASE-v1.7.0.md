# Verovo 1.7.0

Verovo 1.7.0 extends the family telemetry import with structured human effort.

- `ovo.task-result/1` may carry `human_effort_minutes` with supervision, confirmation, rework and acceptance minutes. The importer validates all four phases and keeps them separate.
- Missing or malformed phases are rejected instead of becoming zero. Costs and buyer acceptance keep their existing unknown/unverified boundaries.
- No supplier bill, verified charge, customer acceptance or realized saving is claimed by this release.

Tests: `python3 -m unittest discover -s tests` in `healthcheck/` (894 tests, 4 skipped).
