# Verovo 1.14.0

Verovo 1.14.0 ships the `ovo.execution-usage/1` case import bridge together with cross-source economic event deduplication (`FIX-01`) and five-bucket financial semantics (`FIX-02`).

## Highlights

- **Execution Usage Case Bridge** (`verovo_healthcheck.execution_usage`): imports `ovo.execution-usage/1` resource records into Verovo task-economics cases (`financialized: false`), preserving strict separation between resource telemetry, vendor invoices, product acceptance, and buyer verification.
- **Cross-Source Economic Deduplication (`FIX-01`)** (`verovo_healthcheck.family_economics`, `_family_economics_ledger`): deduplicates shared operation, charge, request, trace/span, and task/run/attempt identifiers across execution usage, telemetry, and task results while recording attribution conflicts explicitly.
- **Five-Bucket Financial Semantics (`FIX-02`)** (`verovo_healthcheck.family_economics`): separates `claimed_spend_usd`, `estimated_spend_usd`, `verified_spend_usd`, `disputed_spend_usd`, and `paid_spend_usd` so unverified cost rows never inflate `verified_spend_usd`.

Verification: full healthcheck and buyer-ledger test suites pass. No vendor bill, buyer acceptance, or external economic value is fabricated.
