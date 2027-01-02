#!/usr/bin/env python3
"""Standalone reference checker for claude-hud #758 1-hour cache-write pricing.

Python standard library only (Decimal arithmetic; no Verovo installation needed).

Mirrors jarrodwatts/claude-hud PR #758 (src/cost.ts + src/transcript.ts):
- Per `message.id` watermarking (`accumulateMessageUsage`): repeated content-block
  lines with the same message.id only add max(0, current - prior) deltas per
  counter and store max(prior, current). Lines without message.id fall back to a
  consecutive usage-key check including the 1h counter.
- cacheCreationOneHourTokens = cache_creation.ephemeral_1h_input_tokens (0 default).
- Pricing (`estimate_cache_creation_usd`):
    one_hour = min(one_hour_tokens, cache_creation_tokens)
    five_minute = cache_creation_tokens - one_hour   (remainder, not raw 5m field)
    rate = published_cache_write_rate if set else input_rate * multiplier
    5m multiplier = 1.25, 1h multiplier = 2.0
  A published `cache_write_usd_per_million` covers BOTH tiers (0 stays 0).

Usage:
  python3 check_expected.py   # verifies transcript.jsonl and unit_cases vs expected.json
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Tuple

HERE = Path(__file__).resolve().parent
MILLION = Decimal("1_000_000")


def _nonneg_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def accumulate_message_usage(usage_by_id: Dict[str, Dict[str, int]], msg_id: str,
                             current: Dict[str, int], session: Dict[str, int]) -> None:
    prior = usage_by_id.get(msg_id)
    if prior is None:
        for key in session:
            session[key] += current[key]
        usage_by_id[msg_id] = dict(current)
        return
    for key in session:
        session[key] += max(0, current[key] - prior[key])
        prior[key] = max(prior[key], current[key])


def parse_transcript(path: Path) -> Dict[str, int]:
    session = {
        "inputTokens": 0, "outputTokens": 0, "cacheCreationTokens": 0,
        "cacheReadTokens": 0, "cacheCreationOneHourTokens": 0,
    }
    usage_by_id: Dict[str, Dict[str, int]] = {}
    last_usage_key = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        obj = json.loads(raw)
        if obj.get("type") != "assistant":
            continue
        msg = obj.get("message") or {}
        usage = msg.get("usage")
        if not isinstance(usage, dict):
            continue
        cache_creation = usage.get("cache_creation")
        one_hour = (cache_creation or {}).get("ephemeral_1h_input_tokens") if isinstance(cache_creation, dict) else 0
        normalized = {
            "inputTokens": _nonneg_int(usage.get("input_tokens")),
            "outputTokens": _nonneg_int(usage.get("output_tokens")),
            "cacheCreationTokens": _nonneg_int(usage.get("cache_creation_input_tokens")),
            "cacheReadTokens": _nonneg_int(usage.get("cache_read_input_tokens")),
            "cacheCreationOneHourTokens": _nonneg_int(one_hour),
        }
        msg_id = msg.get("id")
        if isinstance(msg_id, str) and msg_id:
            last_usage_key = None
            accumulate_message_usage(usage_by_id, msg_id, normalized, session)
        else:
            usage_key = tuple(normalized[k] for k in sorted(normalized))
            if usage_key != last_usage_key:
                for k in session:
                    session[k] += normalized[k]
            last_usage_key = usage_key
    return session


def estimate_cost(tokens: Dict[str, int], pricing: Dict[str, Any]) -> Dict[str, Any]:
    input_rate = Decimal(str(pricing["input_usd_per_million"]))
    output_rate = Decimal(str(pricing["output_usd_per_million"]))
    published = pricing.get("cache_write_usd_per_million")
    pub_rate = Decimal(str(published)) if published is not None else None
    read_rate = (Decimal(str(pricing["cache_read_usd_per_million"]))
                 if pricing.get("cache_read_usd_per_million") is not None else input_rate * Decimal("0.1"))

    total_write = tokens["cacheCreationTokens"]
    one_hour = min(tokens.get("cacheCreationOneHourTokens", 0), total_write)
    five_minute = total_write - one_hour

    five_rate = pub_rate if pub_rate is not None else input_rate * Decimal("1.25")
    one_rate = pub_rate if pub_rate is not None else input_rate * Decimal("2")

    usd_5m = Decimal(five_minute) * five_rate / MILLION
    usd_1h = Decimal(one_hour) * one_rate / MILLION
    cache_write_usd = usd_5m + usd_1h
    pre_fix_rate = pub_rate if pub_rate is not None else input_rate * Decimal("1.25")
    pre_fix_cache_write_usd = Decimal(total_write) * pre_fix_rate / MILLION

    input_usd = Decimal(tokens["inputTokens"]) * input_rate / MILLION
    output_usd = Decimal(tokens["outputTokens"]) * output_rate / MILLION
    read_usd = Decimal(tokens["cacheReadTokens"]) * read_rate / MILLION
    return {
        "inputTokens": tokens["inputTokens"],
        "outputTokens": tokens["outputTokens"],
        "cacheReadTokens": tokens["cacheReadTokens"],
        "cacheCreationTokens": total_write,
        "cacheCreationOneHourTokens": one_hour,
        "cacheCreationFiveMinuteTokens": five_minute,
        "input_usd": str(input_usd),
        "output_usd": str(output_usd),
        "cache_read_usd": str(read_usd),
        "cache_creation_5m_usd": format(usd_5m, "f"),
        "cache_creation_1h_usd": format(usd_1h, "f"),
        "cache_creation_usd": format(cache_write_usd, "f"),
        "pre_fix_cache_creation_usd": format(pre_fix_cache_write_usd, "f"),
        "total_usd": str(input_usd + output_usd + read_usd + cache_write_usd),
    }


def _session_expected_to_canonical(exp: Dict[str, Any]) -> Dict[str, Any]:
    keys = {
        "input_tokens": "inputTokens",
        "output_tokens": "outputTokens",
        "cache_read_tokens": "cacheReadTokens",
        "cache_creation_tokens": "cacheCreationTokens",
        "cache_creation_one_hour_tokens": "cacheCreationOneHourTokens",
        "cache_creation_five_minute_tokens": "cacheCreationFiveMinuteTokens",
    }
    out = {dst: exp[src] for src, dst in keys.items()}
    for k in ("input_usd", "output_usd", "cache_read_usd", "cache_creation_5m_usd",
              "cache_creation_1h_usd", "cache_creation_usd", "pre_fix_cache_creation_usd", "total_usd"):
        out[k] = str(Decimal(str(exp[k])))
    return out


def verify() -> Dict[str, Any]:
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    session_tokens = parse_transcript(HERE / "transcript.jsonl")
    got_session = estimate_cost(session_tokens, expected["pricing"])
    want_session = _session_expected_to_canonical(expected["expected_session"])
    usd_fields = ("input_usd", "output_usd", "cache_read_usd", "cache_creation_5m_usd",
                  "cache_creation_1h_usd", "cache_creation_usd", "pre_fix_cache_creation_usd", "total_usd")
    token_keys = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheCreationTokens",
                  "cacheCreationOneHourTokens", "cacheCreationFiveMinuteTokens")
    session_ok = (
        all(got_session[k] == want_session[k] for k in token_keys)
        and all(Decimal(got_session[k]) == Decimal(want_session[k]) for k in usd_fields)
    )

    cases = []
    for case in expected["unit_cases"]:
        got = estimate_cost(case["tokens"], case["pricing"])
        ok = (Decimal(got["cache_creation_usd"]) == Decimal(case["expected_cache_creation_usd"])
              and Decimal(got["pre_fix_cache_creation_usd"]) == Decimal(case["expected_pre_fix_cache_creation_usd"]))
        cases.append({
            "id": case["id"], "ok": ok,
            "cache_creation_usd": got["cache_creation_usd"],
            "pre_fix_cache_creation_usd": got["pre_fix_cache_creation_usd"],
        })

    ok = session_ok and all(c["ok"] for c in cases)
    return {
        "fixture": expected["fixture"],
        "ok": ok,
        "session_ok": session_ok,
        "session": got_session,
        "expected_session": want_session,
        "unit_cases": cases,
    }


def main() -> int:
    result = verify()
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
