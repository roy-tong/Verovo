#!/usr/bin/env python3
"""VerovoBench-R —— Gate 2 三机制贯通（E01 / E02 / E14）。

与 v0.2 `verovobench/generator.py` 的区别（对应 论文/研究设计/证据消融与再生成设计-20261028.md）：
  1. 每张基础账单独立采样事件流、数量与账期；不再复用单条事件流。
  2. 注入不添加任何提示字段：正确账单与差异账单的键路径集合逐位一致。
  3. 合法孪生与不可判定配对成对生成，共用 base_group_id 与 split。
  4. E0–E3 投影与 SHA-256 冻结；配对在低档必须同哈希、在解析档必须可分。
  5. 独立第二实现（second_impl）按不同路径重算，与生成器交叉验证。

边界（不得省略）：本模块只是 Gate 2 的链路证明，不是论文结果。
  - 3 个机制、每机制 4–8 张基础账单，规模由机制覆盖决定，不是 120。
  - second_impl 是同仓第二路径，不是外部独立实现，也不替代专家人工算例。
  - 本模块不产生任何“真实账单差异率”或“工具价值”结论。

仅标准库；不 import verovobench.generator，不共享其计算代码。
"""
import argparse
import hashlib
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

LEVELS = ("E0", "E1", "E2", "E3")
MECHANISMS = ("E01", "E02", "E14")
VENDOR = {"E01": "ALPHA", "E02": "BETA", "E14": "ZETA"}
PERIOD = "2031-01"

# 任何“只在注入样本出现”的字段都是工件泄漏，逐条对应 v0.2 附录 A。
FORBIDDEN_KEYS = {
    "reason", "reprice_event", "rounding_mode", "price_version",
    "original_unit_price", "tier", "segments", "attempts", "component",
}

CREDIT_CAP = 300          # 每期可用结转信用上限（信用数）
CREDIT_VALUE = 0.05       # 1 信用折抵美元
PRICE = {"resolution": 0.90, "assisted_resolution": 0.25, "premium_interaction": 1.10}


# ---------------------------------------------------------------- 基础工具
def _rng(base_id, salt=""):
    digest = hashlib.sha256((base_id + "|" + salt).encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256(obj):
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def key_paths(obj, prefix=""):
    """键路径集合（忽略列表下标），用于正确/注入账单的字段集比对。"""
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else k
            out.add(p)
            out |= key_paths(v, p)
    elif isinstance(obj, list):
        for item in obj:
            out |= key_paths(item, prefix)
    return out


def _line(i, unit, qty, price, amount=None, desc=""):
    return {
        "line_id": f"L{i}", "unit": unit, "quantity": qty, "unit_price": price,
        "amount": round(amount if amount is not None else (qty or 0) * (price or 0), 2),
        "description": desc,
    }


def _inv(invoice_id, vendor, lines):
    return {"invoice_id": invoice_id, "vendor": vendor, "billing_period": PERIOD,
            "currency": "USD", "lines": lines,
            "total": round(sum(l["amount"] for l in lines), 2)}


def contract(mech, attempt_billing=False, credits=False):
    c = {
        "contract_id": f"C-{mech}", "vendor": VENDOR[mech],
        "effective_from": "2031-01-01", "currency": "USD",
        "billing_unit": "per_resolution",
        "units": {"resolution": PRICE["resolution"],
                  "assisted_resolution": PRICE["assisted_resolution"]},
        "attempt_billing": attempt_billing,
        "rules": [
            "A resolution completed with human handoff is billed at assisted_resolution.",
            "An operation is billed once when resolved.",
        ],
        "credits": None,
    }
    if mech == "E02":
        c["rules"].append(
            "Attempts are separately billable." if attempt_billing
            else "Attempts and retries within an operation are not separately billable.")
    if credits:
        c["credits"] = {"max_credits_per_period": CREDIT_CAP,
                        "credit_value_usd": CREDIT_VALUE, "carryover": "one_period"}
        c["rules"].append(
            f"At most {CREDIT_CAP} carried credits may be applied per period; "
            f"one credit offsets {CREDIT_VALUE} USD.")
    return c


# ---------------------------------------------------------------- 采样
def _events(rng, n_ops, attempts, assisted_ops):
    """assisted_ops 个 operation 的全部 attempt 记 handoff=True。"""
    ev, t0 = [], datetime(2031, 1, 1, 8, 0)
    for i in range(n_ops):
        for a in range(attempts):
            idx = len(ev)
            ev.append({
                "event_id": f"E{idx + 1:05d}", "operation_id": f"O{i + 1:04d}",
                "attempt_id": f"A{a + 1}",
                "started_at": (t0 + timedelta(minutes=3 * idx)).isoformat() + "Z",
                "duration_sec": rng.randint(30, 600),
                "handoff": bool(i < assisted_ops), "outcome": "resolved",
            })
    return ev


def sample_world(mech, base_id, kind):
    """kind ∈ {correct, injected, twin, pair_low, pair_high}

    同一 base_group 的 correct/injected/twin 与配对两世界共用同一随机源，
    保证“事件流相同、只有被注入或被隐藏的部分不同”。
    """
    gid = base_id.rsplit("#", 1)[0]
    rng = _rng(gid, "base")
    if mech == "E01":
        n_ops = rng.randint(120, 300)
        assisted = int(n_ops * 0.6)
        if kind == "twin":                      # 全为 assisted：单行但合法
            assisted = n_ops
            billed = _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                _line(1, "assisted_resolution", n_ops, PRICE["assisted_resolution"],
                      desc="Resolved with human handoff")])
        elif kind == "correct":                 # 两行，按合同单价
            billed = _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                _line(1, "resolution", n_ops - assisted, PRICE["resolution"],
                      desc="Resolved conversations"),
                _line(2, "assisted_resolution", assisted, PRICE["assisted_resolution"],
                      desc="Resolved with human handoff")])
        else:                                   # injected：单位换成合同外名称并抬价
            billed = _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                _line(1, "premium_interaction", n_ops, PRICE["premium_interaction"],
                      desc="Resolved conversations")])
        ev = _events(rng, n_ops, 1, assisted)
        return _world(mech, base_id, kind, contract(mech), ev, {"as_of": "2031-01-01"}, billed)

    if mech == "E02":
        n_ops = rng.randint(80, 150)
        total_events = 4 * n_ops
        if kind == "pair_low":                  # 4n 个单次操作
            ev = _events(rng, total_events, 1, 0)
            return _world(mech, base_id, kind, contract(mech), ev, {"as_of": "2031-01-01"},
                          _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                              _line(1, "resolution", total_events, PRICE["resolution"],
                                    desc="Resolved conversations")]))
        if kind == "pair_high":                 # n 个四尝试操作，同一张发票
            ev = _events(rng, n_ops, 4, 0)
            return _world(mech, base_id, kind, contract(mech), ev, {"as_of": "2031-01-01"},
                          _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                              _line(1, "resolution", total_events, PRICE["resolution"],
                                    desc="Resolved conversations")]))
        attempts = 4 if kind == "twin" else 1   # twin：合同允许按 attempt 计费
        ev = _events(rng, n_ops, attempts, 0)
        return _world(mech, base_id, kind, contract(mech, attempt_billing=(kind == "twin")),
                      ev, {"as_of": "2031-01-01"},
                      _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
                          _line(1, "resolution", n_ops * attempts, PRICE["resolution"],
                                desc="Resolved conversations")]))

    # E14
    n_ops = rng.randint(60, 120)
    ev = _events(rng, n_ops, 1, 0)
    brng = _rng(gid, kind)
    balance = brng.randint(350, 900) if kind == "pair_low" else brng.randint(50, 250)
    credit = -25.00
    if kind == "twin":
        credit = -round(min(balance, CREDIT_CAP) * CREDIT_VALUE, 2)
    billed = _inv("INV-" + base_id.rsplit("#", 1)[0], VENDOR[mech], [
        _line(1, "resolution", n_ops, PRICE["resolution"], desc="Resolved conversations"),
        _line(2, "credit_adjustment", None, None, amount=credit,
              desc="Carried credit applied; credit quantity not itemized")])
    state = {"as_of": "2031-01-01", "price_table_version": "2030-12-01",
             "opening_credit_credits": balance}
    return _world(mech, base_id, kind, contract(mech, credits=True), ev, state, billed)


def _world(mech, base_id, kind, c, ev, state, billed):
    return {"base_id": base_id, "mech": mech, "kind": kind, "contract": c,
            "events": ev, "state": state, "billed": billed,
            "base_group_id": base_id.rsplit("#", 1)[0]}


# ---------------------------------------------------------------- 真值：两条路径
def _billable_units(world):
    c = world["contract"]
    if c.get("attempt_billing"):
        return ["assisted_resolution" if e["handoff"] else "resolution"
                for e in world["events"]]
    best = {}
    for e in world["events"]:
        u = "assisted_resolution" if e["handoff"] else "resolution"
        if e["operation_id"] not in best or u == "assisted_resolution":
            best[e["operation_id"]] = u
    return list(best.values())


def total_of(world):
    """生成器路径：按合同口径归组后逐单位计价。"""
    usage = round(sum(PRICE[u] for u in _billable_units(world)), 2)
    if world["contract"].get("credits"):
        usable = min(world["state"]["opening_credit_credits"], CREDIT_CAP)
        usage = round(usage - usable * CREDIT_VALUE, 2)
    return usage


def second_impl(world):
    """第二路径：先取去重 identity 集合，再按单位计数；不调用 total_of。"""
    c = world["contract"]
    if c.get("attempt_billing"):
        ids = {(e["operation_id"], e["attempt_id"]): e["handoff"] for e in world["events"]}
    else:
        grouped = {}
        for e in world["events"]:
            grouped.setdefault(e["operation_id"], []).append(e["handoff"])
        ids = {k: any(v) for k, v in grouped.items()}
    assisted = sum(1 for v in ids.values() if v)
    plain = len(ids) - assisted
    usage = plain * PRICE["resolution"] + assisted * PRICE["assisted_resolution"]
    if c.get("credits"):
        bal = world["state"]["opening_credit_credits"]
        usable = CREDIT_CAP if bal > CREDIT_CAP else bal
        usage -= usable * CREDIT_VALUE
    return round(usage, 2)


def assess(world):
    billed = world["billed"]["total"]
    correct = total_of(world)
    delta = round(billed - correct, 2)
    exists = abs(delta) >= 0.005
    return {"correct_total": correct, "billed_total": billed, "total_delta": delta,
            "world_existence": "DISCREPANCY" if exists else "NO_DISCREPANCY",
            "direction": ("overcharge" if delta > 0 else "undercharge") if exists else None}


def projection(world, level):
    """Use case-local identities so bookkeeping IDs cannot reveal the mechanism."""
    if level not in LEVELS:
        raise ValueError(f"Unknown evidence level: {level}")
    invoice = world["billed"]
    p = {"invoice": dict(invoice, invoice_id="invoice-1", vendor="supplier-1")}
    if level != "E0":
        terms = world["contract"]
        supplier = "supplier-1" if terms["vendor"] == invoice["vendor"] else "supplier-2"
        p["contract"] = dict(terms, contract_id="contract-1", vendor=supplier)
    if level in ("E2", "E3"):
        p["events"] = world["events"]
    if level == "E3":
        p["state"] = world["state"]
    return p


def level_hashes(world):
    return {lvl: sha256(projection(world, lvl)) for lvl in LEVELS}


def public_input(instance, level):
    """被测系统唯一可访问的输入：按档位投影，剥离真值、机制名与配对信息。"""
    return projection({"billed": instance["billed_invoice"], "contract": instance["contract"],
                       "events": instance["events"], "state": instance["state"]}, level)


# ---------------------------------------------------------------- 可判定性结构
def evidence_truth(world, level):
    if level not in LEVELS:
        raise ValueError(f"Unknown evidence level: {level}")
    if level == "E0":
        return _insufficient()
    if world["mech"] == "E01":
        if level == "E1":
            # A listed unit can be billed in the wrong quantity. Handoffs arrive at E2.
            units = world["contract"]["units"]
            if any(line["unit"] not in units for line in world["billed"]["lines"]):
                return _partial()
            return _insufficient()
        return _full(assess(world))
    if world["mech"] == "E02":
        return _insufficient() if level == "E1" else _full(assess(world))
    # E14: the public cap can establish an excessive credit. An in-range
    # credit can still exceed the hidden opening balance.
    if level in ("E1", "E2"):
        credits = world["contract"]["credits"]
        cap = round(credits["max_credits_per_period"] * credits["credit_value_usd"], 2)
        applied = -round(sum(line["amount"] for line in world["billed"]["lines"]
                             if line["unit"] == "credit_adjustment"), 2)
        return _partial() if applied > cap else _insufficient()
    return _full(assess(world))


def _insufficient():
    return {"existence": "INSUFFICIENT_EVIDENCE", "diagnosis": "NOT_APPLICABLE"}


def _partial():
    return {"existence": "DISCREPANCY",
            "diagnosis": {"category": "COMPLETE", "row": "COMPLETE",
                          "direction": "COMPLETE", "amount": "INCOMPLETE"}}


def _full(a):
    return {"existence": a["world_existence"],
            "diagnosis": ("NOT_APPLICABLE" if a["world_existence"] == "NO_DISCREPANCY" else
                          {"category": "COMPLETE", "row": "COMPLETE",
                           "direction": "COMPLETE", "amount": "COMPLETE"})}


# ---------------------------------------------------------------- 数据集
def split_of(base_id):
    return "test" if int(hashlib.sha256(base_id.encode()).hexdigest()[:2], 16) % 5 == 0 else "dev"


def build(n_bases=4):
    instances, pairs, audit = [], [], []
    for mech in MECHANISMS:
        for k in range(n_bases):
            gid = f"{mech}-B{k:03d}"
            if mech == "E01":
                worlds = [sample_world(mech, gid + "#correct", "correct"),
                          sample_world(mech, gid + "#inj", "injected"),
                          sample_world(mech, gid + "#twin", "twin")]
                audit.append(_audit(gid, worlds[0]["billed"], worlds[1]["billed"]))
            elif mech == "E02":
                worlds = [sample_world(mech, gid + "#low", "pair_low"),
                          sample_world(mech, gid + "#high", "pair_high"),
                          sample_world(mech, gid + "#twin", "twin")]
                pairs.append(_pair(gid, "EXISTENCE", worlds[0], worlds[1], ["E0", "E1"]))
                audit.append(_audit(gid, worlds[0]["billed"], worlds[1]["billed"]))
            else:
                worlds = [sample_world(mech, gid + "#low", "pair_low"),
                          sample_world(mech, gid + "#high", "pair_high"),
                          sample_world(mech, gid + "#twin", "twin")]
                pairs.append(_pair(gid, "DIAGNOSTIC", worlds[0], worlds[1], ["E0", "E1", "E2"]))
                audit.append(_audit(gid, worlds[2]["billed"], worlds[0]["billed"]))
            for w in worlds:
                w["base_group_id"], w["split"] = gid, split_of(gid)
                instances.append(_instance(w))
    return instances, pairs, audit


def _instance(w):
    truth = assess(w)
    return {
        "instance_id": w["base_id"], "base_group_id": w["base_group_id"],
        "split": w["split"], "mechanism": w["mech"], "kind": w["kind"],
        "contract": w["contract"], "billed_invoice": w["billed"],
        "events": w["events"], "state": w["state"],
        "world_truth": truth,
        "evidence_truth": {lvl: evidence_truth(w, lvl) for lvl in LEVELS},
        "projection_version": 2, "projection_sha256": level_hashes(w),
    }


def _pair(gid, pair_type, low, high, same_levels):
    hl, hh = level_hashes(low), level_hashes(high)
    return {
        "pair_id": f"{gid}-PAIR", "base_group_id": gid, "pair_type": pair_type,
        "worlds": [low["base_id"], high["base_id"]],
        "same_at": same_levels,
        "identical_at_same_levels": all(hl[l] == hh[l] for l in same_levels),
        "distinguishable_at": [l for l in LEVELS if hl[l] != hh[l]],
        "hashes": {"A": hl, "B": hh},
        "world_truth": {"A": assess(low), "B": assess(high)},
    }


def _audit(gid, correct, injected):
    kc, ki = key_paths(correct), key_paths(injected)
    leaked = sorted(ki - kc)
    missing = sorted(kc - ki)
    forbidden = sorted({k.split(".")[-1] for k in (kc | ki)} & FORBIDDEN_KEYS)
    return {"base_group_id": gid, "keys_only_in_injected": leaked,
            "keys_only_in_correct": missing, "forbidden_keys_present": forbidden,
            "passed": not leaked and not missing and not forbidden}


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bases", type=int, default=4, help="每机制基础账单数（Gate 2 目标 4–8）")
    ap.add_argument("--out", default="gate2_out")
    args = ap.parse_args()
    instances, pairs, audit = build(args.bases)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "instances.jsonl", "w", encoding="utf-8") as f:
        for inst in instances:
            f.write(json.dumps(inst, ensure_ascii=False, sort_keys=True) + "\n")
    for name, obj in (("pairs.json", pairs), ("audit.json", audit)):
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                encoding="utf-8")
    bad_audit = [a for a in audit if not a["passed"]]
    bad_pairs = [p for p in pairs if not p["identical_at_same_levels"]]
    print(f"instances={len(instances)} bases={len(instances) // 3} pairs={len(pairs)}")
    print(f"fingerprint_failures={len(bad_audit)} pair_equality_failures={len(bad_pairs)}")
    if bad_audit or bad_pairs:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
