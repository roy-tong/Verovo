# Verovo v1.3.1

## What changed

- Read real OTel ResourceSpans, LiteLLM JSONL and ccusage daily/session exports through `verovo telemetry-import`.
- Preserve source version, grain, source hash and external identities.
- Keep zero cost distinct from unknown cost; reject non-finite/negative amounts and fractional/negative tokens.
- Separate observation and ingestion times, never substitute trace ID for a missing span ID, and fail closed on mixed grains or duplicate identities.
- v1.3.1 adds the required release notes and supersedes the failed v1.3.0 release workflow without moving its public tag.

## Verification

- 856 healthcheck tests pass, plus selftest, metric validation and all required conformance runners.
- wheel/sdist build, twine checks and isolated installation pass.
- Real local Codex and Claude sources were inspected read-only. Incomplete token snapshots remain UNPROVABLE and are not used as supplier charges.

## Boundaries

- Imported telemetry remains candidate observations, not ledger promotion, verified supplier bills or proof of business outcomes.
- No raw local logs, local paths, credentials or private session content are uploaded with this release.
