## Verovo 1.1.0 — 2026-11-29

Agent economic measurement: **Know what your agents are worth.**

### Added

- `verovo sources` inventories every supported local runtime; `--check` analyzes each runtime separately without merging amounts, sessions or verdicts.
- `verovo evidence-review` projects invoice, contract and attempt evidence into a payable range plus evidence requests.
- `verovo review-queue` compares participation, final-round presence and call-count review priority with preserved ties.
- `verovo control-coverage` separates controlled, uncontrolled, unknown, post-stop and actually avoided spend.
- `verovo experiment-pairs` reports exact McNemar, paired bootstrap, cost/quality differences and proxy-versus-experiment disagreement.
- `verovo decision-utility` compares held-out strategies without production routing.
- `monitor resolution --registry` resolves a unique authorized task mapping or exact approved billing rule into a side-effect-free `auto_fix` reprojection proposal.

### Changed

- `verovo economics` defaults to the business report; `--details` keeps calculation rows, coverage and audit detail.
- README reframed as agent economic measurement with the accountability-gap narrative, keeping every evidence boundary.

### Verification

- 829 healthcheck tests, 71 root tests and the selftest pass. New workflow commands are read-only projections; missing evidence stays a range or `INCONCLUSIVE`, never zero. Production control, real supplier periods, realized savings and external adoption remain unclaimed.
