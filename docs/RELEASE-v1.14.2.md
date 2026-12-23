# Verovo v1.14.2 — order-independent usage and charge identity

Patch release for cross-batch execution usage, allocation input identity and six-product family economics.

## Fixed

- A run cannot change task, product or provider when records are split across batches or imported in reverse order.
- Task and run windows merge by earliest start and latest end across batch boundaries.
- Exact duplicate allocation rows count once; changed content at the same charge identity is rejected; explicit line IDs support separate supplier lines.
- Allocation categories are case-normalized, and Resovo usage is attributed to the sixth OVO product.

## Verification

- `cd healthcheck && python3 -m unittest discover -s tests` — 951 tests pass.
- `cd buyer-ledger && PYTHONPATH=. python3 -m unittest discover -s tests` — 464 tests pass, 1 conditional skip.
- Metric, outcome, delegation and SSE conformance vectors pass.
- Python 3.12 standalone and family wheel installation checks pass; `verovo --version` reports 1.14.2.

Imported resource quantities remain `financialized: false`; product acceptance remains separate from buyer verification.
