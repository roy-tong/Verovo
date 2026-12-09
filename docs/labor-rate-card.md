# Labor rate card and fully loaded cost

`verovo_healthcheck.labor_cost` prices recorded human effort without inventing a rate.

## Rate card

```json
{
  "schema": "verovo.labor-rate-card/1",
  "currency": "USD",
  "effective_date": "2026-10-01",
  "roles": {
    "engineer": {
      "hourly_rate": "100",
      "overhead_rate": "0.20",
      "effective_date": "2026-10-01",
      "allocation_rule": "direct",
      "source": "finance:rate-card-v1"
    }
  }
}
```

Every role needs a non-negative hourly rate, an effective date, a source and an allocation rule. Overhead is a rate applied to the base labor cost.

## Formula

```text
LaborCost        = minutes / 60 × hourly_rate × (1 + overhead_rate)
FullyLoadedCost  = agent_cost + LaborCost
```

`fully_loaded_cost()` returns `UNKNOWN` when the role, rate, effective date, currency or effort phases are missing. It never substitutes zero.

## Task economics

A task-economics case may include `labor_rate_card` and, per task, `human_effort_minutes` plus `labor_role`. The result adds:

- `labor.status` — `priced`, `unknown` or `not_recorded`
- `totals.human_labor_cost`
- `totals.fully_loaded_cost_with_labor`
- `labor.tasks[]` — hours, base cost, overhead, rate source and allocation rule

`totals.fully_loaded_cost` keeps the agent/allocated subtotal for compatibility. Use `fully_loaded_cost_with_labor` when human effort is in scope and priced. A missing rate leaves `fully_loaded_cost_with_labor` null; it is not an agent-only number relabeled as fully loaded.
