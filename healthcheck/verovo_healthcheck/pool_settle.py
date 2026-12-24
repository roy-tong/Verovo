"""Deterministic fixed-pool trial settlement in integer minor units."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from . import money

INPUT_SCHEMA = "verovo.pool-settlement-input/1"
OUTPUT_SCHEMA = "verovo.pool-settlement/1"
LEDGERS = (
    ("impact", "impact_weight"),
    ("original_retention", "original_weight"),
    ("distribution_reach", "distribution_weight"),
)


class PoolSettlementError(ValueError):
    pass


def _integer(value: Any, field: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PoolSettlementError("%s must be an integer" % field)
    if positive and value <= 0:
        raise PoolSettlementError("%s must be positive" % field)
    if not positive and value < 0:
        raise PoolSettlementError("%s must be non-negative" % field)
    return value


def _largest_remainder(pool: int, rows: List[Dict[str, Any]], weight_field: str) -> Dict[str, int]:
    total = sum(row[weight_field] for row in rows)
    if total == 0:
        return {row["participant_id"]: 0 for row in rows}
    exact = []
    for row in rows:
        numerator = pool * row[weight_field]
        exact.append({
            "participant_id": row["participant_id"],
            "amount": numerator // total,
            "remainder": numerator % total,
        })
    remainder = pool - sum(row["amount"] for row in exact)
    exact.sort(key=lambda row: (-row["remainder"], row["participant_id"]))
    for index in range(remainder):
        exact[index]["amount"] += 1
    return {row["participant_id"]: row["amount"] for row in exact}


def settle(case: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(case, dict) or case.get("schema") != INPUT_SCHEMA:
        raise PoolSettlementError("pool settlement input schema must be %s" % INPUT_SCHEMA)
    settlement_id = str(case.get("settlement_id") or "").strip()
    currency = str(case.get("currency") or "").strip().upper()
    if not settlement_id or len(currency) != 3 or not currency.isalpha():
        raise PoolSettlementError("settlement_id and a three-letter currency are required")
    minor_units = _integer(case.get("minor_units"), "minor_units")
    if minor_units != money.minor_units(currency):
        raise PoolSettlementError("minor_units does not match the currency")
    pool_minor = _integer(case.get("pool_minor"), "pool_minor")
    original_bps = _integer(case.get("original_bps"), "original_bps")
    distribution_bps = _integer(case.get("distribution_bps"), "distribution_bps")
    if original_bps > 10000 or distribution_bps > 10000 \
            or original_bps + distribution_bps > 10000:
        raise PoolSettlementError("original_bps + distribution_bps must not exceed 10000")
    raw_participants = case.get("participants")
    if not isinstance(raw_participants, list):
        raise PoolSettlementError("participants must be an array")
    participants = []
    seen = set()
    for index, raw in enumerate(raw_participants):
        if not isinstance(raw, dict):
            raise PoolSettlementError("participants[%d] must be an object" % index)
        participant_id = str(raw.get("participant_id") or "").strip()
        if not participant_id or participant_id in seen:
            raise PoolSettlementError("participant_id must be unique and non-empty")
        seen.add(participant_id)
        status = str(raw.get("status") or "verified").strip().lower()
        if raw.get("disputed") is True:
            status = "disputed"
        if status not in ("verified", "pending", "disputed"):
            raise PoolSettlementError("participant status must be verified, pending or disputed")
        disputed_ledgers = raw.get("disputed_ledgers") or []
        if not isinstance(disputed_ledgers, list) or any(ledger not in dict(LEDGERS) for ledger in disputed_ledgers):
            raise PoolSettlementError("disputed_ledgers contains an unknown ledger")
        row = {
            "participant_id": participant_id,
            "status": status,
            "disputed_ledgers": set(disputed_ledgers),
        }
        for _ledger, weight_field in LEDGERS:
            row[weight_field] = _integer(raw.get(weight_field, 0), weight_field)
        participants.append(row)
    participants.sort(key=lambda row: row["participant_id"])

    pools = {
        "original_retention": pool_minor * original_bps // 10000,
        "distribution_reach": pool_minor * distribution_bps // 10000,
    }
    pools["impact"] = pool_minor - pools["original_retention"] - pools["distribution_reach"]
    ledger_rows = {}
    paid_totals = {}
    escrow_entries = []
    for ledger, weight_field in LEDGERS:
        pool = pools[ledger]
        weight_total = sum(row[weight_field] for row in participants)
        gross = _largest_remainder(pool, participants, weight_field)
        paid_total = 0
        output_participants = []
        for row in participants:
            participant_id = row["participant_id"]
            disputed = row["status"] != "verified" or ledger in row["disputed_ledgers"]
            paid = 0 if disputed else gross[participant_id]
            paid_total += paid
            output_participants.append({
                "participant_id": participant_id,
                "weight": row[weight_field],
                "gross_minor": gross[participant_id],
                "paid_minor": paid,
            })
            if disputed and gross[participant_id]:
                escrow_entries.append({
                    "participant_id": participant_id,
                    "ledger": ledger,
                    "amount_minor": gross[participant_id],
                    "reason": row["status"] if row["status"] != "verified" else "ledger_disputed",
                })
        if weight_total == 0 and pool:
            escrow_entries.append({
                "participant_id": None,
                "ledger": ledger,
                "amount_minor": pool,
                "reason": "no_positive_weight",
            })
        ledger_rows[ledger] = {
            "pool_minor": pool,
            "weight_total": weight_total,
            "participants": output_participants,
        }
        paid_totals[ledger] = paid_total
    escrow_total = sum(row["amount_minor"] for row in escrow_entries)
    result = {
        "schema": OUTPUT_SCHEMA,
        "settlement_id": settlement_id,
        "status": "TRIAL",
        "currency": currency,
        "minor_units": minor_units,
        "pool_minor": pool_minor,
        "original_bps": original_bps,
        "distribution_bps": distribution_bps,
        "ledgers": ledger_rows,
        "escrow": {"total_minor": escrow_total, "entries": escrow_entries},
        "totals": {
            "paid_impact_minor": paid_totals["impact"],
            "paid_original_retention_minor": paid_totals["original_retention"],
            "paid_distribution_reach_minor": paid_totals["distribution_reach"],
            "escrow_minor": escrow_total,
            "conservation_minor": sum(paid_totals.values()) + escrow_total,
        },
        "invariants": {
            "pool_conserved": sum(paid_totals.values()) + escrow_total == pool_minor,
            "integer_minor_units": True,
            "input_order_independent": True,
            "payment_executed": False,
        },
        "boundary": "Deterministic trial allocation only. No payment, payout instruction, dispute resolution or realized saving is executed.",
    }
    if not result["invariants"]["pool_conserved"]:
        raise PoolSettlementError("internal pool conservation failure")
    return result


def canonical(result: Dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
