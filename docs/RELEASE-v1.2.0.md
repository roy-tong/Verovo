## Verovo 1.2.0 — 2026-12-01

Telemetry ingestion and reproducible release statistics for the economic measurement workflows.

### Added

- **Telemetry adapter.** `telemetry_adapter.py` normalizes OTel GenAI spans, LiteLLM usage rows and ccusage rows into `verovo.telemetry-observation/1` candidates. Missing cost or currency stays unknown, and no observation becomes a verified supplier bill.
- **Release group statistics.** `benchmark/verovobench_r/release_group_statistics.py` recomputes the 1.2 release statistics from unpacked evidence using only the standard library.

### Changed

- Install pins follow the release: README, README.zh-CN and `llms.txt` are synchronized to the shipped version.

### Verification

- 848 healthcheck tests, 446 buyer-ledger tests and the selftest pass. Production control, real supplier periods, realized savings and external adoption remain unclaimed.
