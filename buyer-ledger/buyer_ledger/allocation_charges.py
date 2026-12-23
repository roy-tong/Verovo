"""Charge-line normalization and identity checks for deterministic allocation."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Tuple


class AllocationError(ValueError):
    """An allocation rule or input violated a stable, reportable contract."""

    def __init__(self, message: str, code: str = "INPUT_REQUIRED") -> None:
        super().__init__(message)
        self.code = code


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _dec(value: Any, field: str) -> Decimal:
    if value is None or _text(value) == "":
        raise AllocationError("%s is required" % field)
    if isinstance(value, float):
        raise AllocationError("refuse float in %s: pass a decimal string" % field,
                              "FLOAT_REFUSED")
    try:
        parsed = Decimal(_text(value))
    except InvalidOperation as exc:
        raise AllocationError("%s is not a decimal string: %r" % (field, value),
                              "DECIMAL_INVALID") from exc
    if not parsed.is_finite():
        raise AllocationError("%s must be finite" % field, "DECIMAL_INVALID")
    return parsed


def normalize_charges(block: Dict[str, Any], currency: str) -> Tuple[str, List[Dict[str, Any]]]:
    currency = _text(currency).upper()
    charge_rows: List[Dict[str, Any]] = []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for index, raw in enumerate(block["charges"]):
        if not isinstance(raw, dict):
            raise AllocationError("charge #%d must be an object" % index, "INPUT_INVALID")
        charge_id = _text(raw.get("charge_id"))
        if not charge_id:
            raise AllocationError("charge #%d needs charge_id" % index, "INPUT_INVALID")
        amount = _dec(raw.get("amount"), "charge %s amount" % charge_id)
        row_currency = _text(raw.get("currency")).upper() or currency
        if currency and row_currency and row_currency != currency:
            raise AllocationError("charge %s currency %s != %s" % (charge_id, row_currency, currency),
                                  "CURRENCY_MISMATCH")
        currency = currency or row_currency
        if not row_currency:
            raise AllocationError("charge %s needs a currency" % charge_id, "INPUT_INVALID")
        row = {
            "charge_id": charge_id,
            "line_id": _text(raw.get("line_id") or raw.get("bill_line_id")),
            "amount": amount,
            "category": (_text(raw.get("category")) or "usage").lower(),
            "cost_center": _text(raw.get("cost_center")),
            "currency": row_currency,
        }
        identity = (charge_id, row["line_id"])
        previous = seen.get(identity)
        if previous is not None:
            if previous == row:
                continue
            raise AllocationError(
                "charge identity %r has conflicting lines; use a stable line_id for separate supplier lines"
                % (identity,), "CHARGE_ID_CONFLICT")
        seen[identity] = row
        charge_rows.append(row)
    return currency, charge_rows
