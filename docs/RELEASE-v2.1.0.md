# Verovo 2.1.0

- `associate` gains an optional full pre-economics Rust kernel: identity chains, direct/protocol disambiguation, objects/edges, charge grouping, cross-source collisions, charge attribution and case assembly. Python remains the default and `task_economics.evaluate` is the single shared economics evaluator.
- Call `associate(batch, mappings, backend="rust")` or set `VEROVO_ASSOCIATE_BACKEND=rust`; `shadow` verifies Rust pre-economics against one Python economics pass without double-counting mocks or side effects.
- Platform `verovo` wheels include `verovo-kernel`, so wheel installs do not need a source checkout to opt into Rust. `VEROVO_KERNEL_BINARY` overrides discovery; missing binaries fall back to Python.
- Conformance: 245 golden and generated vectors plus the full 1,006-test healthcheck suite in shadow mode. End-to-end 200k subprocess performance is not claimed as faster than Python; Rust is offered for cross-environment deployment and optional execution, with Python fallback preserved.
