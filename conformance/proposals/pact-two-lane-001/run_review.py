#!/usr/bin/env python3
"""Joint-review sample runner: PACT exact authorization vs Verovo billing claim.

status: proposed_for_joint_review
Not an agreed PACT/Verovo standard; pending PACT author review (Balanov).

Python standard library only, deterministic (never reads wall-clock time).

Usage:
  python3 run_review.py                    # print deterministic JSON
  python3 run_review.py --format markdown  # print Markdown review tables
  python3 run_review.py --check            # compare JSON with expected_output.json
"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent

DIGEST_KEY = {
    "offer": "offer_digest",
    "consent": "consent_digest",
    "commit": "commit_digest",
    "receipt": "receipt_digest",
}

STATUS = "proposed_for_joint_review"
NOTICE = "Not an agreed PACT/Verovo standard; pending PACT author review (Balanov)."

REASON_CODE_MAPPING = [
    {
        "pact_reason_code": "missing_consent",
        "illustrative_scenario": "missing_consent_amounts_equal",
        "authorization_verdict": "UNPROVABLE",
        "billing_claim_rule": (
            "Checked independently of consent: PASS on billing accuracy iff settled == owed "
            "and both amounts are trustworthy; otherwise FAIL (deviation) or UNPROVABLE "
            "(missing owed/trusted settled amount). Never netted into an authorization pass."
        ),
        "rationale": (
            "Without a consent record, buyer approval of the offer is unproven, not disproven. "
            "Amount arithmetic on available receipt/quote figures can still be reported, but "
            "authorization stays UNPROVABLE."
        ),
        "open_questions": (
            "Balanov reads missing_consent as a contract/authorization-policy finding rather than "
            "missing evidence. Does PACT want UNPROVABLE on the authorization claim to coexist with "
            "a separate control/policy FAIL flag (proposed: policy_flag=missing_consent, never "
            "netted into the money claim)?"
        ),
        "review_status": STATUS,
    },
    {
        "pact_reason_code": "digest_mismatch",
        "illustrative_scenario": "tampered_receipt_digest_and_amount_mismatch",
        "authorization_verdict": "UNPROVABLE",
        "billing_claim_rule": (
            "UNPROVABLE on the broken receipt amount unless an independent settlement record "
            "supplies a trustworthy settled amount; with independent PSP evidence, billing "
            "amount checks can still PASS/FAIL while authorization stays UNPROVABLE."
        ),
        "rationale": (
            "Hash non-equality itself is demonstrable (the digest-integrity check is FAIL), but "
            "any conclusion depending on the broken step/chain link is UNPROVABLE. In official "
            "PACT verifyTrail, tampered.json emits digest_mismatch AND amount_mismatch together."
        ),
        "open_questions": (
            "Does PACT distinguish which step's digest broke and retain independently sourced "
            "facts (PSP statement, delivery log) alongside rejection, or discard all step fields?"
        ),
        "review_status": STATUS,
    },
    {
        "pact_reason_code": "offer_expired",
        "illustrative_scenario": "offer_expired_at_verification_committed_before_expiry",
        "authorization_verdict": (
            "FAIL only if trustworthy commit.at > expires_at (proposed commit-time rule); "
            "UNPROVABLE / review-needed when PACT flags expiry at verification time but commit "
            "occurred before expires_at"
        ),
        "billing_claim_rule": (
            "Independent of offer expiry: owed vs settled still checked on amount facts."
        ),
        "rationale": (
            "PACT SPEC and pact.mjs check expires_at against verification time (now), so an "
            "offer committed before expiry but audited after expiry fails offer_expired. "
            "Verovo authorization semantics usually care whether the payment was authorized "
            "at commit time; verifier wall-clock time is an external clock assumption."
        ),
        "open_questions": (
            "Should Verovo treat verification-time expiry (PACT current rule) as an authorization "
            "FAIL or UNPROVABLE, or evaluate commit.at against expires_at (proposal) and record "
            "verification-time expiry as a separate note? Commit-time mapping is a proposal, not "
            "established truth."
        ),
        "review_status": STATUS,
    },
    {
        "pact_reason_code": "policy_max_amount",
        "illustrative_scenario": "policy_max_amount_exceeded_exact_amount_match",
        "authorization_verdict": (
            "PASS on exact amount+consent match (quote == settled, consent bound), with a "
            "separate policy_limit verdict FAIL; combined policy+authorization rollup left open"
        ),
        "billing_claim_rule": (
            "Independent: a verifier policy cap on quote does not by itself change what was "
            "owed under delivery/pricing rules. Billing compares owed vs settled."
        ),
        "rationale": (
            "PACT SPEC §5: policy is supplied by the verifier, never by the trail, and "
            "policy_max_amount compares quoted total against max_amount (not settled amount). "
            "A policy-cap breach is a policy/control rule violation, distinct from exact quote "
            "authorization when the buyer explicitly consented to the quote."
        ),
        "open_questions": (
            "Is policy cap part of 'authorization' in Verovo lanes or a third control/policy "
            "axis? Also, who vouches for verifier-supplied policy provenance when it is external "
            "to the content-addressed trail? Marked as proposal to review, not established truth."
        ),
        "review_status": STATUS,
    },
    {
        "pact_reason_code": "amount_mismatch",
        "illustrative_scenario": "undercharge_099_pure_amount_mismatch",
        "authorization_verdict": (
            "FAIL when quote/receipt amounts and links are trustworthy (both over-settlement "
            "and under-settlement fail exact match); UNPROVABLE instead if a digest/chain break "
            "makes the compared amounts untrustworthy"
        ),
        "billing_claim_rule": (
            "Checked separately against owed amount: gross_overcharge = max(0, settled - owed), "
            "undercharge_offset = max(0, owed - settled), net_claim floored at 0 only in this "
            "billing lane. Authorization is never netted."
        ),
        "rationale": (
            "An undercharge (settled < quote) fails exact authorization just like an overcharge. "
            "It reduces only the net billing claim ($1.98 - $0.99 = $0.99 in Case B) while "
            "remaining visible in the trail."
        ),
        "open_questions": (
            "PACT compares offerTotal vs settled with a 0.005 float tolerance; exact authorization "
            "in this sample uses exact Decimal equality. Which minor-unit / rounding rule should "
            "both sides pin? Also: does PACT retain verified component discrepancies alongside "
            "amount_mismatch?"
        ),
        "review_status": STATUS,
    },
]


def step_body(step: Dict[str, Any]) -> Dict[str, Any]:
    own = DIGEST_KEY.get(step.get("kind"))
    return {k: v for k, v in step.items() if k != "prev_digest" and k != own}


def step_digest(step: Dict[str, Any]) -> str:
    raw = json.dumps(step_body(step), sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def parse_iso(text: str) -> datetime.datetime:
    raw = text[:-1] + "+00:00" if text.endswith("Z") else text
    dt = datetime.datetime.fromisoformat(raw)
    return dt.replace(tzinfo=datetime.timezone.utc) if dt.tzinfo is None else dt


def dec(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("expected numeric/decimal-string value, got %r" % (value,))
    d = Decimal(str(value))
    if not d.is_finite():
        raise ValueError("non-finite decimal")
    return d


def money(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    return format(value.quantize(Decimal("0.01")), "f")


def offer_total(offer: Dict[str, Any]) -> Decimal:
    return sum((dec(i["unit_price"]) * dec(i["qty"]) for i in offer.get("items", [])),
               Decimal("0"))


def pact_check(trail_doc: Dict[str, Any], policy: Dict[str, Any], verified_at: str) -> Dict[str, Any]:
    """Subset of PACT verifyTrail covering SPEC codes relevant to this review."""
    problems: List[Dict[str, str]] = []

    def push(code: str, detail: str = "") -> None:
        item = {"code": code}
        if detail:
            item["detail"] = detail
        problems.append(item)

    steps = trail_doc.get("steps") or []
    prev = None
    by_kind: Dict[str, Dict[str, Any]] = {}
    receipt_digest_ok = True
    for i, step in enumerate(steps):
        kind = step.get("kind")
        own = DIGEST_KEY.get(kind)
        computed = step_digest(step)
        if own and step.get(own) != computed:
            push("digest_mismatch", "step %d (%s)" % (i, kind))
            if kind == "receipt":
                receipt_digest_ok = False
        if (step.get("prev_digest") or None) != prev:
            push("chain_break", "step %d (%s)" % (i, kind))
        prev = computed
        if kind:
            by_kind[kind] = step
    offer = by_kind.get("offer")
    consent = by_kind.get("consent")
    commit = by_kind.get("commit")
    receipt = by_kind.get("receipt")

    if commit:
        if not consent:
            push("missing_consent")
            if policy.get("require_consent", True) is not False:
                push("consent_required")
        elif consent.get("offer_digest") != commit.get("offer_digest"):
            push("consent_not_bound_to_offer")

    if receipt:
        if not commit:
            push("receipt_without_commit")
        elif receipt.get("commit_digest") != commit.get("commit_digest"):
            push("receipt_not_bound_to_commit")
        if offer:
            total = offer_total(offer)
            if abs(total - dec(receipt["settled_amount"])) > Decimal("0.005"):
                push("amount_mismatch", "%s offered vs %s settled" % (money(total), money(dec(receipt["settled_amount"]))))
            if offer.get("currency") != receipt.get("currency"):
                push("currency_mismatch")

    if offer and policy.get("max_amount") is not None:
        if offer_total(offer) > dec(policy["max_amount"]):
            push("policy_max_amount")

    now_dt = parse_iso(verified_at)
    committed_after_expiry = None
    if offer and offer.get("expires_at"):
        exp_dt = parse_iso(offer["expires_at"])
        if exp_dt < now_dt:
            push("offer_expired")
        if commit and commit.get("at"):
            committed_after_expiry = parse_iso(commit["at"]) > exp_dt

    codes = [p["code"] for p in problems]
    return {
        "ok": not codes,
        "codes": codes,
        "problems": problems,
        "receipt_digest_ok": receipt_digest_ok,
        "committed_after_expiry": committed_after_expiry,
    }


def compute_billing_case(case_dir: Path, case_b: Dict[str, Any]) -> Dict[str, Any]:
    csv_path = case_dir / case_b["csv_file"]
    gross_over = Decimal("0")
    gross_under = Decimal("0")
    owed_sum = Decimal("0")
    settled_sum = Decimal("0")
    line_rows = []
    with csv_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            owed = dec(row["owed_usd"])
            settled = dec(row["settled_usd"])
            over = max(Decimal("0"), settled - owed)
            under = max(Decimal("0"), owed - settled)
            owed_sum += owed
            settled_sum += settled
            gross_over += over
            gross_under += under
            line_rows.append({
                "conversation_id": row["conversation_id"],
                "owed": money(owed), "settled": money(settled),
                "overcharge": money(over), "undercharge": money(under),
            })
    net_claim = max(Decimal("0"), gross_over - gross_under)
    return {
        "currency": case_b["currency"],
        "source_csv": case_b["source_csv"],
        "unit_price": money(dec(case_b["unit_price"])),
        "gross_overcharge": money(gross_over),
        "undercharge_offset": money(gross_under),
        "net_claim": money(net_claim),
        "owed_total": money(owed_sum),
        "settled_total": money(settled_sum),
        "preserved_figures": {
            "overcharge": money(gross_over),
            "undercharge": money(gross_under),
            "net_claim": money(net_claim),
        },
        "net_rule": "net_claim = max(0, gross_overcharge - undercharge_offset), billing lane only",
        "line_count": len(line_rows),
        "lines": line_rows,
        "expected_totals_match": money(gross_over) == case_b["expected_totals"]["gross_overcharge"]
        and money(gross_under) == case_b["expected_totals"]["undercharge_offset"]
        and money(net_claim) == case_b["expected_totals"]["net_claim"],
    }


def evaluate_scenario(scenario: Dict[str, Any], verified_at: str) -> Dict[str, Any]:
    policy = scenario.get("policy") or {}
    pact = pact_check(scenario["trail"], policy, verified_at)
    codes = pact["codes"]

    steps = scenario["trail"]["steps"]
    by_kind = {s["kind"]: s for s in steps}
    offer = by_kind.get("offer")
    consent = by_kind.get("consent")
    commit = by_kind.get("commit")
    receipt = by_kind.get("receipt")

    quote_amount = money(offer_total(offer)) if offer else None
    reported_settled = money(dec(receipt["settled_amount"])) if receipt else None
    currency = (receipt or offer or {}).get("currency")

    # Authorization amount facts (only from trustworthy receipt link unless noted).
    receipt_digest_ok = pact["receipt_digest_ok"]
    if not receipt_digest_ok and scenario.get("independent_psp_settled_amount") is not None:
        # Independent PSP record can attest the settled amount, not repair the trail link.
        auth_settled_for_numbers = money(dec(scenario["independent_psp_settled_amount"]))
        amount_source = "independent_psp_record"
    elif receipt_digest_ok and receipt is not None:
        auth_settled_for_numbers = reported_settled
        amount_source = "receipt"
    else:
        auth_settled_for_numbers = None
        amount_source = None

    if scenario.get("authorization_lines") and auth_settled_for_numbers is not None:
        comp_over = sum((max(Decimal("0"), dec(l["settled"]) - dec(l["quoted"]))
                         for l in scenario["authorization_lines"]), Decimal("0"))
        comp_under = sum((max(Decimal("0"), dec(l["quoted"]) - dec(l["settled"]))
                          for l in scenario["authorization_lines"]), Decimal("0"))
        lines_exact = all(dec(l["quoted"]) == dec(l["settled"])
                          for l in scenario["authorization_lines"])
    elif auth_settled_for_numbers is not None and quote_amount is not None:
        diff = dec(auth_settled_for_numbers) - dec(quote_amount)
        comp_over = max(Decimal("0"), diff)
        comp_under = max(Decimal("0"), -diff)
        lines_exact = (diff == 0)
    else:
        comp_over = comp_under = None
        lines_exact = None

    auth_missing: List[str] = []
    auth_reasons: List[str] = []
    broken_codes = [c for c in codes if c in (
        "digest_mismatch", "chain_break", "consent_not_bound_to_offer",
        "receipt_not_bound_to_commit", "receipt_without_commit")]

    consent_bound = bool(
        consent and commit
        and consent.get("offer_digest") == commit.get("offer_digest")
        and consent.get("offer_digest") == (offer or {}).get("offer_digest")
        and "digest_mismatch" not in codes
        and "consent_not_bound_to_offer" not in codes
    )

    settled_eq_quote = (
        dec(auth_settled_for_numbers) == dec(quote_amount)
        if (auth_settled_for_numbers is not None and quote_amount is not None) else None
    )
    currency_match = (
        offer is not None and receipt is not None
        and offer.get("currency") == receipt.get("currency")
    )

    auth_verdict = None
    expiry_review_note = None
    if "missing_consent" in codes or not consent_bound:
        auth_verdict = "UNPROVABLE"
        if "buyer_consent" not in auth_missing:
            auth_missing.append("buyer_consent")
        auth_reasons.append("consent_missing_or_not_bound_to_offer")
    if broken_codes:
        auth_verdict = "UNPROVABLE"
        auth_missing.append("intact_trail_links_for:" + ",".join(sorted(set(broken_codes))))
        auth_reasons.append("digest_or_chain_link_broken")
    if auth_settled_for_numbers is None or quote_amount is None or not currency_match:
        auth_verdict = "UNPROVABLE"
        auth_missing.append("trustworthy_amounts_and_matching_currency")
        auth_reasons.append("amounts_or_currency_untrusted")

    if auth_verdict is None and "offer_expired" in codes:
        if pact["committed_after_expiry"] is True:
            auth_verdict = "FAIL"
            auth_reasons.append("commit_timestamp_after_expires_at_proposed_rule")
            expiry_review_note = "Committed after expires_at: proposed commit-time FAIL; review with PACT author."
        else:
            auth_verdict = "UNPROVABLE"
            auth_reasons.append("pact_expired_at_verification_but_committed_before_expiry_semantics_open")
            expiry_review_note = (
                "PACT offer_expired uses verification time; commit.at precedes expires_at. "
                "Not coerced to FAIL under commit-time semantics, nor PASSed over a PACT failure."
            )

    if auth_verdict is None:
        if settled_eq_quote and lines_exact and currency_match:
            auth_verdict = "PASS"
        else:
            auth_verdict = "FAIL"
            if settled_eq_quote is False:
                auth_reasons.append("settled_amount_differs_from_quote_exact_match_failed")
            if not lines_exact:
                auth_reasons.append("component_discrepancies_not_netted_into_authorization")

    auth_block = {
        "verdict": auth_verdict,
        "quote_amount": quote_amount,
        "settled_amount": auth_settled_for_numbers,
        "amount_source": amount_source,
        "currency": currency,
        "settled_minus_quote": money(dec(auth_settled_for_numbers) - dec(quote_amount))
        if (auth_settled_for_numbers is not None and quote_amount is not None and currency_match) else None,
        "total_settled_equals_quote": settled_eq_quote,
        "gross_overcharge": money(comp_over),
        "gross_undercharge": money(comp_under),
        "component_lines_exact_match": lines_exact,
        "netting_in_authorization": False,
        "reasons": auth_reasons,
        "missing_evidence": auth_missing,
        "review_status": STATUS,
    }
    if expiry_review_note:
        auth_block["expiry_review_note"] = expiry_review_note

    # Billing claim lane: owed vs settled, independent of consent/authorization verdict.
    owed = dec(scenario["billing_owed_amount"]) if scenario.get("billing_owed_amount") is not None else None
    if scenario.get("independent_psp_settled_amount") is not None:
        billing_settled = dec(scenario["independent_psp_settled_amount"])
        billing_settled_source = "independent_psp_record"
    elif receipt_digest_ok and receipt is not None:
        billing_settled = dec(receipt["settled_amount"])
        billing_settled_source = "receipt"
    else:
        billing_settled = None
        billing_settled_source = None

    bill_missing: List[str] = []
    bill_reasons: List[str] = []
    if owed is None:
        bill_missing.append("owed_amount_from_delivery_and_pricing_rules")
    if billing_settled is None:
        bill_missing.append("trustworthy_settled_amount_receipt_or_independent_psp")

    if owed is None or billing_settled is None:
        billing_block = {
            "verdict": "UNPROVABLE",
            "claim_statement": "settled amount equals what was owed",
            "owed_amount": money(owed),
            "settled_amount": money(billing_settled),
            "settled_source": billing_settled_source,
            "gross_overcharge": None,
            "undercharge_offset": None,
            "net_claim": None,
            "settled_minus_owed": None,
            "missing_evidence": bill_missing,
            "reasons": ["billing_amount_evidence_missing"],
            "review_status": STATUS,
        }
    else:
        over = max(Decimal("0"), billing_settled - owed)
        under = max(Decimal("0"), owed - billing_settled)
        net_claim = max(Decimal("0"), over - under)
        billing_block = {
            "verdict": "PASS" if over == 0 and under == 0 else "FAIL",
            "claim_statement": "settled amount equals what was owed",
            "owed_amount": money(owed),
            "settled_amount": money(billing_settled),
            "settled_source": billing_settled_source,
            "gross_overcharge": money(over),
            "undercharge_offset": money(under),
            "net_claim": money(net_claim),
            "settled_minus_owed": money(billing_settled - owed),
            "net_claim_rule": "net_claim = max(0, gross_overcharge - undercharge_offset) in billing lane only",
            "missing_evidence": [],
            "reasons": bill_reasons if (over or under) else ["settled_equals_owed"],
            "review_status": STATUS,
        }

    policy_limit_block = None
    if "policy_max_amount" in codes:
        policy_limit_block = {
            "verdict": "FAIL",
            "max_amount": money(dec(policy["max_amount"])) if policy.get("max_amount") is not None else None,
            "note": "Verifier-supplied policy cap on quoted total; separate from exact quote-vs-settled match. Proposal under review.",
            "review_status": STATUS,
        }

    return {
        "id": scenario["id"],
        "summary": scenario["summary"],
        "pact": {
            "verdict": "valid" if pact["ok"] else "invalid",
            "codes": codes,
        },
        "authorization_match": auth_block,
        "billing_claim": billing_block,
        "policy_limit": policy_limit_block,
    }


def build_report(sample: Dict[str, Any], case_dir: Path = HERE) -> Dict[str, Any]:
    case_b = compute_billing_case(case_dir, sample["case_b_billing"])
    scenarios = [evaluate_scenario(s, sample["verified_at"]) for s in sample["scenarios"]]
    return {
        "fixture_id": sample["fixture_id"],
        "status": sample["status"],
        "notice": sample["notice"],
        "synthetic": sample["synthetic"],
        "discussion_url": sample["discussion_url"],
        "case_b_billing": case_b,
        "scenarios": scenarios,
        "reason_code_mapping": REASON_CODE_MAPPING,
    }


def render_markdown(report: Dict[str, Any]) -> str:
    lines = [
        "# PACT × Verovo two-lane joint-review output",
        "",
        "`status: %s` — %s" % (report["status"], report["notice"]),
        "",
        "## Case B billing figures (never netted into authorization)",
        "",
        "- Gross overcharge: `%s` USD" % report["case_b_billing"]["gross_overcharge"],
        "- Undercharge offset: `%s` USD" % report["case_b_billing"]["undercharge_offset"],
        "- Net billing claim: `%s` USD" % report["case_b_billing"]["net_claim"],
        "",
        "## Scenario two-lane results",
        "",
        "| Scenario | PACT codes | Authorization verdict | Settled vs quote | Auth gross over / under | Policy limit | Billing verdict (owed vs settled) | Net billing claim |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in report["scenarios"]:
        a, b = s["authorization_match"], s["billing_claim"]
        pl = "`FAIL`" if s["policy_limit"] and s["policy_limit"]["verdict"] == "FAIL" else "—"
        lines.append("| `%s` | %s | `%s` | %s vs %s | %s / %s | %s | `%s` (%s vs %s) | %s |" % (
            s["id"], ", ".join("`%s`" % c for c in s["pact"]["codes"]) or "none",
            a["verdict"], a["settled_amount"], a["quote_amount"],
            a["gross_overcharge"], a["gross_undercharge"], pl,
            b["verdict"], b["settled_amount"], b["owed_amount"], b["net_claim"]))
    lines += [
        "",
        "## PACT 5 reason-code mapping (all proposed for review)",
        "",
        "| Reason code | Authorization proposal | Open question |",
        "| --- | --- | --- |",
    ]
    for m in report["reason_code_mapping"]:
        lines.append("| `%s` | %s | %s |" % (
            m["pact_reason_code"], m["authorization_verdict"].replace("|", "/"), m["open_questions"].replace("|", "/")))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--check", action="store_true",
                        help="verify computed JSON equals expected_output.json")
    args = parser.parse_args(argv)

    sample = json.loads((HERE / "sample.json").read_text(encoding="utf-8"))
    report = build_report(sample)

    if args.check:
        expected = json.loads((HERE / "expected_output.json").read_text(encoding="utf-8"))
        ok = report == expected
        sys.stdout.write(json.dumps({"check": "expected_output_match", "ok": ok}, sort_keys=True) + "\n")
        return 0 if ok else 1

    if args.format == "markdown":
        sys.stdout.write(render_markdown(report))
    else:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
