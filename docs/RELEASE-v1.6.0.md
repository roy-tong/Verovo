# Verovo 1.6.0


### Added

- `verovo telemetry-import` accepts OVO evaluation runs and structured task results, deduplicates snapshots, and preserves unknown costs.
- Evaluation labor includes supervision, confirmation, rework and acceptance. The importer checks the component total.

### Changed

- Producer-reported cost stays outside verified accounting partitions. Billing intake preserves the absence of an actual outcome status.

### Verification

- Local healthcheck regression and a cross-product evaluation-to-telemetry import were exercised. Verified supplier charges and buyer outcomes require their underlying records.
