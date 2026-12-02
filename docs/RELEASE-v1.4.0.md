# Verovo v1.4.0

## What changed

- Telemetry import now reconciles every input record: accepted, duplicate, invalid and unsupported counts must add up to the raw rows, with JSONL/CSV/nested-OTel locations retained for rejects.
- Request, span, attempt, operation and task identities are associated with explicit source scope and provenance. Missing and ambiguous edges stay open.
- Task costs are projected by task, telemetry grain and currency through the existing canonical task-economics evaluator. Cross-source charge IDs require explicit canonical mapping; unknown or ambiguous charges never become zero.
- README and product pages separate AI spend verification from generic observability dashboards and keep the first engagement at one supplier and one billing period.

## Verification

- Healthcheck and buyer-ledger suites, `verovo selftest`, metric registry validation, all required conformance runners, CLI/MCP parity and isolated wheel checks pass.
- This release is verified on synthetic and authorized historical fixtures. No supplier bill, payment, realized saving or external adoption is claimed.

## Boundaries

- Imported telemetry remains a candidate observation, not ledger promotion or a verified supplier bill.
- Real supplier identity, invoice authenticity, production control coverage and business outcomes require separate evidence.
