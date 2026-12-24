"""Cross-family task economics aggregator across all 6 OVO products (VER-01 / FIX-01 / FIX-02).

Aggregates execution usage, telemetry batches, task results, result receipts,
acceptance records, optional local Codex/Claude runtime probes, and explicitly
classified financial evidence (claimed / verified / disputed / paid) into
``verovo.family-task-economics/1``.

Grain & deduplication discipline:
- Cross-source economic events sharing an ``economic_operation_id``,
  ``operation_id``, ``charge_id``, ``request_id``, ``(trace_id, span_id)``,
  ``(task_id, run_id, attempt_id)``, or ``(source, source_record_id)`` are
  deduplicated and merged rather than summed multiple times (FIX-01).
- Task-level summaries (e.g. ``ovo.task-result/1``) never double-count cost or
  tokens already accounted for by event-level observations on the same task.
- Five monetary concepts are strictly separated (FIX-02):
    * ``claimed_spend_usd``   — vendor-billed or unverified invoice claims
    * ``estimated_spend_usd`` — non-financialized telemetry/usage estimates
    * ``verified_spend_usd``  — buyer-verified spend backed by independent evidence
    * ``disputed_spend_usd``  — amounts under active dispute
    * ``paid_spend_usd``      — amounts confirmed paid with payment proof
- Provider/product acceptance records NEVER certify buyer verification
  (``buyer_acceptance_verified=False``).
- Unknown cost stays unknown (``None`` for ``cpao_estimated``) instead of zero.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import claude as claude_mod
from . import codex as codex_mod
from . import discover as discover_mod
from . import execution_usage as execution_usage_bridge
from . import money
from . import task_economics
from . import telemetry_adapter

SCHEMA = "verovo.family-task-economics/1"
OVO_PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo")
HUMAN_PHASES = ("supervision", "confirmation", "rework", "acceptance")
BOUNDARY = (
    "estimated_spend_usd derives from non-financialized telemetry/usage "
    "(financialized=False); claimed_spend_usd reflects vendor invoice totals or "
    "unverified claims; verified_spend_usd requires explicit buyer verification "
    "evidence; disputed_spend_usd and paid_spend_usd are tracked separately. "
    "Product/provider acceptance counts do not certify buyer verification "
    "(buyer_acceptance_verified=False)."
)
_SCHEMA_TO_SOURCE = {
    "ovo.eval-run/1": "ovo-eval",
    "ovo.task-result/1": "ovo-task-result",
    "ovo.capability-usage/2": "ovo-capability-usage",
    "ovo.result-receipt/1": "ovo-result-receipt",
    "ovo.acceptance-record/1": "ovo-acceptance-record",
    "ovo.execution-usage/1": "ovo-execution-usage",
}

# Higher priority wins when reconciling conflicting fields on the same economic operation
_SOURCE_AUTHORITY = {
    "otel": 50,
    "litellm": 45,
    "ccusage": 40,
    "ovo-execution-usage": 35,
    "ovo-capability-usage": 30,
    "ovo-eval": 25,
    "ovo-task-result": 20,
    "ovo-result-receipt": 15,
    "ovo-acceptance-record": 10,
}
_SUMMARY_SOURCES = frozenset({"ovo-task-result", "ovo-eval"})
_DETAIL_COST_SOURCES = frozenset({"otel", "litellm", "ccusage", "ovo-execution-usage", "ovo-capability-usage"})
_VERIFIED_STATUSES = frozenset({"verified", "reconciled", "buyer_verified", "approved", "pass", "closed_verified"})
_PAID_STATUSES = frozenset({"paid", "settled", "disbursed"})


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _dec(value: Any) -> Optional[Decimal]:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        num = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return num if num.is_finite() and num >= 0 else None


def _round4(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _detect_source(row: Dict[str, Any]) -> Optional[str]:
    schema = _text(row.get("schema"))
    if schema in _SCHEMA_TO_SOURCE:
        return _SCHEMA_TO_SOURCE[schema]
    if row.get("resourceSpans") is not None or row.get("spanId") or row.get("span_id"):
        return "otel"
    if any(k in row for k in ("request_id", "requestId", "response_cost")):
        return "litellm"
    return "ccusage" if any(k in row for k in ("costUSD", "inputTokens", "sessionId", "session")) else None


def _normalize_item(item: Any) -> List[Dict[str, Any]]:
    if isinstance(item, list):
        return [r for entry in item for r in _normalize_item(entry)]
    if not isinstance(item, dict):
        return []
    schema = _text(item.get("schema"))
    if schema == telemetry_adapter.BATCH_SCHEMA:
        return [r for r in (item.get("observations") or []) if isinstance(r, dict)]
    if schema == telemetry_adapter.SCHEMA:
        return [item]
    for key in ("records", "observations", "rows", "data", "events"):
        if isinstance(item.get(key), list):
            return _normalize_item(item[key])
    if "resourceSpans" in item:
        rows, _, _ = telemetry_adapter._source_rows(item, "otel")
        return telemetry_adapter.normalize(rows, "otel", strict=False)["observations"]
    source = _detect_source(item)
    if source is None:
        return []
    try:
        obs = telemetry_adapter.PARSERS[source](item)
        # Preserve optional cross-source economic identity hints passed on raw OVO records
        for id_key in ("economic_operation_id", "operation_id", "request_id", "attempt_id", "charge_id"):
            if not _text(obs.get(id_key)) and _text(item.get(id_key)):
                obs[id_key] = _text(item.get(id_key))
        # Preserve optional cost/currency/tokens if supplied on raw execution-usage / task-result
        if obs.get("cost") is None and item.get("cost") not in (None, ""):
            c = _dec(item.get("cost"))
            if c is not None:
                obs["cost"] = format(c, "f")
                obs["unknown_cost"] = False
                if not _text(obs.get("currency")):
                    obs["currency"] = _text(item.get("currency") or "USD").upper()
        if obs.get("cost") is None and item.get("cost_usd") not in (None, ""):
            c = _dec(item.get("cost_usd"))
            if c is not None:
                obs["cost"] = format(c, "f")
                obs["unknown_cost"] = False
                obs["currency"] = "USD"
        return [obs]
    except ValueError:
        return []


def load_observations_from_path(path: str | Path) -> List[Dict[str, Any]]:
    target = Path(path)
    if target.is_dir():
        out: List[Dict[str, Any]] = []
        for child in sorted(target.iterdir()):
            if child.is_file() and child.suffix.lower() in (".json", ".jsonl"):
                out.extend(load_observations_from_path(child))
        return out
    if not target.is_file():
        raise ValueError("input file not found: %s" % target)
    raw = target.read_text(encoding="utf-8-sig")
    if target.suffix.lower() == ".jsonl":
        out = []
        for line in raw.splitlines():
            if line.strip():
                out.extend(_normalize_item(json.loads(line)))
        return out
    return _normalize_item(json.loads(raw))


from ._family_economics_ledger import (
    _canonical_economic_key,
    _classify_financial_record,
    _deduplicate_observations,
    _has_verified_invoice_evidence,
    load_verified_invoices,
)

def probe_local_runtime(*, since_days: Optional[int] = None, scan_all: bool = False,
                        explicit_dir: Optional[str] = None, max_files: int = 50) -> Dict[str, Any]:
    """Read-only local Codex/Claude log probe emitting aggregate non-sensitive stats."""
    discovery = discover_mod.discover(
        since_days=since_days, explicit_dir=explicit_dir, scan_all=scan_all)
    runtimes_out: List[Dict[str, Any]] = []
    totals = {k: 0 for k in ("files_discovered", "files_parsed", "sessions", "turns",
                             "exec_attempts", "failed_execs", "retry_events",
                             "input_tokens", "output_tokens")}
    for rt in discovery.runtimes:
        files = list(rt.files)
        selected = files[-max_files:] if max_files and len(files) > max_files else files
        sessions = turns = execs = failed = retries = in_tok = out_tok = 0
        models: set = set()
        for idx, file_path in enumerate(selected):
            try:
                rec = (codex_mod.parse_session(file_path, file_index=idx)
                       if rt.runtime == "codex"
                       else claude_mod.parse_session(file_path, file_index=idx))
            except OSError:
                continue
            sessions += 1
            turns += int(rec.turns or 0)
            models.update(m for m in (rec.models or []) if m)
            prev_sig: Optional[Tuple[str, str]] = None
            for ex in rec.execs:
                execs += 1
                if ex.status == "failed":
                    failed += 1
                sig = (ex.kind, ex.cmd_hash)
                if prev_sig == sig and ex.cmd_hash:
                    retries += 1
                prev_sig = sig
            if rec.tokens:
                in_tok += int(rec.tokens[-1].input_tokens or 0)
                out_tok += int(rec.tokens[-1].output_tokens or 0)
        entry = {
            "runtime": rt.runtime, "supported": rt.supported, "files_discovered": len(files),
            "files_parsed": len(selected), "sessions": sessions, "turns": turns, "exec_attempts": execs,
            "failed_execs": failed, "retry_events": retries,
            "retry_waste_ratio": round(retries / execs, 4) if execs > 0 else None,
            "cumulative_tokens_provable": rt.runtime == "codex" and (in_tok + out_tok) > 0,
            "input_tokens": in_tok, "output_tokens": out_tok, "models_seen": sorted(models)[:20], "financialized": False,
        }
        runtimes_out.append(entry)
        for k in totals:
            totals[k] += entry[k]
    return {
        "probed_at": _now_iso(), "runtimes": runtimes_out, "totals": totals,
        "financialized": False, "buyer_acceptance_verified": False,
        "boundary": ("Local runtime probe reports aggregate non-sensitive counters only; "
                     "no raw paths, prompts, commands or billing claims are included."),
    }


def _extract_product(obs: Dict[str, Any]) -> str:
    ext = obs.get("external_ids") if isinstance(obs.get("external_ids"), dict) else {}
    return next((_text(c).lower() for c in (ext.get("product"), ext.get("origin_product"), obs.get("product"))
                 if _text(c).lower() in OVO_PRODUCTS), "")


def _extract_tool(obs: Dict[str, Any]) -> str:
    ext = obs.get("external_ids") if isinstance(obs.get("external_ids"), dict) else {}
    return next((_text(c) for c in (ext.get("capability_id"), obs.get("model"), ext.get("provider_ref"), obs.get("source"))
                 if _text(c)), "unknown")


def _extract_human_effort(obs: Dict[str, Any]) -> Tuple[Decimal, Dict[str, Decimal]]:
    phases = {p: Decimal("0") for p in HUMAN_PHASES}
    raw = obs.get("human_effort_minutes")
    if isinstance(raw, dict):
        total = Decimal("0")
        for p in HUMAN_PHASES:
            val = _dec(raw.get(p))
            if val is not None:
                phases[p] = val
                total += val
        return total, phases
    hm = _dec(obs.get("human_minutes"))
    return (hm if hm is not None else Decimal("0")), phases


def _extract_attempts(obs: Dict[str, Any]) -> Tuple[int, int, int]:
    source = _text(obs.get("source"))
    prov = obs.get("provenance") if isinstance(obs.get("provenance"), dict) else {}
    if isinstance(obs.get("attempts"), dict):
        att = obs["attempts"]
        return int(att.get("count") or 0), int(att.get("retries") or 0), int(att.get("failures") or 0)
    if source == "ovo-capability-usage" and prov.get("candidate_kind") == "attempt_completed":
        retries = int(obs.get("retry_count") or 0)
        failed = 1 if _text(prov.get("execution_status")) in ("failed", "error") or _text(obs.get("error_code")) else 0
        return 1 + retries, retries, failed
    if source in ("litellm", "otel", "ovo-eval"):
        return 1, 0, (1 if _text(prov.get("run_status")) in ("ERROR", "TIMEOUT") else 0)
    return 0, 0, 0


def _acceptance_signal(obs: Dict[str, Any]) -> Optional[str]:
    source = _text(obs.get("source"))
    prov = obs.get("provenance") if isinstance(obs.get("provenance"), dict) else {}
    if source == "ovo-acceptance-record":
        v = _text(prov.get("verdict")).upper()
        return "accepted" if v == "PASS" else ("rejected" if v in ("FAIL", "REJECTED") else None)
    if source == "ovo-execution-usage":
        s = _text(prov.get("acceptance_state")).lower()
        return s if s in ("accepted", "rejected") else None
    if source == "ovo-capability-usage":
        ev = _text(prov.get("event_type")).lower()
        return "accepted" if ev == "delivery.accepted" else ("rejected" if ev == "delivery.rejected" else None)
    if source == "ovo-result-receipt":
        hr, vs = _text(prov.get("human_review")).lower(), _text(prov.get("verification_state")).lower()
        if hr == "approved" or vs in ("accepted", "verified"):
            return "accepted"
        if hr == "rejected" or vs == "rejected":
            return "rejected"
    return None


def _new_bucket() -> Dict[str, Any]:
    return {
        "tasks": {},
        "estimated_spend_usd": Decimal("0"),
        "has_usd_cost": False,
        "non_usd_estimated_spend": defaultdict(lambda: Decimal("0")),
        "claimed_spend_usd": Decimal("0"),
        "claimed_invoice_count": 0,
        "verified_spend_usd": Decimal("0"),
        "verified_invoice_count": 0,
        "disputed_spend_usd": Decimal("0"),
        "paid_spend_usd": Decimal("0"),
        "attempts": 0,
        "retries": 0,
        "failures": 0,
        "human_minutes": Decimal("0"),
        "human_phases": {p: Decimal("0") for p in HUMAN_PHASES},
        "input_tokens": 0,
        "output_tokens": 0,
        "wall_seconds": Decimal("0"),
        "observations": 0,
        "tools": {},
    }


def _summarize_bucket(name: str, b: Dict[str, Any]) -> Dict[str, Any]:
    tasks_list = list(b["tasks"].values())
    accepted = sum(1 for t in tasks_list if t["accepted"] and not t["rejected"])
    cpao = _round4(b["estimated_spend_usd"] / Decimal(accepted)) if accepted > 0 and b["has_usd_cost"] else None
    tools_summary = []
    for tool in sorted(b["tools"].values(), key=lambda x: (-x["estimated_spend_usd"], x["tool"])):
        acc = sum(1 for tid in tool["tasks"] if b["tasks"][tid]["accepted"] and not b["tasks"][tid]["rejected"])
        tools_summary.append({
            "tool": tool["tool"], "product": name, "observations": tool["observations"],
            "tasks": len(tool["tasks"]), "accepted_tasks": acc,
            "attempts": tool["attempts"], "retries": tool["retries"], "failures": tool["failures"],
            "retry_waste_ratio": round(tool["retries"] / tool["attempts"], 4) if tool["attempts"] > 0 else None,
            "input_tokens": tool["input_tokens"], "output_tokens": tool["output_tokens"],
            "wall_seconds": _round4(tool["wall_seconds"]),
            "estimated_spend_usd": _round4(tool["estimated_spend_usd"]),
        })
    return {
        "product": name, "total_tasks": len(tasks_list), "accepted_tasks": accepted,
        "rejected_tasks": sum(1 for t in tasks_list if t["rejected"]),
        "buyer_verified_tasks": sum(1 for t in tasks_list if t["buyer_verified"]),
        "observations": b["observations"],
        "estimated_spend_usd": _round4(b["estimated_spend_usd"]),
        "has_estimated_usd_cost": b["has_usd_cost"],
        "non_usd_estimated_spend": {k: _round4(v) for k, v in sorted(b["non_usd_estimated_spend"].items())},
        "claimed_spend_usd": _round4(b["claimed_spend_usd"]),
        "claimed_invoice_count": b["claimed_invoice_count"],
        "verified_spend_usd": _round4(b["verified_spend_usd"]),
        "verified_invoice_count": b["verified_invoice_count"],
        "disputed_spend_usd": _round4(b["disputed_spend_usd"]),
        "paid_spend_usd": _round4(b["paid_spend_usd"]),
        "cpao_estimated": cpao,
        "cpao_basis": "estimated_spend_usd / product_accepted_tasks (financialized=False, buyer_acceptance_verified=False)",
        "total_attempts": b["attempts"], "total_retries": b["retries"], "total_failures": b["failures"],
        "retry_waste_ratio": round(b["retries"] / b["attempts"], 4) if b["attempts"] > 0 else None,
        "human_minutes_total": _round4(b["human_minutes"]),
        "human_effort_phases": {p: _round4(b["human_phases"][p]) for p in HUMAN_PHASES},
        "input_tokens": b["input_tokens"], "output_tokens": b["output_tokens"], "wall_seconds": _round4(b["wall_seconds"]),
        "tool_value_breakdown": tools_summary,
        "financialized": False if b["verified_invoice_count"] == 0 else "mixed_see_separate_fields",
        "buyer_acceptance_verified": False,
    }


def _detect_anomalies(buckets: Dict[str, Dict[str, Any]],
                      unattributed_rows: List[Dict[str, Any]],
                      cost_spike_usd: float) -> List[Dict[str, Any]]:
    anomalies: List[Dict[str, Any]] = []
    priced_tasks: List[Tuple[str, str, Decimal]] = []
    for pname in list(OVO_PRODUCTS) + ["unattributed"]:
        for tid, ts in buckets[pname]["tasks"].items():
            if ts["has_usd_cost"] and ts["estimated_spend_usd"] > 0:
                priced_tasks.append((pname, ts["task_id"] or tid, ts["estimated_spend_usd"]))
            t_ratio = (ts["retries"] / ts["attempts"]) if ts["attempts"] > 0 else 0.0
            if not ts["accepted"] and (ts["retries"] >= 3 or (ts["retries"] >= 2 and t_ratio >= 0.5)):
                anomalies.append({
                    "code": "high_retry_zero_acceptance_loop", "severity": "high",
                    "product": pname, "task_id": ts["task_id"] or tid,
                    "detail": "task incurred %d retries across %d attempts with zero acceptance" % (ts["retries"], ts["attempts"]),
                    "evidence": {"attempts": ts["attempts"], "retries": ts["retries"], "retry_waste_ratio": round(t_ratio, 4)},
                })
    median_spend = (
        Decimal(str(statistics.median([float(c) for _, _, c in priced_tasks])))
        if len(priced_tasks) >= 3 else Decimal("0")
    )
    spike_floor = Decimal(str(cost_spike_usd))
    for pname, tid, spend in priced_tasks:
        if spend >= spike_floor or (median_spend > 0 and spend > median_spend * Decimal("2.5") and spend >= Decimal("0.50")):
            anomalies.append({
                "code": "cost_spike", "severity": "high" if spend >= spike_floor else "medium",
                "product": pname, "task_id": tid,
                "detail": "estimated task spend $%.4f exceeds spike threshold" % float(spend),
                "evidence": {
                    "estimated_spend_usd": _round4(spend),
                    "median_task_spend_usd": _round4(median_spend) if median_spend > 0 else None,
                    "threshold_usd": cost_spike_usd,
                },
            })
    if unattributed_rows:
        total_unattr = sum(
            Decimal(str(r.get("estimated_spend_usd") or r.get("verified_spend_usd") or r.get("claimed_spend_usd") or 0))
            for r in unattributed_rows
        )
        anomalies.append({
            "code": "unattributed_spend", "severity": "medium", "product": "unattributed", "task_id": None,
            "detail": "%d spend observation(s) totaling $%.4f lack product or task attribution"
                      % (len(unattributed_rows), float(total_unattr)),
            "evidence": {"count": len(unattributed_rows), "total_usd": _round4(total_unattr),
                         "samples": unattributed_rows[:5]},
        })
    return anomalies


def analyze_family_economics(
    records: Sequence[Any] = (),
    *,
    verified_invoices: Sequence[Dict[str, Any]] = (),
    include_local_runtime: bool = False,
    local_runtime_days: Optional[int] = None,
    local_runtime_dir: Optional[str] = None,
    cost_spike_usd: float = 5.0,
) -> Dict[str, Any]:
    """Aggregate task economics across all 5 OVO products with cross-source dedup & strict grain separation."""
    raw_observations = _normalize_item(list(records))
    observations, dedup_stats = _deduplicate_observations(raw_observations)

    trace_index: Dict[str, Tuple[str, str]] = {}
    run_index: Dict[str, Tuple[str, str]] = {}
    task_product: Dict[str, str] = {}
    tasks_with_detail_cost: set = set()
    tasks_with_detail_tokens: set = set()

    for obs in observations:
        product, task_id = _extract_product(obs), _text(obs.get("task_id"))
        if product and task_id:
            task_product[task_id] = product
            if _text(obs.get("run_id")):
                run_index[_text(obs.get("run_id"))] = (product, task_id)
            if _text(obs.get("trace_id")):
                trace_index[_text(obs.get("trace_id"))] = (product, task_id)
        src = _text(obs.get("source"))
        if task_id and src in _DETAIL_COST_SOURCES:
            if _dec(obs.get("cost")) is not None:
                tasks_with_detail_cost.add(task_id)
            if int(obs.get("input_tokens") or 0) > 0 or int(obs.get("output_tokens") or 0) > 0:
                tasks_with_detail_tokens.add(task_id)

    buckets: Dict[str, Dict[str, Any]] = {p: _new_bucket() for p in list(OVO_PRODUCTS) + ["unattributed"]}
    unattributed_rows: List[Dict[str, Any]] = []

    for idx, obs in enumerate(observations):
        product = _extract_product(obs)
        task_id, run_id, trace_id = _text(obs.get("task_id")), _text(obs.get("run_id")), _text(obs.get("trace_id"))
        if not product and task_id in task_product:
            product = task_product[task_id]
        if (not product or not task_id) and run_id in run_index:
            product, task_id = product or run_index[run_id][0], task_id or run_index[run_id][1]
        if (not product or not task_id) and trace_id in trace_index:
            product, task_id = product or trace_index[trace_id][0], task_id or trace_index[trace_id][1]
        bkey = product if product in OVO_PRODUCTS else "unattributed"
        b = buckets[bkey]
        b["observations"] += 1

        eff_task = task_id or ("_unattributed_obs_%d" % idx)
        ts = b["tasks"].setdefault(eff_task, {
            "task_id": task_id, "explicit": bool(task_id), "estimated_spend_usd": Decimal("0"),
            "has_usd_cost": False, "attempts": 0, "retries": 0, "failures": 0,
            "human_minutes": Decimal("0"), "accepted": False, "rejected": False, "buyer_verified": False,
        })

        src = _text(obs.get("source"))
        suppress_summary_cost = bool(task_id and src in _SUMMARY_SOURCES and task_id in tasks_with_detail_cost)
        suppress_summary_tokens = bool(task_id and src in _SUMMARY_SOURCES and task_id in tasks_with_detail_tokens)

        cost_dec, ccy = _dec(obs.get("cost")), _text(obs.get("currency")).upper()
        if cost_dec is not None:
            if suppress_summary_cost:
                dedup_stats["summary_detail_overlaps_suppressed"] += 1
            elif ccy in ("USD", ""):
                b["estimated_spend_usd"] += cost_dec
                b["has_usd_cost"] = True
                ts["estimated_spend_usd"] += cost_dec
                ts["has_usd_cost"] = True
                if (bkey == "unattributed" or not task_id) and cost_dec > 0:
                    unattributed_rows.append({
                        "product": bkey, "task_id": task_id or None, "source": src,
                        "source_record_id": _text(obs.get("source_record_id")), "estimated_spend_usd": _round4(cost_dec),
                    })
            else:
                b["non_usd_estimated_spend"][ccy] += cost_dec

        att, ret, fail = _extract_attempts(obs)
        b["attempts"], b["retries"], b["failures"] = b["attempts"] + att, b["retries"] + ret, b["failures"] + fail
        ts["attempts"], ts["retries"], ts["failures"] = ts["attempts"] + att, ts["retries"] + ret, ts["failures"] + fail
        hm, phases = _extract_human_effort(obs)
        b["human_minutes"] += hm
        ts["human_minutes"] += hm
        for p in HUMAN_PHASES:
            b["human_phases"][p] += phases[p]

        in_tok = 0 if suppress_summary_tokens else int(obs.get("input_tokens") or 0)
        out_tok = 0 if suppress_summary_tokens else int(obs.get("output_tokens") or 0)
        wall = _dec(obs.get("wall_seconds")) or Decimal("0")
        b["input_tokens"], b["output_tokens"], b["wall_seconds"] = b["input_tokens"] + in_tok, b["output_tokens"] + out_tok, b["wall_seconds"] + wall

        sig = obs.get("_merged_acceptance_signal") or _acceptance_signal(obs)
        if sig == "rejected":
            ts["rejected"], ts["accepted"] = True, False
        elif sig == "accepted" and not ts["rejected"]:
            ts["accepted"] = True

        tname = _extract_tool(obs)
        tool = b["tools"].setdefault(tname, {
            "tool": tname, "product": bkey, "observations": 0, "tasks": set(), "attempts": 0, "retries": 0,
            "failures": 0, "input_tokens": 0, "output_tokens": 0, "wall_seconds": Decimal("0"), "estimated_spend_usd": Decimal("0"),
        })
        tool["observations"] += 1
        tool["tasks"].add(eff_task)
        tool["attempts"], tool["retries"], tool["failures"] = tool["attempts"] + att, tool["retries"] + ret, tool["failures"] + fail
        tool["input_tokens"], tool["output_tokens"], tool["wall_seconds"] = tool["input_tokens"] + in_tok, tool["output_tokens"] + out_tok, tool["wall_seconds"] + wall
        if cost_dec is not None and not suppress_summary_cost and ccy in ("USD", ""):
            tool["estimated_spend_usd"] += cost_dec

    # Classify and aggregate financial evidence records strictly by monetary concept (FIX-02)
    classified_fin: List[Dict[str, Any]] = []
    for idx_inv, raw_inv in enumerate(verified_invoices):
        if not isinstance(raw_inv, dict):
            continue
        if raw_inv.get("amount_category") in ("claimed", "verified", "disputed", "paid") and "verification_status" in raw_inv:
            classified_fin.append(raw_inv)
        else:
            classified_fin.extend(_classify_financial_record(raw_inv, "invoice-%d" % idx_inv))

    for fin_rec in classified_fin:
        amt = _dec(fin_rec.get("amount") if fin_rec.get("amount") is not None else fin_rec.get("amount_usd"))
        if amt is None or _text(fin_rec.get("currency")).upper() != "USD":
            continue
        prod = _text(fin_rec.get("product")).lower()
        key = prod if prod in OVO_PRODUCTS else "unattributed"
        cat = _text(fin_rec.get("amount_category")).lower()
        if cat == "verified" and fin_rec.get("financialized") is True:
            buckets[key]["verified_spend_usd"] += amt
            buckets[key]["verified_invoice_count"] += 1
            if key == "unattributed" and amt > 0:
                unattributed_rows.append({
                    "product": "unattributed", "task_id": _text(fin_rec.get("task_id")) or None,
                    "source": "verified_invoice", "source_record_id": _text(fin_rec.get("invoice_ref")),
                    "verified_spend_usd": _round4(amt),
                })
        elif cat == "claimed":
            buckets[key]["claimed_spend_usd"] += amt
            buckets[key]["claimed_invoice_count"] += 1
        elif cat == "disputed":
            buckets[key]["disputed_spend_usd"] += amt
        elif cat == "paid":
            buckets[key]["paid_spend_usd"] += amt

    by_product = {p: _summarize_bucket(p, buckets[p]) for p in OVO_PRODUCTS}
    unattr_summary = _summarize_bucket("unattributed", buckets["unattributed"])
    all_b = list(buckets.values())
    fam_tasks = sum(len(b["tasks"]) for b in all_b)
    fam_acc = sum(sum(1 for t in b["tasks"].values() if t["accepted"] and not t["rejected"]) for b in all_b)
    fam_est = sum((b["estimated_spend_usd"] for b in all_b), Decimal("0"))
    fam_has_usd = any(b["has_usd_cost"] for b in all_b)
    fam_att, fam_ret = sum(b["attempts"] for b in all_b), sum(b["retries"] for b in all_b)
    fam_tools = [t for p in OVO_PRODUCTS for t in by_product[p]["tool_value_breakdown"]] + unattr_summary["tool_value_breakdown"]

    return {
        "schema": SCHEMA,
        "generated_at": _now_iso(),
        "products": by_product,
        "unattributed": unattr_summary,
        "family": {
            "total_tasks": fam_tasks,
            "accepted_tasks": fam_acc,
            "buyer_verified_tasks": 0,
            "estimated_spend_usd": _round4(fam_est),
            "has_estimated_usd_cost": fam_has_usd,
            "claimed_spend_usd": _round4(sum((b["claimed_spend_usd"] for b in all_b), Decimal("0"))),
            "claimed_invoice_count": sum(b["claimed_invoice_count"] for b in all_b),
            "verified_spend_usd": _round4(sum((b["verified_spend_usd"] for b in all_b), Decimal("0"))),
            "verified_invoice_count": sum(b["verified_invoice_count"] for b in all_b),
            "disputed_spend_usd": _round4(sum((b["disputed_spend_usd"] for b in all_b), Decimal("0"))),
            "paid_spend_usd": _round4(sum((b["paid_spend_usd"] for b in all_b), Decimal("0"))),
            "cpao_estimated": _round4(fam_est / Decimal(fam_acc)) if fam_acc > 0 and fam_has_usd else None,
            "total_attempts": fam_att,
            "total_retries": fam_ret,
            "total_failures": sum(b["failures"] for b in all_b),
            "retry_waste_ratio": round(fam_ret / fam_att, 4) if fam_att > 0 else None,
            "human_minutes_total": _round4(sum((b["human_minutes"] for b in all_b), Decimal("0"))),
            "human_effort_phases": {p: _round4(sum((b["human_phases"][p] for b in all_b), Decimal("0"))) for p in HUMAN_PHASES},
            "tool_value_breakdown": fam_tools,
        },
        "deduplication": dedup_stats,
        "anomalies": _detect_anomalies(buckets, unattributed_rows, cost_spike_usd),
        "local_runtime": (probe_local_runtime(since_days=local_runtime_days, explicit_dir=local_runtime_dir)
                          if include_local_runtime else None),
        "grain_discipline": {
            "telemetry_financialized": False,
            "verified_invoices_separate": True,
            "claimed_separate_from_verified": True,
            "disputed_and_paid_separate": True,
            "cross_source_dedup_enabled": True,
            "buyer_acceptance_verified": False,
        },
        "boundary": BOUNDARY,
    }


from .first_party_period import analyze_first_party_period  # noqa: F401,E402


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="verovo family-economics")
    parser.add_argument("--first-party-case", default=None)
    parser.add_argument("--proof-out", default=None)
    parser.add_argument("--by", default=None)
    parser.add_argument("--classification", choices=("private", "synthetic"), default="private")
    parser.add_argument("--input", dest="inputs", action="append", default=[])
    parser.add_argument("--verified-invoice", dest="invoices", action="append", default=[])
    parser.add_argument("--local-runtime", action="store_true")
    parser.add_argument("--local-days", type=int, default=None)
    parser.add_argument("--local-dir", default=None)
    parser.add_argument("--cost-spike-usd", type=float, default=5.0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.first_party_case:
        case = json.loads(Path(args.first_party_case).read_text(encoding="utf-8"))
        report = analyze_first_party_period(case)
        proof = None
        if args.proof_out:
            from . import proof_export
            proof = proof_export.export_first_party_proof(
                case, args.proof_out, by=args.by or "", classification=args.classification)
        payload = {"report": report, "proof": proof} if proof else report
        rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered, encoding="utf-8")
        sys.stdout.write(rendered)
        return 0
    records: List[Dict[str, Any]] = []
    for raw_in in args.inputs:
        records.extend(load_observations_from_path(raw_in))
    invoices = load_verified_invoices(args.invoices) if args.invoices else []
    report = analyze_family_economics(
        records, verified_invoices=invoices,
        include_local_runtime=args.local_runtime,
        local_runtime_days=args.local_days,
        local_runtime_dir=args.local_dir,
        cost_spike_usd=args.cost_spike_usd,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
