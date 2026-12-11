# Verovo 1.10.0

Verovo 1.10.0 makes `buyer-ledger` a first-class installable package (`verovo-buyer-ledger` / `verovo-ledger`) and unifies the root `verovo` wheel so `pipx install verovo==1.10.0` exposes both the offline healthcheck/economics workflows and the buyer-ledger verification commands (`verovo ledger`, `verovo close`, `verovo bill-candidate`, `verovo reproduce`, `verovo contract`, `verovo-ledger`).

Key changes:
- Self-contained `buyer_ledger/data/` resources (`tools.json`, `delivery-contract.json`, `ocr_image.swift`) via `buyer_ledger/resources.py`
- Independent `buyer-ledger/pyproject.toml` (`verovo-buyer-ledger`) and unified root `pyproject.toml` (`verovo`) excluding `benchmark/` and `lab/`
- Zero-network `verovo_healthcheck/ledger_bridge.py` preserving `TestNoNetworkCode`
- Shared `ovo_runtime.browser` download-only bill sessions and deduplicated Lab/proof/SEO primitives

Verification: `healthcheck` 914 tests pass (4 skipped), `buyer-ledger` 450 tests pass, isolated wheel smoke checks pass for both `verovo` and `verovo-buyer-ledger`. No supplier bill, buyer acceptance, or external economic value is claimed.
