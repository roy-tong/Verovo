"""Read-only alert and authorized-registry projection into the Problem Resolution Contract."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA = "ovo.problem-resolution/1"
ALERT_SCHEMA = "verovo.spend-alert/1"
TASK_REGISTRY_SCHEMA = "verovo.agent-task-registry/1"
BILLING_REGISTRY_SCHEMA = "verovo.approved-billing-rule-registry/1"
IDENTITY_FIELDS = ("event_id", "operation_id", "attempt_id")


def load_registry(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("registry file not found: %s" % path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("registry JSON is unreadable: %s" % exc.msg) from exc
    if not isinstance(document, dict):
        raise ValueError("registry must contain an object")
    return document


def _task_mapping_fix(anomaly, registry):
    if registry.get("schema") != TASK_REGISTRY_SCHEMA:
        raise ValueError("task registry schema must be %s" % TASK_REGISTRY_SCHEMA)
    mappings = registry.get("mappings")
    if not isinstance(mappings, list):
        raise ValueError("task registry mappings must be an array")
    refs = anomaly.get("observation_refs") or []
    matched = []
    for mapping in mappings:
        if not isinstance(mapping, dict) or not str(mapping.get("task_id") or "").strip():
            raise ValueError("every task mapping needs task_id")
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            if any(str(mapping.get(field) or "") and
                   str(mapping.get(field)) == str(ref.get(field) or "")
                   for field in IDENTITY_FIELDS):
                matched.append(mapping)
                break
    task_ids = sorted({str(row["task_id"]) for row in matched})
    if len(task_ids) > 1:
        return None, "conflict", []
    if not task_ids:
        return None, "missing_observation_identity" if not refs else "no_match", []
    source_refs = sorted({str(row.get("source_ref") or "") for row in matched})
    if not all(source_refs):
        raise ValueError("matched task mappings need source_ref")
    return {
        "action_id": "reproject-with-task-mapping",
        "side_effect_free": True,
        "same_authorization": True,
        "max_attempts": 1,
        "inputs": {"task_ids": task_ids, "source_refs": source_refs},
    }, "resolved", source_refs


def _billing_rule_fix(anomaly, registry):
    if registry.get("schema") != BILLING_REGISTRY_SCHEMA:
        raise ValueError("billing rule registry schema must be %s" % BILLING_REGISTRY_SCHEMA)
    rules = registry.get("rules")
    if not isinstance(rules, list):
        raise ValueError("billing rule registry rules must be an array")
    try:
        observed_price = Decimal(str(anomaly.get("unit_price") or ""))
        matched = []
        for rule in rules:
            if not isinstance(rule, dict) or not str(rule.get("rule_id") or "").strip():
                raise ValueError("every billing rule needs rule_id")
            if (str(rule.get("tool") or "") != str(anomaly.get("tool") or "") or
                    str(rule.get("model") or "") != str(anomaly.get("model") or "") or
                    str(rule.get("currency") or "").upper() != str(anomaly.get("currency") or "").upper()):
                continue
            if Decimal(str(rule.get("unit_price") or "")) == observed_price:
                matched.append(rule)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("billing rule prices must be valid decimals") from exc
    rule_ids = sorted({str(row["rule_id"]) for row in matched})
    if len(rule_ids) > 1:
        return None, "conflict", []
    if not rule_ids:
        return None, "no_match", []
    source_refs = sorted({str(row.get("source_ref") or "") for row in matched})
    if not all(source_refs):
        raise ValueError("matched billing rules need source_ref")
    return {
        "action_id": "reproject-with-approved-billing-rule",
        "side_effect_free": True,
        "same_authorization": True,
        "max_attempts": 1,
        "inputs": {"rule_ids": rule_ids, "source_refs": source_refs},
    }, "resolved", source_refs


def _local_fix(kind, anomaly, registry):
    if kind == "orphan_call":
        return _task_mapping_fix(anomaly, registry)
    return _billing_rule_fix(anomaly, registry)


def load_alert(path, alert_id):
    path = Path(path)
    if not path.is_file():
        raise ValueError("alert file not found: %s" % path)
    if path.suffix.lower() == ".json":
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError("alert JSON is unreadable: %s" % exc.msg) from exc
        rows = [document]
    else:
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("alert outbox line %d is unreadable: %s" % (number, exc.msg)) from exc
            rows.append(row)
    matches = [row for row in rows if isinstance(row, dict) and row.get("alert_id") == alert_id]
    if len(matches) > 1:
        raise ValueError("duplicate alert_id in alert input: %s" % alert_id)
    if not matches:
        raise ValueError("alert_id not found: %s" % alert_id)
    return matches[0]


def from_alert(alert, registry=None):
    if not isinstance(alert, dict) or alert.get("schema") != ALERT_SCHEMA:
        raise ValueError("alert schema must be %s" % ALERT_SCHEMA)
    alert_id = str(alert.get("alert_id") or "").strip()
    anomaly_id = str(alert.get("anomaly_id") or "").strip()
    anomaly = alert.get("anomaly")
    if not alert_id or not anomaly_id or not isinstance(anomaly, dict):
        raise ValueError("alert needs alert_id, anomaly_id and anomaly")
    kind = str(anomaly.get("kind") or "").strip()
    if not kind:
        raise ValueError("alert anomaly.kind is required")
    refs = [alert_id, anomaly_id]
    document = {
        "schema": SCHEMA,
        "problem_id": alert_id + "-resolution",
        "product": "verovo",
        "task_id": alert_id,
        "observed_at": alert.get("source_last_seen_at") or alert.get("created_at"),
        "observation": {
            "code": "SPEND_ANOMALY_" + kind.upper(),
            "summary": str(alert.get("summary") or anomaly.get("suggestion") or "Observed spend anomaly"),
            "external_effect_status": "none",
            "evidence_refs": refs,
        },
    }
    if kind in ("orphan_call", "unit_price_drift"):
        document["requested_resolution"] = "data_needed"
        task_mapping = kind == "orphan_call"
        document["data"] = {
            "request_id": alert_id + ("-task-mapping" if task_mapping else "-billing-rule"),
            "source": "authorized-agent-task-registry" if task_mapping else "approved-billing-rule-registry",
            "access_basis": "buyer-authorized local records",
            "automatic_fetch_attempted": registry is not None,
            "side_effect_free_fetch": True,
        }
        if registry is not None:
            fix, fetch_status, source_refs = _local_fix(kind, anomaly, registry)
            if fix is not None:
                document.pop("data")
                document["requested_resolution"] = "auto_fix"
                document["fix"] = fix
                document["observation"]["evidence_refs"] = refs + [
                    ref for ref in source_refs if ref not in refs]
                return document
            document["data"]["fetch_status"] = fetch_status
        return document

    document["requested_resolution"] = "business_decision"
    if kind == "retry_storm":
        options = [
            {"option_id": "pause_retry_path",
             "impact": "A pause recommendation only; an external pause is not applied or verified."},
            {"option_id": "keep_observing",
             "impact": "No runtime change; preserve evidence and inspect the failing step."},
        ]
    else:
        options = [
            {"option_id": "inspect_task_and_price",
             "impact": "Review task volume, retries and applicable prices; no external action is applied."},
            {"option_id": "defer_disposition",
             "impact": "Keep the amount unverified and do not infer a supplier error or savings."},
        ]
    document["decision"] = {"evidence_refs": refs, "options": options}
    return document
