# Conformance scope and divergences

`vectors.jsonl` records Python `_identity_chain_python` outputs for 130 deterministic cases.
Rust replays canonical JSON for every vector in `cargo test`. This is the pure identity-chain
subkernel only: full `telemetry_identity.associate()` economics, Decimal fee allocation and
charge reconciliation remain Python and are not claimed as ported.

Invalid container shapes return structured Rust `KERNEL_ERROR` JSON and exit code 1; Python
raises `ValueError` for malformed mapping arrays. Business verdict semantics are not applicable
to this pure chain projection.
