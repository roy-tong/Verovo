"""Evidence-tiered payable review.

Given one contract price, one invoice and the attempts a buyer can observe, this
module returns a payable range rather than a point estimate. Operation identity
must be explicit (operation_id or business receipt); attempts without it stay
unresolved and widen the range. Missing events never become a guessed grouping.

The output is a local projection, not an audit opinion or payment instruction.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import money

SCHEMA = "verovo.evidence-review/1"
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
TIERS = ("invoice", "contract", "events", "state_version")
CONCLUSIONS = (
    "MATCH",
    "OVERCHARGE",
    "UNDERCHARGE",
    "INDETERMINATE",
    "INSUFFICIENT_EVIDENCE",
)


class EvidenceReviewError(ValueError):
    pass


def _dec(value: Any, field: str) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        number = money.parse_exact(value, field=field)
    except money.MoneyError as exc:
        raise EvidenceReviewError(str(exc)) from exc
    if number < 0:
        raise EvidenceReviewError("%s must not be negative" % field)
    return number


def _text(value: Any, field: str, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise EvidenceReviewError("%s must be a non-empty string" % field)
    return value.strip()


def _amount(value: Optional[Decimal], currency: str) -> Optional[str]:
    if value is None:
        return None
    return money.display_for_currency(value, currency)


def _load(path) -> Dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceReviewError("cannot read evidence case: %s" % exc) from exc
    if not isinstance(document, dict):
        raise EvidenceReviewError("evidence case must be an object")
    return document


def _operations(case: Dict[str, Any]) -> Tuple[Dict[str, int], List[str], bool]:
    available = case.get("available_evidence")
    if not isinstance(available, list) or any(tier not in TIERS for tier in available):
        raise EvidenceReviewError("available_evidence must list invoice, contract, events or state_version")
    events_available = "events" in available
    attempts = case.get("attempts", [])
    if not isinstance(attempts, list):
        raise EvidenceReviewError("attempts must be an array")
    groups: Dict[str, int] = {}
    unresolved: List[str] = []
    seen = set()
    for index, attempt in enumerate(attempts, start=1):
        if not isinstance(attempt, dict):
            raise EvidenceReviewError("attempt %d must be an object" % index)
        attempt_id = _text(attempt.get("attempt_id"), "attempts[%d].attempt_id" % (index - 1))
        if attempt_id in seen:
            raise EvidenceReviewError("duplicate attempt_id: %s" % attempt_id)
        seen.add(attempt_id)
        if not events_available:
            unresolved.append(attempt_id)
            continue
        operation_id = attempt.get("operation_id")
        receipt_ref = attempt.get("business_receipt_ref")
        if operation_id is not None:
            key = "operation:" + _text(operation_id, "operation_id")
        elif receipt_ref is not None:
            key = "receipt:" + _text(receipt_ref, "business_receipt_ref")
        else:
            unresolved.append(attempt_id)
            continue
        groups[key] = groups.get(key, 0) + 1
    return groups, unresolved, events_available


def evaluate(case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != SCHEMA:
        raise EvidenceReviewError("case schema must be %s" % SCHEMA)
    case_id = _text(case.get("case_id"), "case_id")
    currency = _text(case.get("currency"), "currency").upper()
    if not CURRENCY_RE.fullmatch(currency):
        raise EvidenceReviewError("currency must be a three-letter code")
    available = case.get("available_evidence")
    if not isinstance(available, list):
        raise EvidenceReviewError("available_evidence must be an array")
    contract = case.get("contract") if isinstance(case.get("contract"), dict) else {}
    invoice = case.get("invoice") if isinstance(case.get("invoice"), dict) else {}
    unit_price = _dec(contract.get("unit_price"), "contract.unit_price")
    billed = _dec(invoice.get("amount"), "invoice.amount")
    groups, unresolved, events_available = _operations(case)

    known_operations = len(groups)
    min_operations = known_operations + (1 if unresolved else 0)
    max_operations = known_operations + len(unresolved)
    payable_min = unit_price * min_operations if unit_price is not None else None
    payable_max = unit_price * max_operations if unit_price is not None else None

    difference_min = difference_max = None
    conclusion = "INSUFFICIENT_EVIDENCE"
    if billed is not None and payable_min is not None and payable_max is not None:
        difference_min = billed - payable_max
        difference_max = billed - payable_min
        if difference_min > 0:
            conclusion = "OVERCHARGE"
        elif difference_max < 0:
            conclusion = "UNDERCHARGE"
        elif difference_min == 0 and difference_max == 0:
            conclusion = "MATCH"
        else:
            conclusion = "INDETERMINATE"

    requests = []
    if unit_price is None:
        requests.append({
            "code": "CONTRACT_PRICE_REQUIRED",
            "description": "Supply the applicable contract unit price; an invoice alone cannot establish the payable amount.",
            "source_ref": contract.get("evidence_ref"),
            "attempt_ids": [],
        })
    if not events_available:
        requests.append({
            "code": "OPERATION_EVIDENCE_REQUIRED",
            "description": "Supply event logs or business receipts that bind attempts to operations; otherwise one attempt and many attempts are indistinguishable.",
            "source_ref": None,
            "attempt_ids": sorted(unresolved),
        })
    elif unresolved:
        requests.append({
            "code": "OPERATION_IDENTITY_REQUIRED",
            "description": "Some attempts have neither operation_id nor a business receipt. Supply identity evidence or keep them unresolved.",
            "source_ref": None,
            "attempt_ids": sorted(unresolved),
        })
    if billed is None:
        requests.append({
            "code": "INVOICE_AMOUNT_REQUIRED",
            "description": "Supply the invoice amount and currency before calculating a difference.",
            "source_ref": invoice.get("evidence_ref"),
            "attempt_ids": [],
        })

    tiers = {
        "E0_invoice": "observed" if billed is not None else "missing",
        "E1_contract": "observed" if unit_price is not None else "missing",
        "E2_events": "observed" if events_available else "missing",
        "E3_state_version": "observed" if "state_version" in available else "not_supplied",
    }
    return {
        "schema": SCHEMA,
        "case_id": case_id,
        "currency": currency,
        "billing_basis": str(contract.get("billing_basis") or "resolved_operation"),
        "evidence_tiers": tiers,
        "operations": {
            "known_operations": known_operations,
            "unresolved_attempts": len(unresolved),
            "unresolved_attempt_ids": sorted(unresolved),
            "operation_groups": {key: count for key, count in sorted(groups.items())},
            "range": [min_operations, max_operations],
        },
        "payable": {
            "min": _amount(payable_min, currency),
            "max": _amount(payable_max, currency),
            "currency": currency,
            "basis": "known operations plus one operation for any unresolved attempts, through one operation per unresolved attempt",
        },
        "billed": {
            "amount": _amount(billed, currency),
            "currency": currency,
            "source_ref": invoice.get("evidence_ref"),
        },
        "difference": {
            "min": _amount(difference_min, currency),
            "max": _amount(difference_max, currency),
            "currency": currency,
            "conclusion": conclusion,
            "sign": "billed_minus_payable",
        },
        "evidence_requests": requests,
        "boundary": (
            "A local recalculation over supplied evidence. A missing event log widens the payable "
            "range; it does not establish an overcharge. The buyer still decides whether to pay, "
            "hold or request evidence, and no money is executed or recovered here."
        ),
    }


def load_case(path) -> Dict[str, Any]:
    return _load(path)


def render(payload: Dict[str, Any]) -> str:
    payable = payload["payable"]
    difference = payload["difference"]
    operations = payload["operations"]
    lines = [
        "# Evidence-tiered payable review — %s" % payload["case_id"],
        "",
        "- Billed: %s %s" % (payload["billed"]["amount"] or "UNKNOWN", payload["currency"]),
        "- Payable range: %s–%s %s" % (
            payable["min"] or "UNKNOWN", payable["max"] or "UNKNOWN", payload["currency"]),
        "- Difference: %s–%s %s (%s)" % (
            difference["min"] or "UNKNOWN", difference["max"] or "UNKNOWN",
            payload["currency"], difference["conclusion"]),
        "- Operations: %d known + %d unresolved attempts" % (
            operations["known_operations"], operations["unresolved_attempts"]),
        "",
        "## Evidence tiers",
        "",
    ]
    for tier, status in payload["evidence_tiers"].items():
        lines.append("- %s: %s" % (tier, status))
    if payload["evidence_requests"]:
        lines.extend(["", "## Evidence requests", ""])
        for request in payload["evidence_requests"]:
            lines.append("- **%s**: %s" % (request["code"], request["description"]))
    lines.extend(["", "## Boundary", "", payload["boundary"]])
    return "\n".join(lines) + "\n"


CONTENT_ORIGINALITY = ("original", "licensed", "third_party", "unknown", "suspected_geo")


def content_declaration(row):
    if not isinstance(row, dict):
        raise EvidenceReviewError("content document must be an object")
    document_id = _text(row.get("document_id"), "document_id")
    fingerprint = _text(row.get("content_fingerprint"), "content_fingerprint")
    cluster = _text(row.get("same_origin_cluster"), "same_origin_cluster")
    originality = _text(row.get("originality"), "originality").lower()
    if originality not in CONTENT_ORIGINALITY:
        raise EvidenceReviewError("originality must be original, licensed, third_party, unknown or suspected_geo")
    if row.get("in_window") is not True:
        raise EvidenceReviewError("content census rows must explicitly have in_window=true")
    weight = row.get("inclusion_weight")
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 <= weight <= 1:
        raise EvidenceReviewError("inclusion_weight must be between 0 and 1")
    return {
        "document_id": document_id,
        "content_fingerprint": fingerprint,
        "same_origin_cluster": cluster,
        "originality": originality,
        "in_window": True,
        "inclusion_weight": float(weight),
    }
