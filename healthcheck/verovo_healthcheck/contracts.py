"""C-01 four-contract projections for Verovo."""
from __future__ import annotations

from typing import Any, Dict, Sequence

from . import __version__


def export_c01_bundle(
    *,
    task_id: str,
    period: str = "2026-12",
    status: str = "completed",
    completed: Sequence[str] = (),
    observations: Sequence[str] = (),
    evidence_refs: Sequence[str] = (),
    authorization_ref: str = "",
    business_owner_id: str = "buyer-unassigned",
    workspace_id: str = "verovo-workspace",
) -> Dict[str, Dict[str, Any]]:
    """Build Verovo's four C-01 projections using shared ``ovo_acceptance.adapters``."""
    from ovo_acceptance import adapters

    task_result = {
        "schema": "ovo.task-result/1",
        "task_id": str(task_id or f"verovo:{period}"),
        "product": "verovo",
        "status": str(status or "completed"),
        "completed": list(completed) or [f"verovo billing review for period {period}"],
        "observations": list(observations) or ["charges, delivery and evidence kept separate"],
        "evidence_refs": list(evidence_refs) or [f"periods/{period}/close-report.json"],
        "missing_conditions": [],
        "next_actions": [],
        "user_decision_required": False,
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
        state="delivered" if status == "completed" else "running",
    )
    result_receipt = adapters.receipt_from_task_result(
        task_result,
        origin_version=__version__,
        subject_id=period,
        source_ref=f"periods/{period}/task-result.json",
        workspace_id=workspace_id,
    )
    service_capability = adapters.capability_descriptor("verovo")
    return {
        "task_result": task_result,
        "delegated_task": delegated_task,
        "result_receipt": result_receipt,
        "service_capability": service_capability,
    }


__all__ = ["export_c01_bundle"]
