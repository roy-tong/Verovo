"""Control coverage and post-stop spend projection.

Combines a local control-path inventory with an optional control-receipt
verification. Detection, warning, effective stop and actually avoided spend stay
separate. A known bypass or positive post-stop charge is FAIL; unknown coverage is
UNPROVABLE, never PASS.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import money

SCHEMA = "verovo.control-coverage/1"
COVERAGE = ("controlled", "uncontrolled", "unknown")


class ControlCoverageError(ValueError):
    pass


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ControlCoverageError("%s must be a non-empty string" % field)
    return value.strip()


def _decimal(value: Any, field: str) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = money.parse_exact(value, field=field)
    except money.MoneyError as exc:
        raise ControlCoverageError(str(exc)) from exc
    if number < 0:
        raise ControlCoverageError("%s must not be negative" % field)
    return number


def load_case(path) -> Dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ControlCoverageError("cannot read control coverage case: %s" % exc) from exc
    if not isinstance(document, dict):
        raise ControlCoverageError("control coverage case must be an object")
    return document


def evaluate(case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != SCHEMA:
        raise ControlCoverageError("case schema must be %s" % SCHEMA)
    paths = case.get("paths")
    if not isinstance(paths, list) or not paths:
        raise ControlCoverageError("paths must be a non-empty array")
    seen = set()
    normalized = []
    for index, item in enumerate(paths):
        if not isinstance(item, dict):
            raise ControlCoverageError("paths[%d] must be an object" % index)
        path_id = _text(item.get("path_id"), "paths[%d].path_id" % index)
        if path_id in seen:
            raise ControlCoverageError("duplicate path_id: %s" % path_id)
        seen.add(path_id)
        coverage = item.get("coverage")
        if coverage not in COVERAGE:
            raise ControlCoverageError("paths[%d].coverage must be controlled, uncontrolled or unknown" % index)
        normalized.append({
            "path_id": path_id,
            "account": str(item.get("account") or ""),
            "runtime": str(item.get("runtime") or ""),
            "execution_point": str(item.get("execution_point") or ""),
            "coverage": coverage,
            "bypass": bool(item.get("bypass")),
            "evidence_ref": str(item.get("evidence_ref") or ""),
        })

    counts = {value: sum(1 for item in normalized if item["coverage"] == value) for value in COVERAGE}
    total = len(normalized)
    gaps = [
        item for item in normalized
        if item["coverage"] != "controlled" or item["bypass"]
    ]
    reasons: List[str] = []
    if any(item["coverage"] == "uncontrolled" or item["bypass"] for item in normalized):
        reasons.append("CONTROL_PATH_UNCONTROLLED")
    if counts["unknown"]:
        reasons.append("CONTROL_PATH_UNKNOWN")
    if not gaps:
        reasons.append("ALL_OBSERVED_PATHS_CONTROLLED")

    receipt = case.get("control_receipt") if isinstance(case.get("control_receipt"), dict) else None
    readback_ok = False
    if receipt is None:
        reasons.append("CONTROL_RECEIPT_MISSING")
    else:
        readback = receipt.get("readback") if isinstance(receipt.get("readback"), dict) else {}
        readback_ok = (receipt.get("status") == "PASS"
                       and readback.get("status") == "stopped"
                       and bool(readback.get("source_ref")))
        if not readback_ok:
            reasons.append("STOP_READBACK_NOT_CONFIRMED")

    spend = case.get("subsequent_spend") if isinstance(case.get("subsequent_spend"), dict) else {}
    amount = _decimal(spend.get("amount"), "subsequent_spend.amount")
    currency = str(spend.get("currency") or "").upper()
    complete = spend.get("complete") is True and bool(spend.get("source_ref"))
    if not complete:
        reasons.append("SUBSEQUENT_SPEND_COVERAGE_INCOMPLETE")
    if amount is not None and amount > 0:
        reasons.append("POST_STOP_SPEND_DETECTED")

    if "CONTROL_PATH_UNCONTROLLED" in reasons or "POST_STOP_SPEND_DETECTED" in reasons:
        status = "FAIL"
    elif (counts["unknown"] or not readback_ok or not complete or amount is None):
        status = "UNPROVABLE"
    else:
        status = "PASS"
        reasons.append("NO_POST_STOP_SPEND_IN_COMPLETE_WINDOW")

    return {
        "schema": SCHEMA,
        "scope": case.get("scope") if isinstance(case.get("scope"), dict) else {},
        "status": status,
        "reason_codes": reasons,
        "coverage": {
            "paths": total,
            "controlled": counts["controlled"],
            "uncontrolled": counts["uncontrolled"],
            "unknown": counts["unknown"],
            "controlled_share": round(counts["controlled"] / total, 4) if total else None,
            "gaps": gaps,
        },
        "control_effectiveness": {
            "receipt_verified": readback_ok,
            "warning_delay_seconds": receipt.get("warning_delay_seconds") if receipt else None,
            "effective_stop": readback_ok,
        },
        "post_stop_spend": {
            "amount": money.display_for_currency(amount, currency) if amount is not None and currency else None,
            "currency": currency or None,
            "coverage_complete": complete,
            "source_ref": spend.get("source_ref"),
        },
        "actual_avoided_spend": None,
        "boundary": (
            "Coverage is local inventory plus supplied receipt evidence. Detection, warning, "
            "effective stop and actually avoided spend are separate results. A PASS does not prove "
            "complete production coverage or authenticate external records; no avoided saving is calculated."
        ),
    }


def render(payload: Dict[str, Any]) -> str:
    coverage = payload["coverage"]
    lines = [
        "# Control coverage — %s" % payload["status"],
        "",
        "- Paths: %d controlled, %d uncontrolled, %d unknown" % (
            coverage["controlled"], coverage["uncontrolled"], coverage["unknown"]),
        "- Controlled share: %s" % (
            "%.1f%%" % (coverage["controlled_share"] * 100)
            if coverage["controlled_share"] is not None else "unknown"),
        "- Stop receipt verified: %s" % payload["control_effectiveness"]["receipt_verified"],
        "- Post-stop spend: %s %s (coverage complete: %s)" % (
            payload["post_stop_spend"]["amount"] or "UNKNOWN",
            payload["post_stop_spend"]["currency"] or "",
            payload["post_stop_spend"]["coverage_complete"]),
        "- Reasons: %s" % ", ".join(payload["reason_codes"]),
        "",
        "## Boundary",
        "",
        payload["boundary"],
    ]
    return "\n".join(lines) + "\n"
