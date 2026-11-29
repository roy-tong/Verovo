## Verovo 1.1.1 — 2026-11-29

Stability release for the economic measurement workflows.

### Fixed

- Pack, proof export and policy projections guard unknown states instead of collapsing to `PASS`; a registry guard test covers the pack path.
- `case` resolves the acceptance home by walking up from the script, so a checkout inside the OVO family works without an environment variable.
- The Growovo handoff now consumes the family contract `ovo.verovo-handoff/1`.

### Verification

- 844 healthcheck tests, 445 buyer-ledger tests and the selftest pass. Production control, real supplier periods, realized savings and external adoption remain unclaimed.
