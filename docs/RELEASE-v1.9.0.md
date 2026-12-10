# Verovo 1.9.0

Verovo 1.9.0 strengthens the OVO telemetry candidate adapter. Capability events now carry a deterministic attempt identity derived from product, trace, span and invocation, so a started/completed pair can be paired without inventing an Operation.

Duration, retry count, fallback code and error code are preserved. Unknown cost stays unknown, provider-side evidence stays non-financialized, and unverified buyer acceptance stays unverified.

Verification: adapter and telemetry suites pass (27 tests). No supplier bill, buyer acceptance or economic value is claimed by this release.
