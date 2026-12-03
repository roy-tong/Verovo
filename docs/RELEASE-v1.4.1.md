# Verovo v1.4.1

## What changed

- A canonical charge shared across tasks or telemetry grains is no longer assigned to whichever task appears first. Without an explicit attribution it stays in the unallocated pool; reversing the input produces identical task costs and an identical pool.
- Explicit `charge_attributions` can bind a canonical charge or `source + charge_id` to one task, optionally with a grain. It applies only when exactly one partition matches.
- Vendor billing rules now have a structural conflict test for duplicate aliases, undeclared required columns, price/currency mismatch and duplicate vendor names.

## Verification

- Healthcheck and buyer-ledger suites pass, including permutation and idempotency regressions for shared charges.
- This release is verified on synthetic and authorized historical fixtures. No supplier bill, payment, realized saving or external adoption is claimed.

## Boundaries

- Imported telemetry remains candidate observation, not ledger promotion or a verified supplier bill.
- Real supplier identity, invoice authenticity and business outcomes require separate evidence.
