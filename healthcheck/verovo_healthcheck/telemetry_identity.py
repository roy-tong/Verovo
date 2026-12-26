"""Explicit telemetry identity chains and partitioned canonical task economics."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from . import task_economics


BOUNDARY = (
    "Candidate identity associations and partitioned task-economics projections only; "
    "not a verified bill, cross-grain/currency total, or LLMOps dashboard. Unresolved, "
    "ambiguous, unknown-cost and unknown-currency records remain open."
)
OBJECT_TYPES = ("Request", "Span", "Attempt", "Operation", "Task")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _identity_component(value: str) -> str:
    return "".join(
        chr(byte) if chr(byte).isalnum() and byte < 128 or byte in b"-._~"
        else "%%%02X" % byte
        for byte in value.encode("utf-8")
    )


def _documents(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, dict) and isinstance(value.get("observations"), list):
        rows = []
        for observation in value["observations"]:
            if not isinstance(observation, dict):
                raise ValueError("telemetry observations must be objects")
            row = dict(observation)
            for field in ("source_file", "source_sha256", "source_version"):
                if field not in row and value.get(field) is not None:
                    row[field] = value[field]
            rows.append(row)
        return rows
    if isinstance(value, dict) and isinstance(value.get("documents"), list):
        return _documents(value["documents"])
    if isinstance(value, list):
        rows = []
        for item in value:
            rows.extend(_documents(item))
        return rows
    if isinstance(value, dict) and value.get("source") and value.get("external_ids") is not None:
        return [dict(value)]
    raise ValueError("associate expects a telemetry batch, observation document, or a list of them")


def _rows(mappings: Dict[str, Any], field: str) -> List[Dict[str, Any]]:
    value = mappings.get(field, [])
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError("identity mapping %s must be an array of objects" % field)
    return value


def _mapping_ref(field: str, index: int, row: Dict[str, Any]) -> str:
    return _text(row.get("source_ref")) or "mapping:%s/%d" % (field, index)


def _provenance(field: str, index: int, row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "mapping_ref": _mapping_ref(field, index, row),
        "source_ref": _text(row.get("source_ref")) or _mapping_ref(field, index, row),
    }


def _object_id(kind: str, row: Dict[str, Any]) -> str:
    if kind == "Request":
        return _text(row.get("id")) or _text(row.get("request_id"))
    if kind == "Span":
        return _text(row.get("id")) or _text(row.get("span_id"))
    if kind == "Operation":
        return _text(row.get("economic_operation_id")) or _text(row.get("operation_id")) or _text(row.get("id"))
    return _text(row.get(kind.lower() + "_id")) or _text(row.get("id"))


def _external(row: Dict[str, Any], field: str) -> str:
    external_ids = row.get("external_ids") if isinstance(row.get("external_ids"), dict) else {}
    return _text(row.get(field)) or _text(external_ids.get(field))


def _candidates(rows: List[Dict[str, Any]], source: str, field: str,
                external_id: str) -> List[Tuple[int, Dict[str, Any]]]:
    return [(index, row) for index, row in enumerate(rows)
            if _text(row.get("source")) == source and _external(row, field) == external_id]


def _direct_candidates(rows: List[Dict[str, Any]], observation: Dict[str, Any]) -> List[Tuple[int, Dict[str, Any]]]:
    external_ids = observation.get("external_ids") or {}
    matches = []
    for index, row in enumerate(rows):
        expected = row.get("external_ids") if isinstance(row.get("external_ids"), dict) else {}
        expected = {key: _text(value) for key, value in expected.items() if _text(value)}
        if (_text(row.get("source")) == _text(observation.get("source")) and expected
                and all(_text(external_ids.get(key)) == value for key, value in expected.items())):
            matches.append((index, row))
    return matches


def _charge_signature(row: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    cost = row["observation"].get("cost")
    if cost in (None, ""):
        amount = None
    else:
        try:
            amount = str(Decimal(str(cost)))
        except (InvalidOperation, ValueError):
            amount = "invalid:" + str(cost)
    return amount, _text(row["observation"].get("currency")).upper() or None


def _partition_ref(key: Tuple[str, str, Optional[str]]) -> Dict[str, Any]:
    return {"task_id": key[0], "grain": key[1], "currency": key[2]}


def associate(batch_or_documents: Any, mappings: Dict[str, Any], *,
              backend: Optional[str] = None, binary: Optional[str] = None) -> Dict[str, Any]:
    from .full_associate_kernel import run_associate
    return run_associate(batch_or_documents, mappings, _associate_python,
                         backend=backend, binary=binary)


def _associate_python(batch_or_documents: Any, mappings: Dict[str, Any]) -> Dict[str, Any]:
    """Associate observations only through explicit source-scoped identity mappings.

    The supported chain is Request/Span -> Attempt -> Operation -> Task. Direct
    observation mappings can start at Attempt for sources without either protocol
    object. No timestamp, model, amount, or cross-source fallback is used.
    """
    if not isinstance(mappings, dict):
        raise ValueError("identity mappings must be an object")
    documents = _documents(batch_or_documents)
    mapping_rows = {field: _rows(mappings, field) for field in
                    ("requests", "spans", "attempts", "operations", "tasks", "observations")}
    requests_index: Dict[Tuple[str, str], List[Tuple[int, Dict[str, Any]]]] = {}
    for _idx, _row in enumerate(mapping_rows["requests"]):
        requests_index.setdefault((_text(_row.get("source")), _external(_row, "request_id")), []).append((_idx, _row))
    spans_index: Dict[Tuple[str, str], List[Tuple[int, Dict[str, Any]]]] = {}
    for _idx, _row in enumerate(mapping_rows["spans"]):
        spans_index.setdefault((_text(_row.get("source")), _external(_row, "span_id")), []).append((_idx, _row))
    attempts_index: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for _idx, _row in enumerate(mapping_rows["attempts"]):
        attempts_index.setdefault(_text(_row.get("attempt_id")), []).append((_idx, _row))
    operations_index: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for _idx, _row in enumerate(mapping_rows["operations"]):
        _op_key = _text(_row.get("economic_operation_id")) or _text(_row.get("operation_id"))
        operations_index.setdefault(_op_key, []).append((_idx, _row))
    tasks_index: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for _idx, _row in enumerate(mapping_rows["tasks"]):
        tasks_index.setdefault(_text(_row.get("task_id")), []).append((_idx, _row))
    direct_by_source: Dict[str, List[Tuple[int, Dict[str, Any], Tuple[Tuple[str, str], ...]]]] = {}
    for _idx, _row in enumerate(mapping_rows["observations"]):
        _expected = _row.get("external_ids") if isinstance(_row.get("external_ids"), dict) else {}
        _items = tuple((key, _text(value)) for key, value in _expected.items() if _text(value))
        if _items:
            direct_by_source.setdefault(_text(_row.get("source")), []).append((_idx, _row, _items))
    canonical_charges = {}
    for row in _rows(mappings, "charge_mappings"):
        source = _text(row.get("source"))
        charge_id = _text(row.get("charge_id"))
        canonical = _text(row.get("canonical_charge_id"))
        if not source or not charge_id or not canonical:
            raise ValueError("charge mappings require source, charge_id and canonical_charge_id")
        key = (source, charge_id)
        if key in canonical_charges and canonical_charges[key] != canonical:
            raise ValueError("conflicting canonical charge mapping for %s:%s" % key)
        canonical_charges[key] = canonical
    charge_attributions: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    for row in _rows(mappings, "charge_attributions"):
        source = _text(row.get("source"))
        charge_id = _text(row.get("charge_id"))
        canonical = _text(row.get("canonical_charge_id"))
        task_id = _text(row.get("task_id"))
        grain = _text(row.get("grain")) or None
        if not task_id or (not canonical and (not source or not charge_id)):
            raise ValueError("charge attributions require task_id and either canonical_charge_id "
                             "or source + charge_id")
        if canonical and charge_id:
            raise ValueError("charge attribution must use either canonical_charge_id or source + charge_id")
        key = ("canonical", canonical) if canonical else ("source", source, charge_id)
        value = {"task_id": task_id, "grain": grain, "source_ref": _text(row.get("source_ref"))}
        if key in charge_attributions and charge_attributions[key] != value:
            raise ValueError("conflicting charge attribution for %s" % (key,))
        charge_attributions[key] = value
    objects: Dict[str, List[Dict[str, Any]]] = {kind: [] for kind in OBJECT_TYPES}
    object_keys = {}
    edges: List[Dict[str, Any]] = []
    edge_keys = set()
    associations: List[Dict[str, Any]] = []
    open_items: List[Dict[str, Any]] = []
    cost_rows = []

    def add_object(kind: str, row: Dict[str, Any], field: str, index: int) -> str:
        object_id = _object_id(kind, row)
        if not object_id:
            raise ValueError("%s mapping needs an explicit id" % kind)
        source = _text(row.get("source")) if kind in ("Request", "Span") else ""
        key = (kind, source, object_id)
        mapping_ref = _mapping_ref(field, index, row)
        if key in object_keys and object_keys[key] != mapping_ref:
            raise ValueError("conflicting %s object identity %s for source %s" % (kind, object_id, source))
        if key not in object_keys:
            item = {"type": kind, "id": object_id}
            if source:
                item["source"] = source
            item.update({name: value for name, value in row.items()
                         if name in ("task_id", "operation_id", "attempt_id", "type", "group",
                                     "comparable_group", "acceptance_rubric_ref", "observed_at",
                                     "quality_score", "retry_cost") and name != "type"})
            if kind == "Task" and row.get("type") is not None:
                item["task_type"] = row.get("type")
            item["provenance"] = _provenance(field, index, row)
            objects[kind].append(item)
            object_keys[key] = mapping_ref
        return object_id

    def add_edge(from_type: str, from_id: str, to_type: str, to_id: str,
                 field: str, index: int, row: Dict[str, Any], to_row: Dict[str, Any]) -> None:
        from_source = _text(row.get("source")) if from_type in ("Request", "Span") else ""
        to_source = _text(to_row.get("source")) if to_type in ("Request", "Span") else ""
        key = (from_type, from_source, from_id, to_type, to_source, to_id)
        if key in edge_keys:
            return
        edge = {
            "from_type": from_type, "from_id": from_id,
            "to_type": to_type, "to_id": to_id,
            "provenance": _provenance(field, index, row),
        }
        if from_source:
            edge["from_source"] = from_source
        if to_source:
            edge["to_source"] = to_source
        edges.append(edge)
        edge_keys.add(key)

    for observation_index, observation in enumerate(documents):
        source = _text(observation.get("source"))
        observation_id = (_text(observation.get("source_record_id"))
                          or _text(observation.get("economic_operation_id"))
                          or _text(observation.get("operation_id")))
        association_id = "observation-%d" % (observation_index + 1)
        association: Dict[str, Any] = {
            "association_id": association_id,
            "observation_id": observation_id,
            "source_record_id": _text(observation.get("source_record_id")) or observation_id,
            "source": source,
            "grain": _text(observation.get("grain")) or "event",
            "status": "unresolved",
            "request_id": None, "span_id": None, "attempt_id": None,
            "operation_id": None, "economic_operation_id": None,
            "task_id": None, "run_id": _text(observation.get("run_id")) or None,
            "candidate_ids": [],
        }
        provenance_refs = []
        source_ref = _text(observation.get("source_ref"))
        if not source_ref:
            source_ref = _text(observation.get("source_file")) or "telemetry:%s/%s" % (
                source, observation_id or association_id)
            location = (observation.get("provenance") or {}).get("location") \
                if isinstance(observation.get("provenance"), dict) else None
            if location is not None:
                source_ref += "#" + json.dumps(location, ensure_ascii=False, sort_keys=True)
        association["provenance"] = {"source_ref": source_ref, "mapping_refs": provenance_refs}

        obs_ext_ids = observation.get("external_ids") or {}
        direct = [
            (_idx, _row)
            for _idx, _row, _items in direct_by_source.get(source, ())
            if all(_text(obs_ext_ids.get(key)) == value for key, value in _items)
        ]
        protocol_field = ("requests" if _external(observation, "request_id") else
                          "spans" if _external(observation, "span_id") else "")
        protocol_external_field = "request_id" if protocol_field == "requests" else "span_id"
        if protocol_field == "requests":
            protocol_candidates = requests_index.get((source, _external(observation, "request_id")), [])
        elif protocol_field == "spans":
            protocol_candidates = spans_index.get((source, _external(observation, "span_id")), [])
        else:
            protocol_candidates = []
        if direct and protocol_field:
            association["status"] = "ambiguous"
            association["candidate_ids"] = ([_mapping_ref("observations", index, row)
                                             for index, row in direct] +
                                            [_object_id("Request" if protocol_field == "requests" else "Span", row)
                                             for _, row in protocol_candidates])
        elif len(direct) > 1:
            association["status"] = "ambiguous"
            association["candidate_ids"] = [_mapping_ref("observations", index, row)
                                            for index, row in direct]
        else:
            current_kind = ""
            current_id = ""
            current_row = None
            current_field = ""
            current_index = None
            if direct:
                current_index, current_row = direct[0]
                current_field = "observations"
                if _text(current_row.get("attempt_id")):
                    attempt_id = _text(current_row.get("attempt_id"))
                    attempt_candidates = attempts_index.get(attempt_id, [])
                    if len(attempt_candidates) == 1:
                        current_kind = "Attempt"
                        current_index, current_row = attempt_candidates[0]
                        current_field = "attempts"
                        current_id = attempt_id
                        provenance_refs.append(_mapping_ref("observations", direct[0][0], direct[0][1]))
                    elif len(attempt_candidates) > 1:
                        association["status"] = "ambiguous"
                        association["candidate_ids"] = [attempt_id]
                if not current_kind and association["status"] != "ambiguous":
                    association["candidate_ids"] = [_mapping_ref("observations", direct[0][0], direct[0][1])]
            else:
                candidates = protocol_candidates
                if len(candidates) > 1:
                    association["status"] = "ambiguous"
                    association["candidate_ids"] = [
                        _object_id("Request" if protocol_field == "requests" else "Span", row)
                        for _, row in candidates]
                elif candidates:
                    current_index, current_row = candidates[0]
                    current_field = protocol_field
                    current_kind = "Request" if protocol_field == "requests" else "Span"
                    current_id = _object_id(current_kind, current_row)

            chain = []
            if current_kind in ("Request", "Span"):
                chain.append((current_kind, current_id, current_row, current_field, current_index))
                next_id = _text(current_row.get("attempt_id"))
                candidates = attempts_index.get(next_id, []) if next_id else []
                if len(candidates) > 1:
                    association["status"] = "ambiguous"
                    association["candidate_ids"] = [next_id]
                elif not candidates:
                    association["status"] = "unresolved"
                else:
                    current_index, current_row = candidates[0]
                    current_field = "attempts"
                    current_kind, current_id = "Attempt", next_id
                    chain.append((current_kind, current_id, current_row, current_field, current_index))
            elif current_kind == "Attempt":
                chain.append((current_kind, current_id, current_row, current_field, current_index))

            if chain and association["status"] != "ambiguous":
                while chain[-1][0] != "Task":
                    kind, object_id, row, field, index = chain[-1]
                    if kind in ("Request", "Span"):
                        break
                    next_field = "operations" if kind == "Attempt" else "tasks"
                    next_kind = "Operation" if kind == "Attempt" else "Task"
                    if kind == "Attempt":
                        next_id = _text(row.get("economic_operation_id")) or _text(row.get("operation_id"))
                        candidates = operations_index.get(next_id, []) if next_id else []
                    else:
                        next_id = _text(row.get("task_id"))
                        candidates = tasks_index.get(next_id, []) if next_id else []
                    if len(candidates) > 1:
                        association["status"] = "ambiguous"
                        association["candidate_ids"] = [next_id]
                        break
                    if not candidates:
                        association["status"] = "unresolved"
                        break
                    next_index, next_row = candidates[0]
                    chain.append((next_kind, next_id, next_row, next_field, next_index))

            if chain:
                for kind, object_id, row, field, index in chain:
                    add_object(kind, row, field, index)
                    association[kind.lower() + "_id"] = object_id
                    ref = _mapping_ref(field, index, row)
                    if ref not in provenance_refs:
                        provenance_refs.append(ref)
                if association["status"] != "ambiguous":
                    for left, right in zip(chain, chain[1:]):
                        add_edge(left[0], left[1], right[0], right[1],
                                 left[3], left[4], left[2], right[2])
                    if chain[-1][0] == "Task":
                        association["status"] = "associated"
                        charge_ids = {_text(observation.get("charge_id")) or _external(observation, "charge_id")}
                        charge_ids.update(_text(item[2].get("charge_id")) for item in chain)
                        charge_ids.discard("")
                        charge_id = next(iter(charge_ids)) if len(charge_ids) == 1 else ""
                        financial_status = "difference" if len(charge_ids) > 1 else None
                        if len(charge_ids) > 1:
                            open_items.append({"code": "ambiguous_charge", "association_id": association_id,
                                               "charge_ids": sorted(charge_ids), "status": "open"})
                        canonical = canonical_charges.get((source, charge_id)) if charge_id else None
                        scoped_charge_id = ("canonical:" + _identity_component(canonical) if canonical else
                                            "source:" + _identity_component(source) + ":" +
                                            _identity_component(charge_id) if charge_id else "")
                        charge_key = (("canonical", canonical) if canonical else
                                      ("source", source, charge_id)) if charge_id else None
                        cost_rows.append({
                            "association": association, "observation": observation,
                            "source_ref": source_ref, "charge_id": scoped_charge_id,
                            "source_charge_id": charge_id or None, "charge_key": charge_key,
                            "financial_status": financial_status,
                        })

        if association["status"] in ("unresolved", "ambiguous"):
            code = association["status"] + "_association"
            open_items.append({
                "code": code, "association_id": association_id,
                "observation_id": observation_id, "candidate_ids": association["candidate_ids"],
                "status": "open",
            })
        associations.append(association)

    partitions: Dict[Tuple[str, str, Optional[str]], List[Any]] = {}
    # OVO task state and evaluation costs can be attributed, but reconciliation
    # still requires separately supplied financial records.
    cost_rows = [
        row for row in cost_rows
        if row["association"]["source"] not in {"ovo-eval", "ovo-task-result"}
    ]
    for cost_row in cost_rows:
        association = cost_row["association"]
        observation = cost_row["observation"]
        currency = _text(observation.get("currency")).upper() or None
        key = (association["task_id"], association["grain"], currency)
        cost_row["partition"] = key
        partitions.setdefault(key, []).append(cost_row)
        if observation.get("cost") in (None, "") or observation.get("unknown_cost") is True:
            open_items.append({"code": "unknown_cost", "association_id": association["association_id"],
                               "task_id": key[0], "grain": key[1], "currency": currency, "status": "open"})
        if currency is None:
            open_items.append({"code": "unknown_currency", "association_id": association["association_id"],
                               "task_id": key[0], "grain": key[1], "currency": None, "status": "open"})

    charge_groups: Dict[Tuple[str, ...], List[Dict[str, Any]]] = {}
    for cost_row in cost_rows:
        if cost_row["charge_key"]:
            charge_groups.setdefault(cost_row["charge_key"], []).append(cost_row)
    charge_findings: Dict[Tuple[str, str, Optional[str]], List[Dict[str, Any]]] = {}
    unallocated_charges: List[Dict[str, Any]] = []
    for charge_key, rows in charge_groups.items():
        if len(rows) < 2:
            continue
        charge_id = rows[0]["charge_id"]
        association_ids = [row["association"]["association_id"] for row in rows]
        partition_keys = []
        for row in rows:
            if row["partition"] not in partition_keys:
                partition_keys.append(row["partition"])
        signatures = {_charge_signature(row) for row in rows}
        if any(amount is None or currency is None for amount, currency in signatures):
            finding = {
                "code": "charge_coverage_unknown", "severity": "review", "id": charge_id,
                "charge_id": charge_id, "association_ids": association_ids,
                "message": "charge amount/currency coverage is unknown; no representation is suppressible",
            }
            for row in rows:
                if row["financial_status"] is None:
                    row["financial_status"] = "difference"
                charge_findings.setdefault(row["partition"], []).append(dict(finding))
            open_items.append({
                "code": "charge_coverage_unknown", "charge_id": charge_id,
                "association_ids": association_ids,
                "partitions": [_partition_ref(key) for key in partition_keys],
                "status": "open",
            })
            continue
        conflicting = len(signatures) > 1
        if conflicting:
            finding = {
                "code": "charge_amount_mismatch", "severity": "review", "id": charge_id,
                "charge_id": charge_id, "association_ids": association_ids,
                "message": "charge has conflicting amount/currency across the global identity registry",
            }
            for row in rows:
                if row["financial_status"] is None:
                    row["financial_status"] = "difference"
                charge_findings.setdefault(row["partition"], []).append(dict(finding))
            open_items.append({
                "code": "charge_amount_mismatch", "charge_id": charge_id,
                "association_ids": association_ids,
                "partitions": [_partition_ref(key) for key in partition_keys],
                "status": "open",
            })
            continue
        if len(partition_keys) > 1:
            attribution = charge_attributions.get(charge_key) or {}
            target = None
            if attribution:
                candidates = [key for key in partition_keys
                              if key[0] == attribution["task_id"]
                              and (not attribution["grain"] or key[1] == attribution["grain"])]
                if len(candidates) == 1:
                    target = candidates[0]
            if target is not None:
                finding = {
                    "code": "charge_attributed", "severity": "review", "id": charge_id,
                    "charge_id": charge_id, "association_ids": association_ids,
                    "message": "explicit attribution assigns this shared charge to one partition",
                }
                for row in rows:
                    if row["partition"] != target:
                        row["financial_status"] = "represented_by_bill"
                    charge_findings.setdefault(row["partition"], []).append(dict(finding))
            else:
                amount, currency = next(iter(signatures))
                finding = {
                    "code": "charge_attribution_unknown", "severity": "review", "id": charge_id,
                    "charge_id": charge_id, "association_ids": association_ids,
                    "message": ("shared charge has no explicit task attribution; "
                                "no partition may claim it by input order"),
                }
                for row in rows:
                    row["financial_status"] = "unallocated"
                    charge_findings.setdefault(row["partition"], []).append(dict(finding))
                unallocated_charges.append({
                    "charge_id": charge_id, "amount": amount, "currency": currency,
                    "association_ids": association_ids,
                    "partitions": [_partition_ref(key) for key in partition_keys],
                    "attribution": attribution or None,
                    "reason": ("attribution does not match exactly one partition" if attribution
                               else "shared charge has no explicit task attribution"),
                    "status": "open",
                })
                open_items.append({
                    "code": "charge_attribution_unknown", "charge_id": charge_id,
                    "association_ids": association_ids,
                    "partitions": [_partition_ref(key) for key in partition_keys],
                    "status": "open",
                })
        elif charge_attributions.get(charge_key):
            attribution = charge_attributions[charge_key]
            if attribution["task_id"] not in {key[0] for key in partition_keys}:
                open_items.append({
                    "code": "charge_attribution_unmatched", "charge_id": charge_id,
                    "association_ids": association_ids,
                    "partitions": [_partition_ref(key) for key in partition_keys],
                    "attribution": attribution,
                    "status": "open",
                })

    raw_charge_groups: Dict[str, List[Dict[str, Any]]] = {}
    for cost_row in cost_rows:
        if cost_row["source_charge_id"]:
            raw_charge_groups.setdefault(cost_row["source_charge_id"], []).append(cost_row)
    for source_charge_id, rows in raw_charge_groups.items():
        sources = {_text(row["association"].get("source")) for row in rows}
        if len(sources) < 2 or len({row["charge_key"] for row in rows}) < 2:
            continue
        association_ids = [row["association"]["association_id"] for row in rows]
        partition_keys = []
        for row in rows:
            if row["partition"] not in partition_keys:
                partition_keys.append(row["partition"])
        charge_ids = sorted(row["charge_id"] for row in rows)
        open_items.append({
            "code": "cross_source_charge_collision", "source_charge_id": source_charge_id,
            "charge_ids": charge_ids, "association_ids": association_ids,
            "partitions": [_partition_ref(key) for key in partition_keys],
            "status": "open",
        })
        for row in rows:
            charge_findings.setdefault(row["partition"], []).append({
                "code": "cross_source_charge_collision", "severity": "review",
                "id": row["charge_id"], "charge_id": row["charge_id"],
                "source_charge_id": source_charge_id, "association_ids": association_ids,
                "message": "same source-local charge ID occurs in multiple sources without one explicit canonical mapping",
            })

    economics = []
    period = mappings.get("period") or {"start": "unknown", "end": "unknown"}
    if not isinstance(period, dict) or not period.get("start") or not period.get("end"):
        raise ValueError("identity mapping period requires explicit start/end")
    outcomes = _rows(mappings, "outcomes")
    outcomes_by_task: Dict[str, List[Dict[str, Any]]] = {}
    for _row in outcomes:
        outcomes_by_task.setdefault(_text(_row.get("task_id")), []).append(_row)
    task_by_id = {_text(row.get("task_id")): row for row in mapping_rows["tasks"]}
    for (task_id, grain, currency), rows in partitions.items():
        usage = []
        runs = {}
        for cost_row in rows:
            association = cost_row["association"]
            observation = cost_row["observation"]
            if association.get("operation_id") and not association.get("economic_operation_id"):
                association["economic_operation_id"] = association["operation_id"]
            run_id = _text(observation.get("run_id")) or _text(association.get("run_id")) or association["attempt_id"]
            runs[run_id] = {"run_id": run_id, "task_id": task_id, "attempt_id": association["attempt_id"]}
            usage_row = {
                "usage_id": association["association_id"],
                "run_id": run_id,
                "financialized": True,
                "cost": observation.get("cost"),
                "currency": currency or "",
                "source_ref": cost_row["source_ref"],
                "charge_id": cost_row["charge_id"],
                "grain": grain,
            }
            if cost_row["financial_status"]:
                usage_row["financial_status"] = cost_row["financial_status"]
            usage.append(usage_row)
        task = dict(task_by_id[task_id])
        case = {
            "schema_version": "1.0",
            "case_id": "telemetry:%s:%s:%s" % (task_id, grain, currency or "UNKNOWN"),
            "currency": currency or "UNKNOWN",
            "period": period,
            "tasks": [task],
            "runs": list(runs.values()),
            "usage": usage,
            "cost_items": [],
            "outcomes": outcomes_by_task.get(task_id, []),
        }
        result = task_economics.evaluate(case)
        partition_key = (task_id, grain, currency)
        for finding in charge_findings.get(partition_key, []):
            if finding not in result["findings"]:
                result["findings"].append(finding)
        economics.append({
            "task_id": task_id, "grain": grain, "currency": currency,
            "case": case, "result": result,
        })

    return {
        "kind": "verovo.telemetry-identity-projection",
        "objects": objects, "edges": edges, "associations": associations,
        "economics": economics, "open_items": open_items,
        "unallocated_charges": unallocated_charges,
        "counts": {
            "observations": len(documents),
            "associated": sum(row["status"] == "associated" for row in associations),
            "unresolved": sum(row["status"] == "unresolved" for row in associations),
            "ambiguous": sum(row["status"] == "ambiguous" for row in associations),
        },
        "boundary": BOUNDARY,
    }


def project_identity_chains(batch_or_documents: Any, mappings: Dict[str, Any], *,
                            backend: Optional[str] = None, binary: Optional[str] = None) -> Dict[str, Any]:
    from .identity_chain_kernel import run_identity_chains
    return run_identity_chains(batch_or_documents, mappings, backend=backend, binary=binary)
