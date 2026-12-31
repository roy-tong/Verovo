External conformance fixture: bitpont-001
Attribution: Synthetic example contributed by Bitpont, a LiMiT product
Source: https://github.com/roy-tong/Verovo/issues/6#issuecomment-8106279946
Lookup documentation: https://www.bitpont.com/developers/mcp-endpoints/tokens/
Claim boundary: synthetic test vector only (simulated timestamps 2026-01-01T00:00:00Z..00:00:19Z); no production traffic.

Files:
  - bitpont-001.events.jsonl   (20 canonical verovo-0.4 observations)
  - bitpont-001.expected.json  (machine-checked assertions & unprovable boundaries)
  - MAPPING.md                 (mapping note & decision under test)
  - manifest.json              (SHA-256 digests and byte lengths)

Reproduce locally from repository root:
  python3 schemas/validate_jsonl.py conformance/external/bitpont-001/bitpont-001.events.jsonl
  python3 conformance/runners/run_external_fixture_bitpont.py
