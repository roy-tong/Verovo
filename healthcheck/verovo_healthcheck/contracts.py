"""C-01 four-contract projections for Verovo."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Sequence

from . import __version__


def export_c01_bundle(
    *,
    task_id: str,
    period: str = "2026-12",
    status: str = "",
    completed: Sequence[str] = (),
    observations: Sequence[str] = (),
    evidence_refs: Sequence[str] = (),
    evidence_root: str | Path | None = None,
    artifact_path: str | Path | None = None,
    authorization_ref: str = "",
    business_owner_id: str = "buyer-unassigned",
    workspace_id: str = "verovo-workspace",
) -> Dict[str, Dict[str, Any]]:
    """Build Verovo's four C-01 projections using shared ``ovo_acceptance.adapters``.

    Never fabricates ``completed`` status or nonexistent evidence references.
    """
    from ovo_acceptance import adapters

    eff_status, refs, ev_hashes, missing_conds = adapters.normalize_task_status_and_evidence(
        requested_status=status or None,
        evidence_refs=evidence_refs,
        evidence_root=evidence_root,
        authorization_ref=authorization_ref,
        require_authorization=True,
        has_completed_items=bool(completed),
    )
    task_result = {
        "schema": "ovo.task-result/1",
        "task_id": str(task_id or f"verovo:{period}"),
        "product": "verovo",
        "status": eff_status,
        "completed": list(completed) if completed else (
            [f"verovo billing review for period {period}"] if eff_status == "completed" else []
        ),
        "observations": list(observations) or ["charges, delivery and evidence kept separate"],
        "evidence_refs": refs,
        "missing_conditions": missing_conds,
        "next_actions": (
            [{
                "kind": "instruction",
                "description": "provide real billing/close-report files and buyer signoff authorization",
                "requires_user": True,
            }]
            if eff_status != "completed" else []
        ),
        "user_decision_required": eff_status == "needs_decision",
        "resume_ref": f"verovo:period:{period}",
    }
    delegated_task = adapters.delegated_task_record(
        task_id=task_result["task_id"],
        product="verovo",
        goal_type="buyer_verification",
        goal_ref=f"period:{period}",
        workspace_id=workspace_id,
        period=period,
        requested_artifacts=["close_report", "spend_action_list", "proof_bundle"],
        business_owner_id=business_owner_id,
        authorization_ref=authorization_ref,
        state=adapters.delegated_state_for_task_status(eff_status, authorization_ref=authorization_ref),
    )
    result_receipt = adapters.receipt_from_task_result(
        task_result,
        origin_version=__version__,
        subject_id=period,
        source_ref="task-result.json",
        artifact_path=artifact_path,
        evidence_sha256=ev_hashes,
        workspace_id=workspace_id,
    )
    service_capability = adapters.capability_descriptor("verovo")
    return {
        "task_result": task_result,
        "delegated_task": delegated_task,
        "result_receipt": result_receipt,
        "service_capability": service_capability,
    }


def export_c01_from_task_result(
    task_result: Dict[str, Any],
    *,
    period: str = "2026-12",
    authorization_ref: str = "",
    business_owner_id: str = "buyer-unassigned",
    workspace_id: str = "verovo-workspace",
) -> Dict[str, Dict[str, Any]]:
    """Build a verified C-01 bundle from a live Verovo task_result projection."""
    from ovo_acceptance import adapters

    tr = dict(task_result)
    eff_status, refs, ev_hashes, missing_conds = adapters.normalize_task_status_and_evidence(
        requested_status=tr.get("status"),
        evidence_refs=tr.get("evidence_refs") or (),
        authorization_ref=authorization_ref,
        require_authorization=True,
        has_completed_items=bool(tr.get("completed")),
    )
    tr["status"] = eff_status
    tr["evidence_refs"] = refs
    if missing_conds:
        tr["missing_conditions"] = list(tr.get("missing_conditions") or []) + missing_conds
    delegated_task = adapters.delegated_task_record(
        task_id=str(tr.get("task_id") or f"verovo:{period}"),
        product="verovo",
        goal_type="buyer_verification",
        goal_ref=f"period:{period}",
        workspace_id=workspace_id,
        period=period,
        requested_artifacts=["close_report", "spend_action_list", "proof_bundle"],
        business_owner_id=business_owner_id,
        authorization_ref=authorization_ref,
        state=adapters.delegated_state_for_task_status(eff_status, authorization_ref=authorization_ref),
    )
    result_receipt = adapters.receipt_from_task_result(
        tr,
        origin_version=__version__,
        subject_id=period,
        source_ref="task-result.json",
        evidence_sha256=ev_hashes,
        workspace_id=workspace_id,
    )
    return {
        "task_result": tr,
        "delegated_task": delegated_task,
        "result_receipt": result_receipt,
        "service_capability": adapters.capability_descriptor("verovo"),
    }


__all__ = ["export_c01_bundle", "export_c01_from_task_result"]
