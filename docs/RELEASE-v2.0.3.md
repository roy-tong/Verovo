# Verovo v2.0.3 — optional shadow identity-chain kernel and bounded module splits

Patch release on top of Verovo 2.0.2. Default runtime stays Python; buyer-first boundaries unchanged.

## Added

- **Optional identity-chain subkernel (`kernel-rs`)**: deterministic Request/Span → Attempt → Operation → Task projection with 130 conformance vectors, exposed via `telemetry_identity.project_identity_chains(..., backend=...)` and `identity_chain_kernel.run_identity_chains`. Default backend is `python`; missing bridge or binary returns explicit `FALLBACK` (`BRIDGE_UNAVAILABLE` / `BINARY_MISSING`). `shadow` mode compares runs without changing returned results.

## Changed

- Decomposed `healthcheck/cli.py`, `checks.py`, `settle.py` and `close_report.py` into `cli_commands`, `checks_parts`, `settle_parts`, `close_report_parts` packages with public facades preserved; included in root and legacy `healthcheck` wheel package lists so installed wheels work on all commands.

## Gate G2 boundary (2026-12-25)

- Local Gate G2 verdict kept **Python as production default**: end-to-end subprocess + JSON overhead did not meet the ≥3× speedup bar at tested sizes. Rust subkernel remains opt-in for `shadow`/`rust` evaluation and future in-process runtimes, not advertised as replacing Python `associate`.

## Verification

- Healthcheck, buyer-ledger, root vector suites and `kernel-rs` workflow pass; `test_kernel_backend` passes (Rust-binary tests skip cleanly when binary not built); `verovo` and `verovo-buyer-ledger` wheel metadata both `2.0.3` and `verovo --version` reports `2.0.3`.
