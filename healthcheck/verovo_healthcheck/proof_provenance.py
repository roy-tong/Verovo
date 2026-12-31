"""Verovo bridge to buyer contract locks, hash-chained receipts and buyer seals.

Uses `ovo_acceptance.receipt_chain*` when an updated `ovo-lab` checkout or wheel
is present. Kept outside `proof_export.py` so the exporter module stays within
the family file-size ratchet.
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List

from . import __version__

CRITERION = "Canonical 账期产物、来源哈希、四完成轴和重放清单可读取"


def _import_ovo(module_name: str):
    full_name = "ovo_acceptance." + module_name
    try:
        mod = importlib.import_module(full_name)
        if module_name in ("receipt_chain", "receipt_chain_io"):
            return mod
        return mod
    except ImportError:
        pass

    candidates: List[Path] = []
    for env_name in ("OVO_LAB_HOME", "OVO_ACCEPTANCE_HOME"):
        if os.environ.get(env_name):
            candidates.append(Path(os.environ[env_name]).expanduser())
    here = Path(__file__).resolve()
    for parent in here.parents:
        for name in ("ovo-lab", "ovo-acceptance"):
            candidates.append(parent / name)
    for root in candidates:
        if (root / "ovo_acceptance" / (module_name.split(".")[0] + ".py")).is_file() or (
            root / "ovo_acceptance" / module_name
        ).is_dir():
            text = str(root)
            if text not in sys.path:
                sys.path.insert(0, text)
            try:
                return importlib.import_module(full_name)
            except ImportError:
                continue
    raise ValueError(
        "buyer provenance requires an ovo-lab build with receipt_chain support "
        "(set OVO_LAB_HOME to an updated ovo-lab checkout)"
    )


def _mods():
    rc = _import_ovo("receipt_chain")
    rc_io = _import_ovo("receipt_chain_io")
    ed = _import_ovo("ed25519")
    model = _import_ovo("model")
    return rc, rc_io, ed, model


def _seed_from_keyfile(path: str) -> str:
    text = Path(path).expanduser().read_text(encoding="utf-8").strip()
    if len(text) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in text):
        raise ValueError("key file must contain 64 hex characters of an Ed25519 seed")
    return text.lower()


def build_contract_template(bundle_dir: str | Path, *, by: str, at_time: str = "") -> Dict[str, Any]:
    from . import canonical_finance, period_intake, proof_export

    bundle = Path(bundle_dir).resolve()
    manifest = period_intake.load_manifest(bundle)
    sources = proof_export._source_inputs(bundle, manifest)
    result = canonical_finance.run(bundle)
    case_id = str(result["case_id"])
    buyer = manifest.get("buyer") or {}
    return {
        "schema": "ovo.task-contract/1",
        "contract_id": "verovo-%s-proof" % proof_export._safe_id(case_id),
        "version": "1",
        "created_at": at_time or datetime.now(timezone.utc).isoformat(),
        "owner": str(buyer.get("name") or buyer.get("org_id") or "buyer"),
        "product": "verovo",
        "goal": "复核供应商 %s、账户 %s、币种 %s 的一个账期" % (
            manifest.get("vendor"), manifest.get("account_ref"), manifest.get("currency")),
        "inputs": [{"ref": relative, "kind": "period_source"} for relative, _ in sources],
        "deliverables": [{
            "id": "canonical-period-proof",
            "description": "canonical 结果、分层检查和重放清单",
            "acceptance_criteria": [CRITERION],
            "out_of_scope": ["自动付款、退款、争议或法律签章", "把完成轴当业务 PASS", "跨币种、跨账户或未批准规则"],
        }],
        "approved_by": by,
    }


def finalize_export_with_lock(
    temp_dir: Path,
    *,
    contract_lock: Any,
    sources: List[Any],
    classification: str,
) -> Dict[str, Any]:
    rc, rc_io, ed, model = _mods()
    if isinstance(contract_lock, (str, Path)):
        lock = json.loads(Path(contract_lock).read_text(encoding="utf-8"))
    elif isinstance(contract_lock, dict):
        lock = copy.deepcopy(contract_lock)
    else:
        raise ValueError("contract_lock must be a path or JSON object")

    if lock.get("kind") != rc.LOCK_KIND or not isinstance(lock.get("contract"), dict):
        raise ValueError("contract-lock.json must be a self-contained contract-lock-v1 document")
    sig_body = {k: v for k, v in lock.items() if k != "signature"}
    if not ed.verify_hex(str(lock.get("signer_public_key") or ""),
                         rc.canonical_bytes(sig_body), str(lock.get("signature") or "")):
        raise ValueError("contract-lock.json buyer Ed25519 signature is invalid")
    if rc.canonical_sha256(lock["contract"]) != lock.get("contract_sha256"):
        raise ValueError("contract-lock.json contract_sha256 does not match embedded contract")

    contract = copy.deepcopy(lock["contract"])
    model_errors = model.validate_document(contract, "task")
    if model_errors:
        raise ValueError("locked task contract fails ovo.task-contract/1: %s" % model_errors[:2])
    deliverables = contract.get("deliverables") or []
    criteria = deliverables[0].get("acceptance_criteria") or []
    if not deliverables or not criteria:
        raise ValueError("locked task contract needs at least one deliverable with acceptance_criteria")
    deliverable_id = str(deliverables[0]["id"])
    first_criterion = str(criteria[0])
    contract_id = str(contract["contract_id"])

    from . import proof_export as _pe

    bundle_path = temp_dir / "bundle.json"
    bundle_doc = json.loads(bundle_path.read_text(encoding="utf-8"))
    bundle_doc["task_contract"] = contract
    bundle_doc["execution_trace"]["contract_id"] = contract_id
    bundle_doc["evidence_ledger"]["contract_id"] = contract_id
    for step in bundle_doc["execution_trace"].get("steps") or []:
        if isinstance(step, dict) and "contract_id" in step:
            step["contract_id"] = contract_id
    for acc in bundle_doc.get("acceptances") or []:
        if isinstance(acc, dict):
            acc["contract_id"] = contract_id
            acc["deliverable_id"] = deliverable_id
            acc["criterion"] = first_criterion
    _pe._write_json(bundle_path, bundle_doc)
    _pe._write_json(temp_dir / "contract.json", contract)
    with (temp_dir / "trace.jsonl").open("w", encoding="utf-8") as handle:
        for step in bundle_doc["execution_trace"]["steps"]:
            handle.write(json.dumps(step, ensure_ascii=False) + "\n")

    for rel_name in ("checks.json", "proof.json", "replay/manifest.json"):
        target = temp_dir / rel_name
        doc = json.loads(target.read_text(encoding="utf-8"))
        doc["contract_id"] = contract_id
        _pe._write_json(target, doc)

    generated_at = str(bundle_doc["execution_trace"].get("started_at") or datetime.now(timezone.utc).isoformat())
    payloads = []
    for relative, path in sources:
        parts = [part for part in PurePosixPath(str(relative)).parts if part not in ("", ".")]
        if any(part == ".." for part in parts):
            raise ValueError("unsafe period source relative path")
        bundled_rel = "inputs/" + "/".join(parts)
        raw_bytes = Path(path).read_bytes()
        payloads.append({
            "kind": "source_bill",
            "ref_id": bundled_rel,
            "payload_path": bundled_rel,
            "bytes": raw_bytes,
            "recorded_at": generated_at,
            "outcome": "observed",
        })

    chain = rc_io.attach_provenance_to_directory(
        temp_dir, lock=lock, payloads=payloads, classification=classification
    )
    return {
        "lock_sha256": rc.canonical_sha256(lock),
        "signer_public_key": lock["signer_public_key"],
        "receipt_count": len(chain["receipts"]),
        "sealed": False,
        "next_step": "buyer runs: verovo proof seal <proof_dir> --key buyer.key",
    }


def handle_proof_action(args: Any) -> int:
    from . import proof_export as _pe

    try:
        action = args.proof_action
        if action == "init-contract":
            doc = build_contract_template(args.bundle, by=args.by, at_time=getattr(args, "at", "") or "")
            out = Path(args.out)
            with out.open("x", encoding="utf-8") as handle:
                json.dump(doc, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            print(json.dumps({"status": "contract_template_written", "out": str(out), "contract_id": doc["contract_id"]},
                             ensure_ascii=False, indent=2))
            return 0

        if action == "lock":
            rc, _, ed, _ = _mods()
            contract = json.loads(Path(args.contract).read_text(encoding="utf-8"))
            seed_hex = _seed_from_keyfile(args.key)
            terms = json.loads(args.terms) if getattr(args, "terms", None) else None
            lock = rc.create_contract_lock(
                contract, seed_hex=seed_hex, locked_by=args.by,
                locked_at=getattr(args, "locked_at", "") or datetime.now(timezone.utc).isoformat(),
                valid_until=getattr(args, "valid_until", "") or "", terms=terms,
            )
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({
                "status": "locked", "out": str(out),
                "contract_sha256": lock["contract_sha256"],
                "lock_sha256": rc.canonical_sha256(lock),
                "signer_public_key": lock["signer_public_key"],
            }, ensure_ascii=False, indent=2))
            return 0

        if action == "seal":
            _, rc_io, _, _ = _mods()
            seed_hex = _seed_from_keyfile(args.key)
            result = rc_io.seal_proof_directory(
                args.proof_dir, seed_hex=seed_hex,
                lock_bytes_expected_sha=getattr(args, "expect_lock_sha256", None) or None,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["chain_authentic"] else 1

        if action == "tsa-stamp":
            rfc = _import_ovo("rfc3161")
            result = rfc.stamp_sealed_chain_dir(
                args.proof_dir,
                tsa_url=args.tsa_url,
                timeout=float(getattr(args, "timeout", 30.0) or 30.0),
                force=bool(getattr(args, "force", False)),
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if action == "verify-chain":
            proof_mod = _import_ovo("proof")
            result = proof_mod.validate_proof_bundle(
                Path(args.proof_dir), trusted_keys=getattr(args, "trusted_key", None) or None
            )
            rfc = _import_ovo("rfc3161")
            tsa_pins = getattr(args, "tsa_cert_sha256", None) or None
            tsa_report = rfc.verify_sealed_chain_tsa(
                args.proof_dir,
                required=bool(getattr(args, "require_tsa", False) or tsa_pins),
                cert_sha256_pins=tsa_pins,
            )
            print(json.dumps({
                "contract_validation": result["contract_validation"],
                "status": result["status"],
                "ok": result["ok"] and tsa_report["ok"],
                "business_verdict": result.get("business_verdict"),
                "tsa": tsa_report,
            }, ensure_ascii=False, indent=2))
            return 0 if (result["contract_validation"]["status"] == "PASS" and tsa_report["ok"]) else 1

        if action == "export" and getattr(args, "contract_lock", None):
            result = _pe.export_proof(
                args.bundle, args.out, by=args.by or "",
                classification=args.classification, contract_lock=args.contract_lock,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
    except (ValueError, OSError, json.JSONDecodeError, _pe.ProofExportError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 2
