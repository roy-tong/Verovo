# Verovo 1.13.0

Verovo 1.13.0 adds OVO-wide family task economics (`VER-01`) and billing-period cycle reuse (`VER-02`).

## Highlights

- **VER-01 Family Task Economics** (`verovo_healthcheck.family_economics`, `verovo_telemetry`): aggregates task execution, retry waste, human effort minutes, and acceptance across Askovo, Growovo, Verovo, Folovo, and Vidovo while strictly separating non-financialized telemetry (`financialized=False`) from verified vendor invoices. Expands MCP `verovo_telemetry_import` to all 9 sources and supports single-object JSON files.
- **VER-02 Billing Period Carry-Forward & Period Compare** (`buyer_ledger.cycle_reuse`): carries forward confirmed column mappings, vendor contracts, and allocation rules into Cycle 2 with automatic invalidation of expired effective-date windows or changed rate-card hashes, plus `PeriodCase`-level period comparison and 5 explicitly labeled presets (`live_bill_validated=0`).

Verification: 937 healthcheck tests and 460 buyer-ledger tests pass. No vendor bill, buyer acceptance, or external economic value is fabricated.
