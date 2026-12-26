"""Single-call read-only period close helper (`verovo run-close`).

Uses exact ``Decimal`` arithmetic, refuses to silently combine mixed currencies,
and separates explicitly evidenced excess retries from items still needing review.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Mapping, Optional, Sequence


def _dec(val: Any) -> Decimal:
    return Decimal(str(0 if val is None else val))


def _q2(val: Decimal) -> str:
    return str(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _row_currency(row: Mapping[str, Any], default: str) -> str:
    raw = str(row.get("currency") or default or "").strip().upper()
    return raw or "UNKNOWN"


def run_close(
    *,
    charges: Sequence[Mapping[str, Any]],
    tax_rate: Any = "0",
    payments: Optional[Sequence[Mapping[str, Any]]] = None,
    seat_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    currency: str = "USD",
) -> Dict[str, Any]:
    """Produce a currency-safe, exact-decimal read-only close summary."""
    default_ccy = str(currency or "").strip().upper() or "UNKNOWN"
    rate = _dec(tax_rate)
    if rate < 0:
        return {
            "mode": "read_only_close",
            "status": "FAIL",
            "error": "INVALID_TAX_RATE",
            "message": "tax_rate must be non-negative",
        }

    currencies = set()
    by_ccy: Dict[str, Dict[str, Decimal]] = {}
    pending_review: List[Dict[str, Any]] = []

    def _bucket(ccy: str) -> Dict[str, Decimal]:
        currencies.add(ccy)
        return by_ccy.setdefault(ccy, {
            "billed_excl_tax": Decimal("0"),
            "confirmed_retry_excess_excl_tax": Decimal("0"),
            "pending_retry_excl_tax": Decimal("0"),
            "payments_total": Decimal("0"),
        })

    for idx, row in enumerate(charges):
        ccy = _row_currency(row, default_ccy)
        amt = _dec(row.get("amount"))
        b = _bucket(ccy)
        b["billed_excl_tax"] += amt
        prov_err = row.get("provider_error")
        legit = row.get("legitimate_retry")
        desc_has_retry = "retry" in str(row.get("description") or "").lower()
        if prov_err is True and legit is False:
            # Explicitly evidenced non-legitimate provider-error retry.
            b["confirmed_retry_excess_excl_tax"] += amt
        elif prov_err is True and legit is None:
            b["pending_retry_excl_tax"] += amt
            pending_review.append({"index": idx, "currency": ccy, "amount": _q2(amt), "reason": "missing_legitimate_retry_flag"})
        elif desc_has_retry and prov_err is None:
            # Never auto-deduct from free-text description alone.
            b["pending_retry_excl_tax"] += amt
            pending_review.append({"index": idx, "currency": ccy, "amount": _q2(amt), "reason": "description_only_retry_unverified"})

    for p in payments or ():
        ccy = _row_currency(p, default_ccy)
        _bucket(ccy)["payments_total"] += _dec(p.get("amount"))

    per_currency: Dict[str, Dict[str, str]] = {}
    for ccy, b in sorted(by_ccy.items()):
        adj_excl = b["billed_excl_tax"] - b["confirmed_retry_excess_excl_tax"]
        tax_amt = adj_excl * rate
        adj_incl = adj_excl + tax_amt
        bal_due = adj_incl - b["payments_total"]
        per_currency[ccy] = {
            "currency": ccy,
            "billed_excl_tax": _q2(b["billed_excl_tax"]),
            "confirmed_retry_excess_excl_tax": _q2(b["confirmed_retry_excess_excl_tax"]),
            "pending_retry_excl_tax": _q2(b["pending_retry_excl_tax"]),
            "adjusted_excl_tax": _q2(adj_excl),
            "tax_amount": _q2(tax_amt),
            "adjusted_incl_tax": _q2(adj_incl),
            "payments_total": _q2(b["payments_total"]),
            "balance_due_incl_tax": _q2(bal_due),
        }

    if len(currencies) > 1:
        return {
            "mode": "read_only_close",
            "status": "FAIL",
            "error": "MIXED_CURRENCIES",
            "currencies": sorted(currencies),
            "by_currency": per_currency,
            "pending_review": pending_review,
            "message": f"Refusing to aggregate mixed currencies without explicit FX rates: {', '.join(sorted(currencies))}",
            "boundary": "Exact Decimal arithmetic per currency; cross-currency totals are never summed.",
        }

    only_ccy = next(iter(currencies), default_ccy)
    totals = per_currency.get(only_ccy, {
        "billed_excl_tax": "0.00",
        "confirmed_retry_excess_excl_tax": "0.00",
        "pending_retry_excl_tax": "0.00",
        "adjusted_excl_tax": "0.00",
        "tax_amount": "0.00",
        "adjusted_incl_tax": "0.00",
        "payments_total": "0.00",
        "balance_due_incl_tax": "0.00",
    })

    seat_bounds: Dict[str, Any] = {"present": False}
    if seat_rows is not None:
        seat_ccys = {_row_currency(r, only_ccy) for r in seat_rows}
        if len(seat_ccys) > 1 or (seat_ccys and seat_ccys != {only_ccy}):
            return {
                "mode": "read_only_close",
                "status": "FAIL",
                "error": "MIXED_CURRENCIES",
                "currencies": sorted(currencies | seat_ccys),
                "by_currency": per_currency,
                "message": "Seat rows contain currencies inconsistent with charges",
            }
        idle_sum = sum((_dec(r.get("idle_seats")) * _dec(r.get("seat_price_month")) for r in seat_rows), Decimal("0"))
        dup_sum = sum((_dec(r.get("duplicate_seats")) * _dec(r.get("seat_price_month")) for r in seat_rows), Decimal("0"))
        seat_bounds = {
            "present": True,
            "currency": only_ccy,
            "idle_monthly": _q2(idle_sum),
            "duplicate_monthly": _q2(dup_sum),
            "savings_lower_bound": _q2(max(idle_sum, dup_sum)),
            "savings_upper_bound": _q2(idle_sum + dup_sum),
            "formula": "max(idle, dup) <= overlap_deduped_savings <= idle + dup",
        }

    return {
        "mode": "read_only_close",
        "status": "PASS_WITH_GAP" if pending_review else "PASS",
        "currency": only_ccy,
        "tax_rate": str(rate),
        "billed_excl_tax": totals["billed_excl_tax"],
        "retry_excess_excl_tax": totals["confirmed_retry_excess_excl_tax"],
        "pending_retry_excl_tax": totals["pending_retry_excl_tax"],
        "adjusted_excl_tax": totals["adjusted_excl_tax"],
        "tax_amount": totals["tax_amount"],
        "adjusted_incl_tax": totals["adjusted_incl_tax"],
        "payments_total": totals["payments_total"],
        "balance_due_incl_tax": totals["balance_due_incl_tax"],
        "by_currency": per_currency,
        "pending_review": pending_review,
        "seat_overlap_bounds": seat_bounds,
        "formulas": {
            "adjusted_excl_tax": "billed_excl_tax - confirmed_retry_excess_excl_tax",
            "adjusted_incl_tax": "adjusted_excl_tax * (1 + tax_rate)",
            "balance_due_incl_tax": "adjusted_incl_tax - payments_total",
        },
        "boundary": "Exact Decimal arithmetic over caller-supplied records; does not sum mixed currencies or infer excess charges from free-text descriptions.",
    }
