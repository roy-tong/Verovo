# PACT × Verovo two-lane joint-review sample (`pact-two-lane-001`)

- `status: proposed_for_joint_review`
- **Not an agreed PACT/Verovo standard; pending PACT author review (Balanov).**
- All records, amounts, trails and hashes in this directory are **synthetic** illustrations
  constructed for joint discussion. They are not production transactions, not accepted Verovo
  conformance vectors, and not endorsed by PACT's author.

## Where this comes from

- Verovo discussion [#178 — "An undercharge is netted in `verovo recount` and rejected in PACT"](https://github.com/roy-tong/Verovo/discussions/178)
  opened by [@Balanov](https://github.com/Balanov), author of [PACT](https://github.com/Balanov/pact)
  ([SPEC.md](https://github.com/Balanov/pact/blob/main/SPEC.md),
  [canonical vectors](https://github.com/Balanov/pact/tree/main/vectors)).
- Commenter [@mayimhamid](https://github.com/mayimhamid) proposed: keep `$1.98` overcharge,
  `$0.99` undercharge and `$0.99` net claim all visible in the trail; fail exact-match
  authorization on undercharge; net only in the billing claim lane; check amount in both lanes
  (authorization: did settlement match what buyer approved?; billing: what was owed vs settled?);
  apply `UNPROVABLE` to specific claims rather than discarding verified facts on rejection.

## Grounding in actual Verovo behavior (run on 2027-01-02, checkout c215bbd)

- `examples/showcase/case-b-both-directions-intercom.csv` with `verovo recount --vendor intercom`
  produces Tier 1 `overcharge_amount = 1.98`, `undercharge_amount = 0.99`, `variance = 0.99` (net
  claim `$0.99`), 2 `billed_but_not_billable` lines, 1 `billable_but_not_billed` line and no
  outcome-contract lane. Case B's money lane nets undercharge before computing the buyer's claim;
  it does **not** model PACT quote/consent/commit/receipt trails.
- `examples/showcase/case-c-contract-lane-intercom.csv` with `--contract` keeps the 72h
  outcome-standard contract lane (`2` fail, `0` meet, `2` unprovable, `1` not reviewed) separate
  from the billing claim (`at-risk amount: 1.98`, "never netted into the billing claim").
  Case C's contract lane is an **outcome/renewal-leverage** lane; this joint-review sample's
  proposed authorization axis (`quote vs settled`, buyer consent binding) is a different question
  and must not be conflated with Case C's reopen-window lane.
- In PACT (`Balanov/pact` `SPEC.md` + `pact.mjs` inspected 2027-01-02):
  - `verifyTrail` returns `{ok, problems}` with no partial credit on `ok`; it **collects all**
    problem codes rather than returning only one reason code. For official vectors:
    - `valid.json` → `[]`
    - `no-consent.json` → `chain_break`, `missing_consent`, `consent_required`
    - `expired.json` → `offer_expired`
    - `tampered.json` → `digest_mismatch`, `amount_mismatch` (receipt amount edited to 1 against
      146 quoted **without** updating `receipt_digest`, so both codes fire)
    - `policy-violation.json` → `policy_max_amount`
  - `offer_expired` compares `expires_at` against **verification time (`now`)**, not `commit.at`.
  - `amount_mismatch` uses `abs(offerTotal - settled_amount) > 0.005` float tolerance; this sample's
    exact authorization axis uses exact `Decimal` equality (open rounding/minor-unit question).
  - `policy_max_amount` checks `offerTotal > policy.max_amount` (quoted total vs verifier-supplied
    policy cap), not `settled_amount` vs quote. Policy comes from the verifier, never the trail.

## Open questions for PACT's author (Balanov)

1. **Retain component facts on rejection vs reject-only:** When PACT rejects with
   `amount_mismatch` (or `tampered.json`'s combined `digest_mismatch` + `amount_mismatch`), should
   PACT's verifier output retain **verified component discrepancies** (which lines over-settled
   or under-settled and by how much, plus independently verifiable facts such as an external PSP
   settlement amount) alongside the reason code, or keep returning only pass/reject reason codes
   and leave component reconciliation to a second tool?
2. **Two-lane placement of amount:** Should amount live **in both lanes, checked with different
   questions separately** — (a) authorization lane: `settlement == quote` and bound to valid buyer
   consent, exact and never netted (undercharge fails); (b) billing/claim lane: `what was owed`
   (delivery + pricing evidence) vs `settled`, where undercharge offsets gross overcharge only in
   computing net claim — or should amount stay **authorization-only** in PACT, leaving billing
   owed-vs-settled strictly to Verovo? Related: where do policy caps (`policy_max_amount`) and
   consent-presence policy flags sit — authorization lane, a third policy/control lane, or billing
   lane? (Case C's reopen-window lane is *outcome* leverage, a separate axis again.)
3. **Mapping of PACT's 5 vector reason codes to PASS / FAIL / UNPROVABLE per claim axis:** Is the
   proposed mapping below right per **named claim** (never one verdict for "the whole trail")?
   Specifically:
   - `missing_consent`: authorization claim `UNPROVABLE` while amount check can still be verified —
     and should there be a parallel policy/control flag so an absent consent is never read as OK?
   - `digest_mismatch`: broken-link-dependent conclusions `UNPROVABLE` (digest non-equality itself
     is a demonstrated `FAIL`), keeping independently verifiable evidence outside the broken link.
   - `offer_expired`: should expiry be judged at commit time (`commit.at` vs `expires_at`) or at
     verification time (PACT's current rule)? PACT's current rule fails a pre-expiry commit audited
     after expiry.
   - `policy_max_amount`: is exceeding a verifier policy cap an authorization `FAIL` even when buyer
     consent and quote==settled hold, or a separate policy `FAIL` with amount-authorization `PASS`?
     Policy provenance is external to the trail — who is trusted to assert the policy?
   - `amount_mismatch`: confirm exact Decimal equality vs `0.005` tolerance and currency handling.

## Proposed mapping summary (proposal only — not established truth)

| PACT reason code | `authorization_match` (claim: payment settled exactly what buyer authorized) | `billing_claim` (claim: settled == owed under delivery/pricing evidence) | Marked unknowns / boundary |
| --- | --- | --- | --- |
| `missing_consent` | `UNPROVABLE` (`buyer_consent` missing; `settled_minus_quote` arithmetic still reported) | `PASS` if `settled == owed`, `FAIL` if different, `UNPROVABLE` if amounts missing — independent of consent | Whether a parallel policy/control flag should also fire; policy flag never nets into money claim |
| `digest_mismatch` | `UNPROVABLE` on conclusions depending on broken link(s); broken-hash check itself `FAIL` | `UNPROVABLE` from broken receipt alone; with `independent_psp_settled_amount`, `PASS`/`FAIL` on billing amounts | Which link broke; which external facts count as independent |
| `offer_expired` | `FAIL` if trustworthy `commit.at > expires_at` (proposed rule); `UNPROVABLE` with review note if PACT flagged expiry at verification time but commit preceded expiry | Amounts checked independently | Verification-time vs commit-time expiry semantics |
| `policy_max_amount` | Exact amount+consent `PASS` when quote==settled and consent bound, plus separate `policy_limit: FAIL` (proposal) | Independent owed-vs-settled check | Whether policy cap belongs in authorization or a third control axis; policy provenance |
| `amount_mismatch` | `FAIL` on trustworthy amounts (overcharge **and** undercharge both fail exact match; component discrepancies not netted) | `gross_overcharge` and `undercharge_offset` kept visible; `net_claim = max(0, gross_overcharge - undercharge_offset)` | Exact minor-unit equality vs PACT `0.005` tolerance |

Verdict vocabulary follows Verovo `AGENTS.md` §2: `PASS / FAIL / UNPROVABLE`. `UNPROVABLE` is never
coerced to `FAIL` (missing evidence ≠ disproven claim) nor to `PASS` (an expired-at-verification
offer is never passed just because commit preceded expiry).

## Files and running

- `case-b-lines.csv` — Case B per-line owed vs settled amounts (`c-101`..`c-105`); sums give
  gross overcharge `1.98`, undercharge offset `0.99`, net billing claim `0.99`. Cross-checked in
  tests against Verovo's own `vendors.recount(..., "intercom")` on
  `examples/showcase/case-b-both-directions-intercom.csv`.
- `sample.json` — 10 synthetic scenarios with real PACT canonical SHA-256 digests and `prev_digest`
  chains, plus verifier `policy` and deterministic `verified_at` clock (`2027-01-02T00:01:00Z`).
- `run_review.py` — Python 3.9+ standard-library script. Also contains a small PACT `verifyTrail`
  subset (`pact_check`) that reproduces the official problem codes for all five canonical PACT
  vectors (verified against `Balanov/pact` on 2027-01-02; official `verifyTrail` additionally
  checks signature/idempotency/other policy rules outside this sample's scope).
- `expected_output.json` — frozen deterministic JSON output checked with `--check`.

```sh
cd conformance/proposals/pact-two-lane-001
python3 run_review.py                    # deterministic JSON report on stdout
python3 run_review.py --format markdown  # two-axis + reason-code Markdown tables on stdout
python3 run_review.py --check            # {"check": "expected_output_match", "ok": true}, exit 0
```

Regression tests: `python3 -m unittest discover -s healthcheck/tests -p 'test_pact_two_lane_proposal.py'`.

## Claim boundary

This sample demonstrates a *proposed* two-axis reporting model. It does not verify real PACT
trails end-to-end (no Ed25519/HMAC identity verification, no idempotency or merchant HTTP behavior,
no PSP settlement authenticity), does not claim Balanov or PACT agrees with any mapping here, and
never represents `PASS` on the billing lane as proof that payment was authorized.
