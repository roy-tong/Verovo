#!/usr/bin/env python3
"""External fixture conformance: iwasinnam-004 (join) and iwasinnam-005 (replay).

Source: fixtures cut 2026-10-13 from the live Metrecept pipe by Ivan Karpusheff
(@iwasinnam2), received 2026-10-14 in the Roy Tong mail thread, contributed free
under the existing conformance collaboration. Claim boundary per each fixture's
CLAIM_BOUNDARY.md: the boundary is theirs to state, the recomputation is ours.

This runner INDEPENDENTLY recomputes every check from the raw JWS bytes (signed
protected header and payload segments). It never reads the fixture's embedded
`guards` block for a verdict — that block is the contributor's own claim, not
evidence here. `decoded_payload` and `jws_header` in the fixture are checked for
equality with the decoded JWS segments before being used.

Key resolution modes:
  - default (offline): verifies against the pinned 2026-10-16 key directory copies
    next to the fixtures. Deterministic and network-free; suitable for CI.
  - --live: verifies strictly against the live key directory at
    api.metrecept.co.uk/.well-known/http-message-signatures-directory. It fails
    (exit 1) if the live fetch fails, if any fixture kid is missing from the live
    directory, if a kid's key bytes differ from the pinned copy for that kid, or
    if any key used fails RFC 7638 thumbprint binding. It never falls back to
    pinned keys after a live failure or mismatch.

Method notes:
  - Signatures: Ed25519 (EdDSA) over the JWS signing input; protected header must
    carry alg="EdDSA" and kid equal to the key-directory kid and RFC 7638
    thumbprint of the key used.
  - Money: Decimal, never float accumulation.
  - Canonical JSON (response_sha256 rule, from the -005 field semantics):
    sorted keys, no whitespace, UTF-8, non-ASCII unescaped.
  - Stream assembly (published rule, open-repo/demo/response_digest.py):
    content deltas concatenated; role/finish from the deltas; usage from the
    final usage-bearing chunk; id/created/model from the first chunk.

Claim boundary: recomputation of contributed fixtures proves arithmetic and
signature checks on these bytes. It is not an endorsement of Metrecept, not a
certification of the live service, and says nothing about crossings outside
this run. Per -005's stated boundary, a JSON-carriage digest and a streamed-
carriage digest of one stored body MAY honestly differ; this runner compares
JSON to JSON and stream to stream, and records the cross-carriage difference
as an informational boundary row ([INFO] BNDRY), never as a pass/fail guard.

Exit 0 iff every non-informational check passes (including negative controls
M1–M4 and, under --live, LIVE1).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import urllib.request
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V004 = ROOT / "vectors" / "external" / "iwasinnam-004-join"
V005 = ROOT / "vectors" / "external" / "iwasinnam-005-replay"
KEY_DIR_URL = "https://api.metrecept.co.uk/.well-known/http-message-signatures-directory"

RESULTS: list = []


def b64u_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rfc7638_thumbprint(jwk: dict) -> str:
    """Thumbprint over the required-members JWK {crv, kty, x}, sorted keys."""
    core = {k: jwk[k] for k in ("crv", "kty", "x")}
    return b64u(hashlib.sha256(canonical(core)).digest())


def check(gid: str, desc: str, ok: bool, detail: str = "") -> bool:
    ok = bool(ok)
    RESULTS.append((gid, desc, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {gid} {desc}" + (f" — {detail}" if detail else ""))
    return ok


def info(gid: str, desc: str, detail: str = "") -> None:
    print(f"[INFO] {gid} {desc}" + (f" — {detail}" if detail else ""))


def jws_segments(raw_jws: str) -> tuple:
    if not isinstance(raw_jws, str):
        raise ValueError("raw_jws must be a string")
    parts = raw_jws.split(".")
    if len(parts) != 3 or any(not p for p in parts):
        raise ValueError("compact JWS must have 3 non-empty segments")
    return parts


def protected_header(raw_jws: str) -> dict:
    h_b64, _, _ = jws_segments(raw_jws)
    hdr = json.loads(b64u_decode(h_b64))
    if not isinstance(hdr, dict):
        raise ValueError("JWS protected header is not an object")
    return hdr


def jws_payload(raw_jws: str) -> dict:
    _, p_b64, _ = jws_segments(raw_jws)
    payload = json.loads(b64u_decode(p_b64))
    if not isinstance(payload, dict):
        raise ValueError("JWS payload is not an object")
    return payload


def jws_verify(raw_jws: str, ed_pub, expected_kid: str) -> bool:
    """Verify compact JWS signature, protected kid and alg=EdDSA."""
    try:
        h_b64, p_b64, s_b64 = jws_segments(raw_jws)
        hdr = protected_header(raw_jws)
        if hdr.get("kid") != expected_kid or hdr.get("alg") != "EdDSA":
            return False
        ed_pub.verify(b64u_decode(s_b64), f"{h_b64}.{p_b64}".encode("ascii"))
        return True
    except Exception:
        return False


def verify_record(rec: dict, keys: dict) -> bool:
    """Verify a fixture receipt against `keys` with full JWS-to-JSON binding.

    Resolves the key by the SIGNED protected header's kid, requires kid == RFC
    7638 thumbprint, and requires the fixture's plain `decoded_payload` and
    `jws_header` mirror fields to match the signed JWS segments.
    """
    try:
        raw_jws = rec["raw_jws"]
        hdr = protected_header(raw_jws)
        kid = hdr.get("kid")
        if not isinstance(kid, str) or kid not in keys:
            return False
        if keys[kid][1] != kid:
            return False
        mirror_hdr = rec.get("jws_header") or {}
        if mirror_hdr.get("kid") != kid or mirror_hdr.get("alg") != hdr.get("alg"):
            return False
        if jws_payload(raw_jws) != rec.get("decoded_payload"):
            return False
        return jws_verify(raw_jws, keys[kid][0], kid)
    except Exception:
        return False


def parse_key_directory(doc: dict) -> dict:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
        raise ValueError("key directory JSON must contain a keys array")
    out: dict = {}
    for jwk in doc["keys"]:
        if not isinstance(jwk, dict) or jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519":
            raise ValueError("only Ed25519 (OKP) keys are supported in the key directory")
        kid = jwk["kid"]
        key = Ed25519PublicKey.from_public_bytes(b64u_decode(jwk["x"]))
        if kid in out and out[kid][2].get("x") != jwk["x"]:
            raise ValueError(f"duplicate kid with conflicting key bytes: {kid}")
        out[kid] = (key, rfc7638_thumbprint(jwk), jwk)
    return out


def load_pinned() -> dict:
    """Load and cross-check both fixtures' pinned key-directory copies."""
    merged: dict = {}
    for vec_dir in (V004, V005):
        part = parse_key_directory(
            json.loads((vec_dir / "key-directory-fetched-20261016.json").read_text()))
        for kid, entry in part.items():
            if kid in merged and merged[kid][2].get("x") != entry[2].get("x"):
                raise ValueError(f"V004 and V005 pinned key directories disagree on kid {kid}")
            merged[kid] = entry
    return merged


def fixture_kids() -> set:
    """All protected-header kids required by the -004 and -005 fixtures."""
    kids: set = set()
    fx4 = json.loads((V004 / "agentmeasure_iwasinnam_join_fixture_004.json").read_text())
    for r in fx4["crossing_receipts"] + [fx4["session_receipt"]]:
        kids.add(protected_header(r["raw_jws"])["kid"])
    fx5 = json.loads((V005 / "agentmeasure_iwasinnam_replay_fixture_005.json").read_text())
    for r in fx5["json_receipts"] + fx5["streamed_receipts"]:
        kids.add(protected_header(r["raw_jws"])["kid"])
    return kids


def _default_fetch(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read())


def load_keys(live: bool, fetcher=None):
    """Return (keys_by_kid, source_note, live_meta).

    Offline returns pinned keys with live_meta=None. Live returns ONLY live keys
    (never merged with pinned) and a live_meta dict for the LIVE1 check.
    """
    pinned = load_pinned()
    if not live:
        return pinned, f"pinned 2026-10-16 key directory (offline, {len(pinned)} key)", None

    fetch = fetcher or _default_fetch
    try:
        live_keys = parse_key_directory(fetch(KEY_DIR_URL))
    except Exception as exc:
        return {}, f"live fetch FAILED ({exc})", {
            "ok": False, "error": f"{type(exc).__name__}: {exc}",
            "missing_kids": [], "mismatch_kids": [], "bad_thumbprint_kids": [],
            "key_count": 0,
        }

    kids = fixture_kids()
    missing = sorted(k for k in kids if k not in live_keys)
    mismatch = sorted(k for k in kids if k in live_keys and k in pinned
                      and live_keys[k][2].get("x") != pinned[k][2].get("x"))
    bad_thumb = sorted(k for k in kids if k in live_keys and live_keys[k][1] != k)
    ok = not (missing or mismatch or bad_thumb) and bool(kids)
    note = f"live key directory ({len(live_keys)} keys, strict live-only)"
    live_meta = {
        "ok": ok, "error": None, "missing_kids": missing,
        "mismatch_kids": mismatch, "bad_thumbprint_kids": bad_thumb,
        "key_count": len(live_keys),
    }
    return live_keys, note, live_meta


def money(v) -> Decimal:
    return Decimal(str(v))


def run_004(keys, note) -> bool:
    fx = json.loads((V004 / "agentmeasure_iwasinnam_join_fixture_004.json").read_text())
    receipts = fx["crossing_receipts"]
    session = fx["session_receipt"]
    tagged = [r for r in receipts if r.get("session_tagged")]
    untagged = [r for r in receipts if not r.get("session_tagged")]
    sp = session["decoded_payload"]
    ok = True

    ok &= check("A1", f"all 5 JWS verify vs key directory ({note}); signed kid/alg, payload bytes and RFC 7638 thumbprint bound",
                all(verify_record(r, keys) for r in receipts + [session]))

    ok &= check("A2", "event_count == number of tagged member receipts",
                sp["event_count"] == len(tagged),
                f"aggregate says {sp['event_count']}, members = {len(tagged)}")

    member_sum = sum((money(r["decoded_payload"]["pipe_usd"]) for r in tagged), Decimal(0))
    ok &= check("A3", "session pipe_usd == sum of tagged members (Decimal)",
                money(sp["pipe_usd"]) == member_sum,
                f"aggregate {sp['pipe_usd']} vs sum {member_sum}")

    ok &= check("A4", "per-kind counts match members",
                sp["cache_hits"] == sum(1 for r in tagged if r["decoded_payload"]["kind"] == "cache_hit")
                and sp["cache_misses"] == sum(1 for r in tagged if r["decoded_payload"]["kind"] == "cache_miss")
                and sp["cache_bypasses"] == 0 and sp["api_calls"] == 0 and sp["fetches"] == 0)

    u = untagged[0]
    u_meter = u["decoded_payload"]["meter_event_id"]
    tagged_meters = {r["decoded_payload"]["meter_event_id"] for r in tagged}
    with_bypass = member_sum + money(u["decoded_payload"]["pipe_usd"])
    ok &= check("A5", "untagged bypass: metered with own id, correctly ABSENT from the aggregate",
                u["decoded_payload"]["kind"] == "cache_bypass" and bool(u_meter)
                and u_meter not in tagged_meters and sp["event_count"] == len(tagged),
                f"bypass meter id {u_meter[:8]}…; sum with bypass would be {with_bypass}")

    all_meters = [r["decoded_payload"]["meter_event_id"] for r in receipts]
    ok &= check("A6", "four crossings, four distinct meter_event_ids (cover, not collapse)",
                len(all_meters) == 4 and len(set(all_meters)) == 4)

    planted = fx["scenario"]["session_header"].split(": ", 1)[1]
    ok &= check("A7", "session_sha256 == sha256(planted id)",
                sp["session_sha256"] == sha256_hex(planted.encode("utf-8")))

    raw_leak = any(planted in json.dumps(r["decoded_payload"]) for r in receipts + [session])
    ok &= check("A8", "raw session id appears in NO signed payload", not raw_leak)

    # Mutation negative controls: the join must fail while the session's own
    # signature (untouched bytes) still verifies — signature is not the join.
    def join_holds(members):
        return (sp["event_count"] == len(members)
                and money(sp["pipe_usd"]) == sum((money(m["pipe_usd"]) for m in members), Decimal(0)))

    sig_still_ok = verify_record(session, keys)
    payloads = [r["decoded_payload"] for r in tagged]
    ok &= check("M1", "drop a member -> join fails, session signature still verifies",
                sig_still_ok and not join_holds(payloads[:2]))
    ok &= check("M2", "reprice a member -> join fails, signature still verifies",
                sig_still_ok and not join_holds([payloads[0], {**payloads[1], "pipe_usd": 0.007},
                                                 payloads[2]]))
    ok &= check("M3", "insert the bypass into the member set -> join fails",
                sig_still_ok and not join_holds(payloads + [u["decoded_payload"]]))
    return ok


def assemble_sse(lines):
    """Published rule: concatenate content deltas; role/finish from deltas;
    usage from the last usage-bearing chunk; envelope from the first chunk."""
    chunks = []
    for line in lines:
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if body == "[DONE]":
            continue
        chunks.append(json.loads(body))
    content, role, finish, usage = "", "assistant", None, None
    for ch in chunks:
        if ch.get("choices"):
            d = ch["choices"][0].get("delta", {})
            role = d.get("role", role)
            content += d.get("content", "")
            finish = ch["choices"][0].get("finish_reason") or finish
        if ch.get("usage"):
            usage = ch["usage"]
    first = next(c for c in chunks if c.get("choices"))
    return {"id": first["id"], "object": "chat.completion", "created": first["created"],
            "model": first["model"],
            "choices": [{"index": 0, "message": {"role": role, "content": content},
                         "finish_reason": finish}],
            "usage": usage}


def run_005(keys, note) -> bool:
    fx = json.loads((V005 / "agentmeasure_iwasinnam_replay_fixture_005.json").read_text())
    jrs, srs = fx["json_receipts"], fx["streamed_receipts"]
    ok = True

    ok &= check("B1", f"all 5 JWS verify vs key directory ({note}); signed kid/alg, payload bytes and RFC 7638 thumbprint bound",
                all(verify_record(r, keys) for r in jrs + srs))

    def dig(r):
        return r["decoded_payload"]["request_sha256"], r["decoded_payload"]["response_sha256"]

    fill, replay, changed = jrs[0], jrs[1], jrs[2]
    ok &= check("B2", "JSON: fill and replay share request and response digests",
                dig(fill) == dig(replay), f"{dig(fill)} == {dig(replay)}")
    ok &= check("B3", "JSON: changed payload carries different digests",
                dig(changed)[0] != dig(fill)[0] and dig(changed)[1] != dig(fill)[1])
    ok &= check("B4", "JSON: two different planes signed fill (python) and replay (rust-edge)",
                fill["decoded_payload"]["plane"] == "python"
                and replay["decoded_payload"]["plane"] == "rust-edge")

    ok &= check("B5", "JSON: stranger recomputes response_sha256 from served_body (canonical JSON)",
                all(sha256_hex(canonical(r["served_body"])) == r["decoded_payload"]["response_sha256"]
                    for r in (fill, replay, changed)))

    s_fill, s_replay = srs[0], srs[1]
    ok &= check("B6", "Stream: fill (15 chunks) and replay (5 chunks) share request and response digests",
                dig(s_fill) == dig(s_replay), f"{dig(s_fill)} == {dig(s_replay)}")

    a1, a2 = assemble_sse(s_fill["sse_lines"]), assemble_sse(s_replay["sse_lines"])
    ok &= check("B7", "Stream: our independent assembly reproduces BOTH receipts' response_sha256",
                sha256_hex(canonical(a1)) == s_fill["decoded_payload"]["response_sha256"]
                and sha256_hex(canonical(a2)) == s_replay["decoded_payload"]["response_sha256"],
                f"assembled digest {sha256_hex(canonical(a1))}")

    meters = [r["decoded_payload"]["meter_event_id"] for r in jrs + srs]
    ok &= check("B8", "five crossings, five distinct meter_event_ids (a replay is summed, never merged)",
                len(meters) == 5 and len(set(meters)) == 5)

    # Cross-carriage boundary: informational only, never a pass/fail verdict row.
    differs = dig(fill)[1] != dig(s_fill)[1]
    info("BNDRY", "JSON digest differs from streamed digest of the same body — expected per "
         "claim boundary (stream drops provider extras); recorded, not gated",
         f"digests_differ={differs}")

    mutated = {**fill["served_body"], "model": "mutated"}
    ok &= check("M4", "one mutated served byte -> recomputed digest leaves the receipt",
                sha256_hex(canonical(mutated)) != fill["decoded_payload"]["response_sha256"])
    return ok


def main(argv=None, fetcher=None) -> int:
    RESULTS.clear()
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true",
                    help="verify strictly against the live key directory (no pinned fallback)")
    args = ap.parse_args(argv)
    keys, note, live_meta = load_keys(args.live, fetcher=fetcher)
    print(f"key directory: {note}")
    ok = True
    if live_meta is not None:
        detail = (f"keys={live_meta['key_count']}, missing={live_meta['missing_kids']}, "
                  f"mismatch_vs_pinned={live_meta['mismatch_kids']}, "
                  f"thumbprint_mismatch={live_meta['bad_thumbprint_kids']}")
        if live_meta["error"]:
            detail += f", error={live_meta['error']}"
        ok &= check("LIVE1", "live key directory alone resolves all fixture kids with matching pinned bytes and RFC 7638 kids",
                    live_meta["ok"], detail)
    ok = (run_004(keys, note) & run_005(keys, note) & ok)
    fails = [r for r in RESULTS if not r[2]]
    print(f"\n{len(RESULTS)} checks, {len(fails)} failures"
          + (" — ALL PASS" if not fails and ok else " — FAILED"))
    return 0 if (ok and not fails) else 1


if __name__ == "__main__":
    sys.exit(main())
