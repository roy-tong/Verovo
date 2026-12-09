# Verovo 1.8.0

Verovo 1.8.0 adds the OVO family telemetry adapter. It imports capability-usage events, result receipts and acceptance records as candidate observations through `verovo telemetry-import --source ovo-capability-usage|ovo-result-receipt|ovo-acceptance-record`.

## What changed

- The adapter keeps Verovo's grain discipline: an event is not an Operation; a span or invocation is not an Attempt; delivery is not buyer acceptance; and unknown cost stays unknown.
- Provider-side evidence is marked explicitly. Result receipts preserve qualification and verification state; acceptance records preserve the human verdict. Neither is financialized automatically.
- The existing full healthcheck suite and the new adapter tests pass. No supplier bill, buyer acceptance or economic value is claimed by this release.

## Boundary

This is provider-side evidence integration, not independent buyer verification. A future buyer-side receipt still needs its own evidence path.
