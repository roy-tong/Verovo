"""Price recorded human effort with an explicit labor rate card.

The rate card is a named, dated cost source, not an assumption. A missing role,
rate, effective date or currency keeps the labor cost UNKNOWN; it never becomes
zero. Fully loaded cost is agent cost plus priced labor plus allocated overhead.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Optional

SCHEMA = "verovo.labor-rate-card/1"
PHASES = ("supervision", "confirmation", "rework", "acceptance")


class LaborCostError(ValueError):
    pass


def _dec(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise LaborCostError("%s must be a decimal value" % label)
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise LaborCostError("%s is not a valid decimal: %r" % (label, value)) from exc
    if not number.is_finite() or number < 0:
        raise LaborCostError("%s must be finite and non-negative" % label)
    return number


def _text(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise LaborCostError("%s must be a non-empty string" % label)
    return text


def validate_rate_card(card: Any) -> Dict[str, Any]:
    if not isinstance(card, dict) or card.get("schema") != SCHEMA:
        raise LaborCostError("labor rate card must use schema %s" % SCHEMA)
    currency = _text(card.get("currency"), "currency").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise LaborCostError("labor rate card currency must be a three-letter code")
    roles = card.get("roles")
    if not isinstance(roles, dict) or not roles:
        raise LaborCostError("labor rate card needs at least one role")
    normalized = {}
    for role, row in roles.items():
        if not isinstance(row, dict):
            raise LaborCostError("labor role %r must be an object" % role)
        hourly = _dec(row.get("hourly_rate"), "roles.%s.hourly_rate" % role)
        overhead = _dec(row.get("overhead_rate", 0), "roles.%s.overhead_rate" % role)
        effective = _text(row.get("effective_date"), "roles.%s.effective_date" % role)
        date.fromisoformat(effective)
        source = _text(row.get("source"), "roles.%s.source" % role)
        allocation = _text(row.get("allocation_rule"), "roles.%s.allocation_rule" % role)
        normalized[str(role)] = {
            "hourly_rate": hourly, "overhead_rate": overhead,
            "effective_date": effective, "source": source,
            "allocation_rule": allocation,
        }
    return {"currency": currency, "roles": normalized,
            "effective_date": card.get("effective_date")}


def price_effort(effort_minutes: Any, role: str, rate_card: Any,
                 on_date: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(effort_minutes, dict) or set(effort_minutes) != set(PHASES):
        raise LaborCostError("human effort needs supervision, confirmation, rework and acceptance")
    minutes = {phase: _dec(effort_minutes[phase], "human_effort_minutes.%s" % phase)
               for phase in PHASES}
    card = validate_rate_card(rate_card)
    role = _text(role, "labor_role")
    rate = card["roles"].get(role)
    if rate is None:
        return {"status": "UNKNOWN", "reason": "role is not in the rate card",
                "role": role, "currency": card["currency"], "minutes": minutes,
                "labor_cost": None}
    effective = rate["effective_date"]
    as_of = on_date or card.get("effective_date") or effective
    if str(as_of) < effective:
        return {"status": "UNKNOWN", "reason": "rate is not effective for the task date",
                "role": role, "currency": card["currency"], "minutes": minutes,
                "labor_cost": None}
    hours = sum(minutes.values(), Decimal("0")) / Decimal(60)
    base = hours * rate["hourly_rate"]
    overhead = base * rate["overhead_rate"]
    labor = (base + overhead).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "status": "PRICED", "role": role, "currency": card["currency"],
        "minutes": minutes, "hours": str(hours.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        "hourly_rate": str(rate["hourly_rate"]),
        "overhead_rate": str(rate["overhead_rate"]),
        "base_labor_cost": str(base.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "allocated_overhead": str(overhead.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "labor_cost": str(labor), "effective_date": effective,
        "source": rate["source"], "allocation_rule": rate["allocation_rule"],
    }


def fully_loaded_cost(agent_cost: Any, effort_minutes: Any, role: str,
                      rate_card: Any, on_date: Optional[str] = None) -> Dict[str, Any]:
    agent = _dec(agent_cost, "agent_cost").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    priced = price_effort(effort_minutes, role, rate_card, on_date)
    if priced["status"] != "PRICED":
        return {"status": "UNKNOWN", "reason": priced["reason"],
                "agent_cost": str(agent), "labor_cost": None,
                "fully_loaded_cost": None}
    labor = Decimal(priced["labor_cost"])
    total = (agent + labor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"status": "PRICED", "currency": priced["currency"],
            "agent_cost": str(agent), "labor_cost": str(labor),
            "fully_loaded_cost": str(total), "pricing": priced}


__all__ = ["SCHEMA", "PHASES", "LaborCostError", "validate_rate_card",
           "price_effort", "fully_loaded_cost"]
