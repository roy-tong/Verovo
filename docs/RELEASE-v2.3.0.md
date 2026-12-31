# Verovo 2.3.0

## Highlights

- **7-Platform Binary Wheels on PyPI**: Adds `manylinux_2_28_aarch64` (Linux ARM64 / Graviton / Apple Silicon Linux containers), `musllinux_1_2_x86_64` and `musllinux_1_2_aarch64` (Alpine/musl) prebuilt wheels alongside Linux x86_64, macOS arm64/x86_64 and Windows x86_64. Every platform wheel embeds the native `verovo-kernel` binary (`py3-none-<platform>` tag, compatible with Python 3.9–3.13) and is smoke-tested in its target container/host during build. `release.yml` now publishes platform wheels before the sdist, eliminating the sdist-only fallback window. Pure-Python fallback remains available via `VEROVO_SKIP_RUST_BUILD=1` when building from source.
- **Zero-Payload Redacted Export & Privacy Self-Check**: `verovo check` and `verovo review` support `--redacted` (alias `--zero-payload`) with buyer-local `--redact-salt` HMAC-SHA256 references, stripping raw message text, prompts and local paths and refusing unredacted HTML flags. `verovo inspect-privacy <file>` lets a buyer verify a JSON or bundle is free of local paths, PII, tokens and raw payload fields before sending it to a reviewer.
- **Buyer-Locked Receipt Chain + External TSA Timestamping**: `verovo proof` gains `init-contract`, `lock`, `export --contract-lock`, `seal --expect-lock-sha256` and offline `verify-chain --trusted-key` (Ed25519 buyer contract lock, SHA-256 receipt hash chain and buyer closing seal). Optional `verovo proof tsa-stamp --tsa-url` anchors the signed seal digest with an external RFC 3161 TSA into `receipt-chain.tsr`; offline `verify-chain --require-tsa --tsa-cert-sha256 <hex>` verifies imprint binding, CMS signed attributes, RSA PKCS#1 v1.5 signature and buyer-pinned TSA certificate fingerprint without network access. Chain vectors remain byte-identical across Python, Rust and WASM (gated in CI by live three-way differential testing).
- **Four New Production Bill Importers**: `verovo telemetry` (`PARSERS`) adds OpenAI, Anthropic, Langfuse and AWS Bedrock export formats alongside OTel, LiteLLM, ccusage and OVO family formats, with complete row reconciliation.

## Verification

- 1,000+ healthcheck unit tests pass on Python 3.9–3.13 (3.10/3.12/3.13 covered in CI `python-compat` and 3.9/3.11 required checks); buyer-ledger, conformance, spec and release smoke suites green.
- Platform wheel matrix CI builds and smoke-tests all 7 platform wheels plus pure fallback on every packaging PR before release.
- Shared runtime floor: `ovo-lab>=1.12.0` (includes `receipt_chain` and `rfc3161`).
