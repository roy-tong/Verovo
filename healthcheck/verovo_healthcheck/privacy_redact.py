"""Zero-payload redacted exports (`--redacted` / `--zero-payload`) and `inspect-privacy`.

Design: whitelist construction, never best-effort deletion. Redacted documents
are built only from fixed numeric fields, status enums, timestamps, safe model
identifiers, SHA-256 digests and buyer-salted HMAC references. Before touching
disk every document passes both ``validate_redacted_document`` (exact whitelist
keys and types) and the internal privacy scanner.

The buyer-local salt is read from ``--redact-salt`` / ``VEROVO_REDACT_SALT`` or a
0600 local salt file under the user's config directory; it is NEVER written into
exports or stdout results.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import __version__

REDACTED_CHECK_KIND = "verovo-redacted-check-v1"
REDACTED_REVIEW_KIND = "verovo-redacted-review-v1"
INSPECT_KIND = "verovo-privacy-inspection-v1"

_HEX_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
_HMAC_RE = re.compile(r"^hmac-sha256:[0-9a-f]{64}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T[0-9:.+\-Z]{5,36}$")
_SAFE_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

LOCAL_PATH_RE = re.compile(
    r"(?:/Users/[^\s\"'`<>]+|/home/[^\s\"'`<>]+|(?:/private)?/var/folders/[^\s\"'`<>]+|"
    r"[A-Za-z]:\\+Users\\+[^\s\"'`<>]+|file://[^\s\"'`<>]+)"
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
TOKEN_RE = re.compile(
    r"(?:sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|"
    r"gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16})"
)
PHONE_RE = re.compile(r"(?<![0-9A-Za-z])(?:1[3-9]\d{9}|\d{3}-\d{3}-\d{4})(?![0-9A-Za-z])")

DENY_KEYS = frozenset({
    "prompt", "system_prompt", "user_prompt", "messages", "completion",
    "response_text", "stdout", "stderr", "command", "command_text", "script",
    "code", "diff", "transcript", "raw_text", "session_id", "message_id",
    "session", "customer_email", "email", "input_paths", "file_path",
})
STRICT_EXTRA_KEYS = frozenset({"statement", "reason", "notes", "explanation", "detail", "next_step"})

TEXT_SUFFIXES = frozenset({
    ".json", ".jsonl", ".csv", ".tsv", ".txt", ".md", ".html", ".htm",
    ".xml", ".yaml", ".yml", ".log", ".toml", ".py", ".js", ".ts", ".sh",
})

_CHECK_TOP_KEYS = {
    "kind", "schema_version", "tool", "tool_version", "mode", "runtime",
    "window_ref", "report_sha256", "record_count", "sessions_count",
    "models", "token_totals", "checks", "records", "privacy",
}
_RECORD_KEYS = {"session_ref", "session_index", "timestamp", "model", "input_tokens", "cached_input_tokens", "output_tokens"}
_TOTAL_KEYS = {"input_tokens", "cached_input_tokens", "output_tokens"}
_CHECK_ITEM_KEYS = {"check_id", "status"}
_PRIVACY_KEYS = {"mode", "id_protection", "salt_included", "stripped"}

_REVIEW_TOP_KEYS = {
    "kind", "schema_version", "synthetic", "workflow", "task_sha256", "scope_ref",
    "input_refs", "lanes", "criteria", "criteria_count", "privacy",
}
_REVIEW_CRIT_KEYS = {
    "index", "criterion_ref", "lane", "operator", "verdict", "reason_code",
    "observed", "observed_sha256", "expected", "expected_sha256",
    "source_ref", "source_sha256",
}
_LANE_VERDICTS = frozenset({"PASS", "FAIL", "UNPROVABLE", "NOT_REVIEWED"})
_CHECK_STATUS_VALUES = frozenset({"ok", "finding", "unprovable", "info", "unknown"})


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha256_bytes(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def hmac_ref(kind: str, value: Any, salt: bytes) -> str:
    msg = (str(kind) + "\x00" + str(value)).encode("utf-8")
    return "hmac-sha256:" + hmac.new(salt, msg, hashlib.sha256).hexdigest()


def resolve_salt(explicit: Optional[str] = None, *, salt_file: Optional[Path] = None) -> bytes:
    raw = str(explicit or os.environ.get("VEROVO_REDACT_SALT") or "").strip()
    if raw:
        return hashlib.sha256(("verovo-redact-salt-v1:" + raw).encode("utf-8")).digest()
    path = salt_file or Path(os.environ.get("VEROVO_REDACT_SALT_FILE") or (Path.home() / ".config" / "verovo" / "redact-salt"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        existing = path.read_text(encoding="utf-8").strip()
        if len(existing) == 64:
            return bytes.fromhex(existing)
    key_hex = secrets.token_hex(32)
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(key_hex + "\n")
    except FileExistsError:
        return resolve_salt(explicit, salt_file=path)
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        pass
    return bytes.fromhex(key_hex)


def _nonneg_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        iv = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, iv)


def _safe_model(value: Any) -> str:
    text = str(value or "")
    if _MODEL_RE.match(text) and "/" not in text and "\\" not in text and ".." not in text:
        return text
    return ""


def build_redacted_check(
    sessions: Iterable[Any],
    check_results: Iterable[Any],
    *,
    mode: str,
    runtime: str,
    window_label: str,
    report_sha256: str,
    salt: bytes,
) -> Dict[str, Any]:
    session_list = list(sessions)
    records: List[Dict[str, Any]] = []
    safe_models = set()
    for s_idx, session in enumerate(session_list):
        raw_models = list(getattr(session, "models", None) or [])
        cleaned_models = sorted({m for m in (_safe_model(m) for m in raw_models) if m})
        safe_models.update(cleaned_models)
        single_model = cleaned_models[0] if len(cleaned_models) == 1 else ""
        session_key = str(getattr(session, "session_id", "") or getattr(session, "path", "") or s_idx)
        s_ref = hmac_ref("session", session_key, salt)
        for snap in list(getattr(session, "tokens", None) or []):
            ts = str(getattr(snap, "timestamp", "") or "")
            records.append({
                "session_ref": s_ref,
                "session_index": s_idx,
                "timestamp": ts if _TS_RE.match(ts) else "",
                "model": single_model,
                "input_tokens": _nonneg_int(getattr(snap, "input_tokens", 0)),
                "cached_input_tokens": _nonneg_int(getattr(snap, "cached_input", 0)),
                "output_tokens": _nonneg_int(getattr(snap, "output_tokens", 0)),
            })

    checks_out: List[Dict[str, str]] = []
    for check in check_results:
        cid = str(getattr(check, "check_id", "") or "")
        status = str(getattr(check, "status", "") or "")
        checks_out.append({
            "check_id": cid if re.match(r"^[A-Za-z0-9_-]{1,48}$", cid) else hmac_ref("check", cid, salt)[:24],
            "status": status if status in _CHECK_STATUS_VALUES else "unknown",
        })

    doc = {
        "kind": REDACTED_CHECK_KIND,
        "schema_version": 1,
        "tool": "verovo",
        "tool_version": __version__,
        "mode": mode if mode in ("own-data", "synthetic-demo") else "own-data",
        "runtime": "claude-code" if runtime == "claude" else "codex",
        "window_ref": hmac_ref("window", window_label, salt),
        "report_sha256": report_sha256 if _HEX_RE.match(report_sha256 or "") else "",
        "record_count": len(records),
        "sessions_count": len(session_list),
        "models": sorted(safe_models),
        "token_totals": {
            "input_tokens": sum(r["input_tokens"] for r in records),
            "cached_input_tokens": sum(r["cached_input_tokens"] for r in records),
            "output_tokens": sum(r["output_tokens"] for r in records),
        },
        "checks": checks_out,
        "records": records,
        "privacy": {
            "mode": "zero-payload-whitelist",
            "id_protection": "HMAC-SHA256 (buyer-local salt)",
            "salt_included": False,
            "stripped": ["prompts", "commands", "file_paths", "finding_details", "session_ids", "project_names"],
        },
    }
    problems = validate_redacted_document(doc)
    if problems:
        raise RuntimeError("internal redacted whitelist validation failed: %s" % "; ".join(problems[:3]))
    return doc


def _redacted_scalar(value: Any) -> Tuple[Optional[Any], Optional[str]]:
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, _sha256_bytes(_canonical_bytes(value))
    if isinstance(value, (int, float)):
        if math.isfinite(value):
            return value, None
        return None, None
    return None, _sha256_bytes(_canonical_bytes(value))


def build_redacted_review(result: Dict[str, Any], *, salt: bytes) -> Dict[str, Any]:
    criteria_out: List[Dict[str, Any]] = []
    for idx, row in enumerate(result.get("criteria") or []):
        observed, obs_hash = _redacted_scalar(row.get("observed"))
        expected, exp_hash = _redacted_scalar(row.get("expected"))
        source_path = str((row.get("source") or {}).get("path") or "")
        source_sha = str(row.get("source_sha256") or "")
        verdict = str(row.get("verdict") or "UNPROVABLE")
        lane = row.get("lane") if row.get("lane") in ("charges", "delivery") else "charges"
        op = row.get("operator") if row.get("operator") in ("equals", "at_least", "at_most") else "equals"
        criteria_out.append({
            "index": idx,
            "criterion_ref": hmac_ref("criterion", str(row.get("id") or idx), salt),
            "lane": lane,
            "operator": op,
            "verdict": verdict if verdict in ("PASS", "FAIL", "UNPROVABLE") else "UNPROVABLE",
            "reason_code": "evaluated" if (observed is not None or obs_hash is not None) else "evidence_gap",
            "observed": observed,
            "observed_sha256": obs_hash or "",
            "expected": expected,
            "expected_sha256": exp_hash or "",
            "source_ref": hmac_ref("source", source_path, salt) if source_path else "",
            "source_sha256": source_sha if _HEX_RE.match(source_sha) else "",
        })

    lanes_out: Dict[str, Dict[str, Any]] = {}
    for lane in ("charges", "delivery"):
        lane_doc = (result.get("lanes") or {}).get(lane) or {}
        counts = lane_doc.get("counts") or {}
        verdict = lane_doc.get("verdict") if lane_doc.get("verdict") in _LANE_VERDICTS else "UNPROVABLE"
        lanes_out[lane] = {
            "verdict": verdict,
            "checks": _nonneg_int(lane_doc.get("checks")),
            "counts": {k: _nonneg_int(counts.get(k)) for k in ("PASS", "FAIL", "UNPROVABLE")},
        }

    task_hash = str(result.get("task_sha256") or "")
    scope = result.get("scope") or {}
    scope_ref = hmac_ref("scope", _canonical_bytes(scope).decode("utf-8"), salt)
    doc = {
        "kind": REDACTED_REVIEW_KIND,
        "schema_version": 1,
        "synthetic": bool(result.get("synthetic")),
        "workflow": result.get("workflow") if result.get("workflow") in ("charges", "delivery", "both") else "both",
        "task_sha256": task_hash if _HEX_RE.match(task_hash) else "",
        "scope_ref": scope_ref,
        "input_refs": [hmac_ref("input", str(p), salt) for p in sorted(set(result.get("input_paths") or []))],
        "lanes": lanes_out,
        "criteria": criteria_out,
        "criteria_count": len(criteria_out),
        "privacy": {
            "mode": "zero-payload-whitelist",
            "id_protection": "HMAC-SHA256 (buyer-local salt)",
            "salt_included": False,
            "stripped": ["scope_text", "statements", "reasons", "local_paths", "basis_people", "conclusion_prose"],
        },
    }
    problems = validate_redacted_document(doc)
    if problems:
        raise RuntimeError("internal redacted review validation failed: %s" % "; ".join(problems[:3]))
    return doc


def _exact_keys(obj: Any, expected: set, label: str, errors: List[str]) -> bool:
    if not isinstance(obj, dict):
        errors.append("%s must be an object" % label)
        return False
    extra = sorted(set(obj.keys()) - expected)
    missing = sorted(expected - set(obj.keys()))
    if extra:
        errors.append("%s unexpected key(s): %s" % (label, ", ".join(extra)))
    if missing:
        errors.append("%s missing key(s): %s" % (label, ", ".join(missing)))
    return not extra and not missing


def _validate_privacy_block(value: Any, label: str, errors: List[str]) -> None:
    if _exact_keys(value, _PRIVACY_KEYS, label, errors):
        if value.get("salt_included") is not False:
            errors.append("%s.salt_included must be false" % label)
        if not isinstance(value.get("stripped"), list) or not all(isinstance(x, str) for x in value.get("stripped")):
            errors.append("%s.stripped must be a string array" % label)


def validate_redacted_document(doc: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(doc, dict):
        return ["document must be an object"]
    kind = doc.get("kind")
    if kind == REDACTED_CHECK_KIND:
        if not _exact_keys(doc, _CHECK_TOP_KEYS, "redacted_check", errors):
            return errors
        if doc.get("schema_version") != 1 or isinstance(doc.get("schema_version"), bool):
            errors.append("schema_version must be integer 1")
        if not isinstance(doc.get("models"), list) or not all(isinstance(m, str) and _MODEL_RE.match(m) for m in doc["models"]):
            errors.append("models must contain only safe model identifiers")
        if _exact_keys(doc.get("token_totals"), _TOTAL_KEYS, "token_totals", errors):
            for key in _TOTAL_KEYS:
                v = doc["token_totals"][key]
                if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                    errors.append("token_totals.%s must be a non-negative integer" % key)
        if not isinstance(doc.get("checks"), list):
            errors.append("checks must be an array")
        else:
            for i, item in enumerate(doc["checks"]):
                if _exact_keys(item, _CHECK_ITEM_KEYS, "checks[%d]" % i, errors):
                    if item["status"] not in _CHECK_STATUS_VALUES:
                        errors.append("checks[%d].status is outside status vocabulary" % i)
        if not isinstance(doc.get("records"), list):
            errors.append("records must be an array")
        else:
            if doc["record_count"] != len(doc["records"]):
                errors.append("record_count does not match records length")
            for i, rec in enumerate(doc["records"]):
                if _exact_keys(rec, _RECORD_KEYS, "records[%d]" % i, errors):
                    if not (isinstance(rec["session_ref"], str) and _HMAC_RE.match(rec["session_ref"])):
                        errors.append("records[%d].session_ref must be HMAC reference" % i)
                    if rec["timestamp"] and not _TS_RE.match(str(rec["timestamp"])):
                        errors.append("records[%d].timestamp invalid" % i)
                    for field in ("input_tokens", "cached_input_tokens", "output_tokens"):
                        v = rec[field]
                        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                            errors.append("records[%d].%s must be non-negative integer" % (i, field))
        _validate_privacy_block(doc.get("privacy"), "privacy", errors)
    elif kind == REDACTED_REVIEW_KIND:
        if not _exact_keys(doc, _REVIEW_TOP_KEYS, "redacted_review", errors):
            return errors
        if not isinstance(doc.get("criteria"), list):
            errors.append("criteria must be an array")
        else:
            if doc.get("criteria_count") != len(doc["criteria"]):
                errors.append("criteria_count does not match criteria length")
            for i, item in enumerate(doc["criteria"]):
                if _exact_keys(item, _REVIEW_CRIT_KEYS, "criteria[%d]" % i, errors):
                    if item.get("verdict") not in ("PASS", "FAIL", "UNPROVABLE"):
                        errors.append("criteria[%d].verdict invalid" % i)
                    for field in ("observed_sha256", "expected_sha256", "source_sha256"):
                        val = item[field]
                        if val and not (isinstance(val, str) and _HEX_RE.match(val)):
                            errors.append("criteria[%d].%s invalid digest" % (i, field))
        lanes = doc.get("lanes")
        if isinstance(lanes, dict) and set(lanes.keys()) == {"charges", "delivery"}:
            for lane, ldoc in lanes.items():
                if isinstance(ldoc, dict) and set(ldoc.keys()) == {"verdict", "checks", "counts"}:
                    if ldoc.get("verdict") not in _LANE_VERDICTS:
                        errors.append("lanes.%s.verdict invalid" % lane)
                else:
                    errors.append("lanes.%s keys invalid" % lane)
        else:
            errors.append("lanes must have exactly charges and delivery")
        _validate_privacy_block(doc.get("privacy"), "privacy", errors)
    else:
        errors.append("unknown redacted kind")
    return errors


def _safe_pointer(parts: List[str]) -> str:
    cleaned = []
    for part in parts[:8]:
        text = str(part)
        if text.isdigit() or _SAFE_KEY_SEGMENT_RE.match(text):
            cleaned.append(text)
        else:
            cleaned.append("k" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:8])
    return "$" + ("." + ".".join(cleaned) if cleaned else "")


def scan_json_structure(
    value: Any, *, rel_file: str, strict: bool, findings: List[Dict[str, Any]], prefix: str = "$"
) -> None:
    deny = set(DENY_KEYS) | (set(STRICT_EXTRA_KEYS) if strict else set())

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                key_str = str(key)
                if key_str.lower() in deny:
                    findings.append({
                        "code": "RAW_OR_STRICT_FIELD", "file": rel_file,
                        "pointer": _safe_pointer_from_walk(key_chain(path, key_str)),
                        "detail": "field key is disallowed for sharing",
                    })
                walk(child, path + "." + key_str)
        elif isinstance(node, list):
            for idx, child in enumerate(node):
                walk(child, "%s[%d]" % (path, idx))
        elif isinstance(node, str):
            for code, regex in (("LOCAL_PATH", LOCAL_PATH_RE), ("EMAIL", EMAIL_RE), ("API_TOKEN", TOKEN_RE)):
                if regex.search(node):
                    findings.append({
                        "code": code, "file": rel_file,
                        "pointer": _safe_pointer_from_walk(key_chain(path, "")[:-1]),
                        "detail": "string value matches sensitive pattern",
                    })

    walk(value, prefix)


def key_chain(dotted_path: str, extra: str) -> List[str]:
    cleaned = dotted_path.lstrip("$").replace("]", "").replace("[", ".").split(".")
    chain = [p for p in cleaned if p != ""] + ([extra] if extra else [])
    return chain


def _safe_pointer_from_walk(parts: List[str]) -> str:
    out = "$"
    for part in parts:
        if part.isdigit():
            out += "[%s]" % part
        elif _SAFE_KEY_SEGMENT_RE.match(str(part)):
            out += "." + str(part)
        else:
            out += ".k" + hashlib.sha256(str(part).encode("utf-8")).hexdigest()[:8]
    return out


def _scan_text_lines(rel_file: str, text: str, findings: List[Dict[str, Any]]) -> None:
    for line_no, line in enumerate(text.splitlines(), start=1):
        for code, regex in (("LOCAL_PATH", LOCAL_PATH_RE), ("EMAIL", EMAIL_RE), ("API_TOKEN", TOKEN_RE), ("PHONE", PHONE_RE)):
            if regex.search(line):
                findings.append({
                    "code": code, "file": rel_file, "line": line_no,
                    "detail": "matched sensitive pattern in text",
                })


def _scan_single_file(path: Path, rel_file: str, strict: bool, findings: List[Dict[str, Any]]) -> str:
    try:
        raw = path.read_bytes()
    except OSError:
        return "unreadable"
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES or suffix in (".pdf", ""):
        if suffix in TEXT_SUFFIXES:
            text = raw.decode("utf-8", errors="replace")
            _scan_text_lines(rel_file, text, findings)
            if suffix == ".json":
                try:
                    parsed = json.loads(text)
                except ValueError:
                    return "text"
                kind = parsed.get("kind") if isinstance(parsed, dict) else None
                if kind in (REDACTED_CHECK_KIND, REDACTED_REVIEW_KIND):
                    for problem in validate_redacted_document(parsed):
                        findings.append({"code": "REDACTED_SCHEMA", "file": rel_file, "detail": problem[:120]})
                scan_json_structure(parsed, rel_file=rel_file, strict=strict, findings=findings)
            elif suffix == ".jsonl":
                for line_no, line in enumerate(text.splitlines(), start=1):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    sub: List[Dict[str, Any]] = []
                    scan_json_structure(row, rel_file=rel_file, strict=strict, findings=sub)
                    for item in sub:
                        item["line"] = line_no
                    findings.extend(sub)
            return "text"
        # PDF: scan raw byte stream for uncompressed paths/tokens/emails.
        text = raw.decode("latin-1", errors="ignore")
        _scan_text_lines(rel_file, text, findings)
        return "pdf"
    return "binary"


def inspect_privacy(target: str | Path, *, strict: bool = False) -> Dict[str, Any]:
    root = Path(target)
    if not root.exists():
        raise FileNotFoundError("target path does not exist")
    findings: List[Dict[str, Any]] = []
    scanned = 0
    skipped_binary = 0
    if root.is_file():
        kind = _scan_single_file(root, root.name, strict, findings)
        scanned += 0 if kind in ("binary", "unreadable") else 1
        skipped_binary += 1 if kind in ("binary", "unreadable") else 0
    else:
        base = root.resolve()
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", ".git") and not os.path.islink(Path(dirpath) / d))
            for fname in sorted(filenames):
                fpath = Path(dirpath) / fname
                if os.path.islink(fpath):
                    skipped_binary += 1
                    continue
                rel = fpath.relative_to(base).as_posix()
                kind = _scan_single_file(fpath, rel, strict, findings)
                if kind in ("binary", "unreadable"):
                    skipped_binary += 1
                else:
                    scanned += 1
    findings.sort(key=lambda item: (str(item.get("file")), int(item.get("line") or 0), str(item.get("code"))))
    return {
        "kind": INSPECT_KIND,
        "target_name": root.name,
        "strict": bool(strict),
        "verdict": "PASS" if not findings else "FAIL",
        "files_scanned": scanned,
        "binary_files_skipped": skipped_binary,
        "findings_count": len(findings),
        "findings": findings[:500],
        "truncated": len(findings) > 500,
    }


def run_redacted_check(args: Any) -> int:
    from verovo_healthcheck import cli as _cli

    if getattr(args, "html", None) or getattr(args, "share", None) or getattr(args, "export_otel", None) \
            or getattr(args, "export_prometheus", None) or getattr(args, "save_snapshot", None):
        print("error: --redacted cannot be combined with --html/--share/--export-otel/--export-prometheus/--save-snapshot (use the default redacted JSON output)",
              file=sys.stderr)
        return 2
    try:
        (since, until) = _cli._validate_run_args(args)
        (paths, runtime) = _cli._collect_paths(args, since, until)
        window_label = _cli._window_label(args, since, until)
        (sessions, ov, check_results, coverage, top3, rows, cross_side) = _cli._analyze(
            paths, args.project, window_label, runtime, audit_mode=args.audit, sdk_events_path=args.sdk_events
        )
        digest_basis = json.dumps(
            {"overview_models": sorted(set(m for s in sessions for m in (getattr(s, "models", None) or []))),
             "checks": [(getattr(c, "check_id", ""), getattr(c, "status", "")) for c in check_results],
             "counts": [getattr(s, "turns", 0) for s in sessions]},
            sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        salt = resolve_salt(getattr(args, "redact_salt", None))
        doc = build_redacted_check(
            sessions, check_results, mode="own-data", runtime=runtime, window_label=window_label,
            report_sha256=_sha256_bytes(digest_basis), salt=salt,
        )
        out_path = Path(args.json or "verovo-redacted-check.json")
        resolved_out = out_path.resolve()
        input_resolved = {str(Path(p).resolve()) for p in paths}
        if str(resolved_out) in input_resolved:
            print("error: redacted output would overwrite an input log file", file=sys.stderr)
            return 2
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        print("error: redacted check failed (%s)" % type(exc).__name__, file=sys.stderr)
        return 2
    print("Redacted zero-payload JSON → %s" % resolved_out)
    print("records: %d · sessions: %d · checks: %d · prompts/paths/commands omitted; IDs HMAC-protected" % (
        doc["record_count"], doc["sessions_count"], len(doc["checks"])))
    print("Verify before sharing: verovo inspect-privacy %s" % out_path)
    return 0


def run_redacted_review(args: Any) -> int:
    from verovo_healthcheck import review as _review_mod

    if getattr(args, "html", None):
        print("error: --redacted review does not write HTML; use --json PATH (or omit for stdout JSON)", file=sys.stderr)
        return 2
    try:
        task = os.path.join(os.path.dirname(_review_mod.__file__), "demo", "buyer-review.json") if args.sample else args.task
        result = _review_mod.evaluate(task, synthetic=args.sample)
        salt = resolve_salt(getattr(args, "redact_salt", None))
        doc = build_redacted_review(result, salt=salt)
        body = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        if args.json:
            out_path = Path(args.json)
            input_files = {str(Path(x).resolve()) for x in (result.get("input_paths") or [])}
            if str(out_path.resolve()) in input_files or str(out_path.resolve()) == str(Path(task).resolve()):
                print("error: redacted output would overwrite an input file", file=sys.stderr)
                return 2
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(body, encoding="utf-8")
            print("Redacted zero-payload review JSON → %s" % out_path.resolve())
            print("Verify before sharing: verovo inspect-privacy %s" % out_path)
        else:
            sys.stdout.write(body)
    except Exception as exc:
        print("error: redacted review failed (%s)" % type(exc).__name__, file=sys.stderr)
        return 2
    return 0


def cmd_inspect_privacy(args: Any) -> int:
    try:
        report = inspect_privacy(args.path, strict=bool(getattr(args, "strict", False)))
    except (OSError, ValueError) as exc:
        print("error: privacy inspection could not read target (%s)" % type(exc).__name__, file=sys.stderr)
        return 2
    json_opt = getattr(args, "json", None)
    if json_opt is True:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    elif isinstance(json_opt, str) and json_opt:
        out_path = Path(json_opt)
        if out_path.resolve() == Path(args.path).resolve() and Path(args.path).is_file():
            print("error: --json output cannot overwrite the inspected input file", file=sys.stderr)
            return 2
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not (json_opt is True):
        print("Privacy inspection: %s (%s, strict=%s)" % (report["verdict"], report["target_name"], report["strict"]))
        print("files scanned: %d · binary skipped: %d · findings: %d" % (
            report["files_scanned"], report["binary_files_skipped"], report["findings_count"]))
        for item in report["findings"][:20]:
            loc = item.get("pointer") or ("line %s" % item.get("line") if item.get("line") else item["file"])
            print("  - [%s] %s (%s)" % (item["code"], loc, item["detail"]))
    return 0 if report["verdict"] == "PASS" else 1
