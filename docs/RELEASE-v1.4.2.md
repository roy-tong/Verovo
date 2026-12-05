# Verovo v1.4.2

## What changed

- Native case discovery now accepts both the current `ovo-lab/` directory and legacy `ovo-acceptance/` checkouts, preferring the current name.
- The real shared-runtime regression runs against `ovo-lab/` instead of skipping after the family directory rename.
- Removed a duplicate console icon helper and corrected current family-document references. Financial, control, delivery and value semantics are unchanged.

## Verification

- 890 healthcheck tests and 446 buyer-ledger tests pass, including the real shared case-runtime entry.
- Selftest, metric-registry and conformance checks pass.

## Boundaries

- This is a compatibility and test-integrity release. No supplier bill, payment, realized saving or external adoption is claimed.
- Imported telemetry remains candidate observation, not ledger promotion or a verified supplier bill.
