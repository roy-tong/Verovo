`associate-pre-economics` ports full identity/graph projection and charge reconciliation; Python's shared `task_economics.evaluate` evaluates each emitted case. `associate()` default remains Python, while `backend="rust"` opts into this kernel and `shadow` compares pre-economics without double evaluation.

# Conformance scope and divergences

`vectors.jsonl` records Python `_identity_chain_python` outputs for 130 deterministic cases.
Rust replays canonical JSON for every vector in `cargo test`. The original 130 vectors cover the pure identity-chain subkernel. `associate-vectors.json` separately covers 245 full pre-economics cases. Economics evaluation itself is shared Python, not claimed as a separate Rust evaluator.

Invalid container shapes return structured Rust `KERNEL_ERROR` JSON and exit code 1; Python
raises `ValueError` for malformed mapping arrays. Business verdict semantics are not applicable
to this pure chain projection.
