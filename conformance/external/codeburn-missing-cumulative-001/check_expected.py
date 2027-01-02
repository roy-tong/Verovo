#!/usr/bin/env python3
"""Standalone reference checker for codeburn #1264 three-layer token_count dedup.

Python standard library only (no Verovo installation required).

Three layers (mirroring getagentseal/codeburn PR #1264):
1. Byte-identity collapse on serialized `info` (JSON.stringify key order, compact
   separators): identical consecutive `info` payloads are skipped with or without
   cumulative totals.
2. Equal-cumulative guard applied ONLY to a finite, non-negative reported
   `total_token_usage.total_tokens` (absent / null / `{}` partial is missing
   identity, never 0). `prev_cumulative_total` starts at None (so a first finite
   total of 0 is kept) and resets to None on a non-cumulative event.
3. `seen_keys` cross-session key:
   - with cumulative: codex:<forkedFromId|sessionId>:<total>:<input>:<cached>:<output>:<reasoning>
   - without cumulative: codex:record:<json [absolute path, physical line number]>
     (physical record position stands in for byte line offset).

Boundaries: token counters reported separately (`input_tokens_non_cached` has
`cached_input_tokens` subtracted per OpenAI-inside-input convention; subsets are
never summed into other counters). Only `token_count` events with a dict `info`
are dedup-counted here; `info: null` rate-limit pings and text-length estimate
mode are outside this vector's scope. Cross-file replay dedup without cumulative
identity is NOT claimed.
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent


def reports_cumulative(total_tokens: Any) -> bool:
    return (isinstance(total_tokens, (int, float)) and not isinstance(total_tokens, bool)
            and math.isfinite(total_tokens) and total_tokens >= 0)


def info_identity(info: Dict[str, Any]) -> str:
    return json.dumps(info, separators=(",", ":"), ensure_ascii=False)


class TokenCountParser:
    """Per-file sequential parser state, mirroring codeburn's session parser state."""

    def __init__(self, path: str, session_id: str = "synthetic-session",
                 forked_from_id: str = "", seen_keys: Optional[Set[str]] = None):
        self.path = path
        self.session_id = session_id
        self.forked_from_id = forked_from_id
        self.seen_keys = seen_keys if seen_keys is not None else set()
        self.prev_info_identity: Optional[str] = None
        self.prev_cumulative_total = None

    def feed_lines(self, numbered_lines: Iterable[Tuple[int, str]]) -> List[Dict[str, Any]]:
        calls: List[Dict[str, Any]] = []
        for lineno, raw in numbered_lines:
            raw = raw.strip()
            if not raw:
                continue
            event = json.loads(raw)
            if event.get("type") != "event_msg":
                continue
            payload = event.get("payload")
            if not isinstance(payload, dict) or payload.get("type") != "token_count":
                continue
            info = payload.get("info")
            if not isinstance(info, dict):
                # info:null rate-limit ping: handled by estimate path in codeburn, out of scope here.
                continue

            identity = info_identity(info)
            if identity == self.prev_info_identity:
                continue
            self.prev_info_identity = identity

            total_usage = info.get("total_token_usage")
            total_usage_dict = total_usage if isinstance(total_usage, dict) else {}
            cumulative_total = total_usage_dict.get("total_tokens")
            has_cum = reports_cumulative(cumulative_total)

            if (has_cum and self.prev_cumulative_total is not None
                    and cumulative_total == self.prev_cumulative_total):
                # Still advance prev_cumulative_total (equal value) — already equal.
                continue
            self.prev_cumulative_total = cumulative_total if has_cum else None

            last = info.get("last_token_usage")
            if isinstance(last, dict):
                in_raw = int(last.get("input_tokens") or 0)
                cached = int(last.get("cached_input_tokens") or 0)
                out_tok = int(last.get("output_tokens") or 0)
            elif has_cum:
                in_raw = int(total_usage_dict.get("input_tokens") or 0)
                cached = int(total_usage_dict.get("cached_input_tokens") or 0)
                out_tok = int(total_usage_dict.get("output_tokens") or 0)
            else:
                continue

            input_non_cached = max(0, in_raw - cached)
            if has_cum:
                dedup_key = "codex:%s:%s:%s:%s:%s:%s" % (
                    self.forked_from_id or self.session_id, cumulative_total,
                    total_usage_dict.get("input_tokens", 0),
                    total_usage_dict.get("cached_input_tokens", 0),
                    total_usage_dict.get("output_tokens", 0),
                    total_usage_dict.get("reasoning_output_tokens", 0),
                )
            else:
                dedup_key = "codex:record:%s" % json.dumps(
                    [os.path.abspath(self.path), lineno], separators=(",", ":"))

            if dedup_key in self.seen_keys:
                continue
            self.seen_keys.add(dedup_key)
            calls.append({
                "line": lineno,
                "deduplication_key": dedup_key,
                "input_tokens_non_cached": input_non_cached,
                "cached_input_tokens": cached,
                "output_tokens": out_tok,
            })
        return calls


def parse_file(path: Path, line_range: Optional[Tuple[int, int]] = None,
               seen_keys: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    selected = []
    for idx, raw in enumerate(lines, start=1):
        if line_range and not (line_range[0] <= idx <= line_range[1]):
            continue
        selected.append((idx, raw))
    session_id = "synthetic-codeburn-1264"
    for raw in lines:
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if obj.get("type") == "session_meta":
            sid = (obj.get("payload") or {}).get("id")
            if sid:
                session_id = sid
    parser = TokenCountParser(str(path), session_id=session_id, seen_keys=seen_keys)
    return parser.feed_lines(selected)


def summarize(calls: List[Dict[str, Any]]) -> Dict[str, int]:
    return {
        "expected_calls": len(calls),
        "input_tokens_non_cached": sum(c["input_tokens_non_cached"] for c in calls),
        "cached_input_tokens": sum(c["cached_input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "unique_deduplication_keys": len({c["deduplication_key"] for c in calls}),
    }


def verify() -> Dict[str, Any]:
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    checks = []
    for fname, want in expected["files"].items():
        calls = parse_file(HERE / fname)
        got = summarize(calls)
        want_totals = {k: want[k] for k in got}
        ok = got == want_totals
        seg_ok = True
        for seg in want.get("segments", []):
            seg_calls = [c for c in calls if seg["lines"][0] <= c["line"] <= seg["lines"][-1]]
            seg_got = summarize(seg_calls)
            if any(seg_got[k] != seg[k] for k in seg if k not in ("name", "lines")):
                seg_ok = False
        checks.append({"file": fname, "ok": ok and seg_ok, "totals_ok": ok, "segments_ok": seg_ok,
                       "computed": got, "expected": want_totals})

    cb = expected["cross_file_boundary"]
    shared: Set[str] = set()
    main_seg = parse_file(HERE / "rollout.jsonl",
                          (cb["primary_segment_lines"][0], cb["primary_segment_lines"][-1]),
                          seen_keys=shared)
    copy_part = parse_file(HERE / cb["copy_file"], seen_keys=shared)
    combined = len(main_seg) + len(copy_part)
    uniq_keys = len({c["deduplication_key"] for c in main_seg + copy_part})
    cross_ok = (combined == cb["shared_seen_keys_calls_across_two_paths"]
                and uniq_keys == cb["shared_seen_keys_unique_dedup_keys"])
    checks.append({
        "file": "cross-file-boundary",
        "ok": cross_ok,
        "computed_calls": combined,
        "expected_calls": cb["shared_seen_keys_calls_across_two_paths"],
        "note": cb["note"],
    })

    ok = all(c["ok"] for c in checks)
    return {"fixture": expected["fixture"], "ok": ok, "checks": checks}


def main() -> int:
    result = verify()
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
