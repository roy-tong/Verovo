#!/usr/bin/env python3
"""V-02: explicit identity edges feed partitioned canonical task economics."""
import unittest
from decimal import Decimal
from unittest.mock import patch

import _support  # noqa: F401

from verovo_healthcheck import telemetry_adapter, telemetry_identity


def observation(source, external_ids, **changes):
    row = {
        "schema": telemetry_adapter.SCHEMA,
        "source": source,
        "source_version": source + "-test",
        "operation_id": next(iter(external_ids.values())),
        "model": "same-model",
        "input_tokens": 1,
        "output_tokens": 1,
        "cost": "1.00",
        "currency": "USD",
        "unknown_cost": False,
        "observed_at": "2026-12-01T00:00:00Z",
        "ingested_at": "2026-12-01T01:00:00Z",
        "grain": "request" if "request_id" in external_ids else "span",
        "external_ids": external_ids,
        "identity_status": "identified",
        "provenance": {"source": source},
        "source_ref": source + ":fixture",
        "boundary": telemetry_adapter.BOUNDARY,
    }
    row.update(changes)
    return row


def chain_mappings():
    return {
        "requests": [
            {"id": "request-1", "source": "litellm", "request_id": "r1", "attempt_id": "attempt-1"},
            {"id": "request-2", "source": "litellm", "request_id": "r2", "attempt_id": "attempt-2"},
        ],
        "spans": [
            {"id": "span-object-1", "source": "otel", "span_id": "s1", "attempt_id": "attempt-3"},
        ],
        "attempts": [
            {"attempt_id": "attempt-1", "operation_id": "operation-1"},
            {"attempt_id": "attempt-2", "operation_id": "operation-1"},
            {"attempt_id": "attempt-3", "operation_id": "operation-2"},
        ],
        "operations": [
            {"operation_id": "operation-1", "task_id": "task-1"},
            {"operation_id": "operation-2", "task_id": "task-1"},
        ],
        "tasks": [{"task_id": "task-1", "type": "support"}],
        "period": {"start": "2026-12-01", "end": "2026-12-02"},
    }


def shared_charge_documents():
    return [observation("source-a", {"request_id": "request-a"}, charge_id="charge-a"),
            observation("source-b", {"request_id": "request-b"}, charge_id="charge-b")]


def shared_charge_mappings():
    mappings = chain_mappings()
    mappings["requests"] = [
        {"id": "request-a", "source": "source-a", "request_id": "request-a", "attempt_id": "attempt-1"},
        {"id": "request-b", "source": "source-b", "request_id": "request-b", "attempt_id": "attempt-2"},
    ]
    mappings["attempts"] = [
        {"attempt_id": "attempt-1", "operation_id": "operation-1"},
        {"attempt_id": "attempt-2", "operation_id": "operation-2"},
    ]
    mappings["operations"] = [
        {"operation_id": "operation-1", "task_id": "task-1"},
        {"operation_id": "operation-2", "task_id": "task-2"},
    ]
    mappings["tasks"] = [{"task_id": "task-1"}, {"task_id": "task-2"}]
    mappings["charge_mappings"] = [
        {"source": "source-a", "charge_id": "charge-a", "canonical_charge_id": "bill-shared"},
        {"source": "source-b", "charge_id": "charge-b", "canonical_charge_id": "bill-shared"},
    ]
    return mappings


def economics_signature(result):
    rows = {}
    for row in result["economics"]:
        rows[(row["task_id"], row["grain"], row["currency"])] = (
            row["result"]["totals"]["attributed_cost_subtotal"],
            row["result"]["totals"]["fully_loaded_cost"],
        )
    pool = sorted((row["charge_id"], str(row["amount"]), str(row["currency"]))
                  for row in result["unallocated_charges"])
    return rows, pool


class TelemetryIdentityTest(unittest.TestCase):
    def test_explicit_chain_preserves_retries_and_provenance(self):
        batches = [
            telemetry_adapter.normalize([
                {"request_id": "r1", "model": "same", "response_cost": 1},
                {"request_id": "r2", "model": "same", "response_cost": 1},
            ], "litellm"),
            telemetry_adapter.normalize([{"span_id": "s1", "model": "same"}], "otel"),
        ]
        result = telemetry_identity.associate(batches, chain_mappings())
        self.assertEqual(3, len(result["associations"]))
        self.assertTrue(all(row["status"] == "associated" for row in result["associations"]))
        attempts = {row["id"] for row in result["objects"]["Attempt"]}
        self.assertEqual({"attempt-1", "attempt-2", "attempt-3"}, attempts)
        self.assertEqual(2, len([edge for edge in result["edges"]
                                 if edge["to_id"] == "operation-1"
                                 and edge["to_type"] == "Operation"]))
        self.assertTrue(all(edge["provenance"]["mapping_ref"] for edge in result["edges"]))
        self.assertEqual({"Request", "Span", "Attempt", "Operation", "Task"},
                         set(result["objects"]))

    def test_unresolved_and_ambiguous_are_distinct_and_never_use_similarity(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "model": "same", "response_cost": 1,
             "startTime": "2026-12-01T00:00:00Z"},
            {"request_id": "unmapped", "model": "same", "response_cost": 1,
             "startTime": "2026-12-01T00:00:00Z"},
        ], "litellm")
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "litellm", "request_id": "r1", "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "litellm", "request_id": "r1", "attempt_id": "attempt-2"},
        ]
        result = telemetry_identity.associate(batch, mappings)
        by_operation = {row["observation_id"]: row for row in result["associations"]}
        self.assertEqual("ambiguous", by_operation["r1"]["status"])
        self.assertEqual({"request-a", "request-b"}, set(by_operation["r1"]["candidate_ids"]))
        self.assertEqual("unresolved", by_operation["unmapped"]["status"])
        self.assertEqual([], by_operation["unmapped"]["candidate_ids"])
        self.assertEqual([], result["economics"])
        self.assertEqual({"ambiguous_association", "unresolved_association"},
                         {row["code"] for row in result["open_items"]})

    def test_same_external_id_in_different_sources_is_source_scoped(self):
        documents = [
            observation("source-a", {"request_id": "shared"}),
            observation("source-b", {"request_id": "shared"}),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "source-a", "request_id": "shared", "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "source-b", "request_id": "shared", "attempt_id": "attempt-2"},
        ]
        mappings["attempts"] = [
            {"attempt_id": "attempt-1", "operation_id": "operation-1"},
            {"attempt_id": "attempt-2", "operation_id": "operation-2"},
        ]
        result = telemetry_identity.associate(documents, mappings)
        self.assertEqual(["associated", "associated"],
                         [row["status"] for row in result["associations"]])
        self.assertEqual({"request-a", "request-b"},
                         {row["request_id"] for row in result["associations"]})

    def test_same_charge_id_in_different_sources_stays_open_and_never_suppresses_cost(self):
        documents = [
            observation("source-a", {"request_id": "request-a"}, charge_id="shared-charge"),
            observation("source-b", {"request_id": "request-b"}, charge_id="shared-charge"),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "source-a", "request_id": "request-a",
             "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "source-b", "request_id": "request-b",
             "attempt_id": "attempt-2"},
        ]
        result = telemetry_identity.associate(documents, mappings)

        economics = result["economics"][0]["result"]
        self.assertEqual("2.00", economics["totals"]["fully_loaded_cost"])
        usage = result["economics"][0]["case"]["usage"]
        self.assertEqual({"source:source-a:shared-charge", "source:source-b:shared-charge"},
                         {row["charge_id"] for row in usage})
        self.assertTrue(all(row.get("financial_status") != "represented_by_bill" for row in usage))
        collision = next(row for row in result["open_items"]
                         if row["code"] == "cross_source_charge_collision")
        self.assertEqual("shared-charge", collision["source_charge_id"])
        self.assertEqual({"source:source-a:shared-charge", "source:source-b:shared-charge"},
                         set(collision["charge_ids"]))

    def test_charge_namespace_encoding_prevents_delimiter_collisions(self):
        documents = [
            observation("source:a", {"request_id": "request-a"}, charge_id="shared"),
            observation("source", {"request_id": "request-b"}, charge_id="a:shared"),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "source:a", "request_id": "request-a",
             "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "source", "request_id": "request-b",
             "attempt_id": "attempt-2"},
        ]
        result = telemetry_identity.associate(documents, mappings)

        usage = result["economics"][0]["case"]["usage"]
        self.assertEqual({"source:source%3Aa:shared", "source:source:a%3Ashared"},
                         {row["charge_id"] for row in usage})
        self.assertEqual("2.00", result["economics"][0]["result"]["totals"]["fully_loaded_cost"])

    def test_literal_canonical_source_does_not_collide_with_explicit_canonical_charge(self):
        documents = [
            observation("canonical", {"request_id": "request-a"}, charge_id="bill-1"),
            observation("source-b", {"request_id": "request-b"}, charge_id="local-b"),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "canonical", "request_id": "request-a",
             "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "source-b", "request_id": "request-b",
             "attempt_id": "attempt-2"},
        ]
        mappings["charge_mappings"] = [
            {"source": "source-b", "charge_id": "local-b", "canonical_charge_id": "bill-1"},
        ]
        result = telemetry_identity.associate(documents, mappings)

        usage = result["economics"][0]["case"]["usage"]
        self.assertEqual({"source:canonical:bill-1", "canonical:bill-1"},
                         {row["charge_id"] for row in usage})
        self.assertEqual("2.00", result["economics"][0]["result"]["totals"]["fully_loaded_cost"])

    def test_cross_source_charge_dedupe_requires_explicit_canonical_mapping(self):
        documents = [
            observation("source-a", {"request_id": "request-a"}, charge_id="source-a-charge"),
            observation("source-b", {"request_id": "request-b"}, charge_id="source-b-charge"),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-a", "source": "source-a", "request_id": "request-a",
             "attempt_id": "attempt-1"},
            {"id": "request-b", "source": "source-b", "request_id": "request-b",
             "attempt_id": "attempt-2"},
        ]
        mappings["attempts"] = [
            {"attempt_id": "attempt-1", "operation_id": "operation-1"},
            {"attempt_id": "attempt-2", "operation_id": "operation-2"},
        ]
        mappings["operations"] = [
            {"operation_id": "operation-1", "task_id": "task-1"},
            {"operation_id": "operation-2", "task_id": "task-2"},
        ]
        mappings["tasks"] = [{"task_id": "task-1"}, {"task_id": "task-2"}]
        mappings["charge_mappings"] = [
            {"source": "source-a", "charge_id": "source-a-charge",
             "canonical_charge_id": "bill-1"},
            {"source": "source-b", "charge_id": "source-b-charge",
             "canonical_charge_id": "bill-1"},
        ]
        result = telemetry_identity.associate(documents, mappings)

        partitions = {row["task_id"]: row for row in result["economics"]}
        for partition in partitions.values():
            self.assertEqual("0.00", partition["result"]["totals"]["attributed_cost_subtotal"])
            self.assertIsNone(partition["result"]["totals"]["fully_loaded_cost"])
        self.assertEqual(1, len(result["unallocated_charges"]))
        self.assertEqual(Decimal("1"), Decimal(result["unallocated_charges"][0]["amount"]))
        self.assertEqual({"canonical:bill-1"},
                         {row["charge_id"] for partition in partitions.values()
                          for row in partition["case"]["usage"]})
        self.assertIn("charge_attribution_unknown",
                      {row["code"] for row in result["open_items"]})

    def test_cost_partitions_reuse_canonical_economics_and_keep_unknowns_open(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": "1.00", "currency": "USD", "charge_id": "charge-1"},
            {"request_id": "r2", "response_cost": "1.00", "currency": "USD", "charge_id": "charge-1"},
            {"request_id": "r3", "response_cost": "2.00", "currency": "EUR"},
            {"request_id": "r4", "currency": "USD"},
            {"request_id": "r5", "response_cost": "7.00"},
        ], "litellm")
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "request-" + str(index), "source": "litellm", "request_id": "r" + str(index),
             "attempt_id": "attempt-" + str(index)}
            for index in range(1, 6)
        ]
        mappings["attempts"] = [
            {"attempt_id": "attempt-" + str(index), "operation_id": "operation-1"}
            for index in range(1, 6)
        ]
        mappings["operations"] = [{"operation_id": "operation-1", "task_id": "task-1"}]
        with patch.object(telemetry_identity.task_economics, "evaluate",
                          wraps=telemetry_identity.task_economics.evaluate) as evaluate:
            result = telemetry_identity.associate(batch, mappings)
        self.assertEqual(3, evaluate.call_count)
        partitions = {(row["task_id"], row["grain"], row["currency"]): row
                      for row in result["economics"]}
        self.assertEqual({("task-1", "request", "USD"),
                          ("task-1", "request", "EUR"),
                          ("task-1", "request", None)}, set(partitions))
        usd = partitions[("task-1", "request", "USD")]["result"]
        self.assertEqual("1.00", usd["totals"]["attributed_cost_subtotal"])
        self.assertIsNone(usd["totals"]["fully_loaded_cost"])
        self.assertTrue(any(row["code"] == "duplicate_charge" for row in usd["findings"]))
        eur = partitions[("task-1", "request", "EUR")]["result"]
        self.assertEqual("2.00", eur["totals"]["fully_loaded_cost"])
        self.assertIsNone(partitions[("task-1", "request", None)]["result"]
                          ["totals"]["fully_loaded_cost"])
        self.assertIn("unknown_cost", {row["code"] for row in result["open_items"]})
        self.assertIn("unknown_currency", {row["code"] for row in result["open_items"]})
        self.assertNotIn("totals", result)
        self.assertIn("not a verified bill", result["boundary"])

    def test_same_task_and_currency_never_mix_request_and_session_grain(self):
        request_batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 1, "currency": "USD"},
        ], "litellm")
        session_batch = telemetry_adapter.normalize([
            {"session": "session-1", "total_cost": 5, "currency": "USD"},
        ], "ccusage")
        mappings = chain_mappings()
        mappings["requests"] = [{"id": "request-1", "source": "litellm", "request_id": "r1",
                                 "attempt_id": "attempt-1"}]
        mappings["observations"] = [{"source": "ccusage", "external_ids": {"session_id": "session-1"},
                                     "attempt_id": "attempt-session"}]
        mappings["attempts"] += [{"attempt_id": "attempt-session", "operation_id": "operation-session"}]
        mappings["operations"] += [{"operation_id": "operation-session", "task_id": "task-1"}]
        result = telemetry_identity.associate([request_batch, session_batch], mappings)
        self.assertEqual({("task-1", "request", "USD"), ("task-1", "session", "USD")},
                         {(row["task_id"], row["grain"], row["currency"])
                          for row in result["economics"]})

    def test_shared_charge_across_tasks_is_unallocated_not_first_come(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 1, "currency": "USD", "charge_id": "shared-charge"},
            {"request_id": "r2", "response_cost": 1, "currency": "USD", "charge_id": "shared-charge"},
        ], "litellm")
        mappings = chain_mappings()
        mappings["attempts"] = [
            {"attempt_id": "attempt-1", "operation_id": "operation-1"},
            {"attempt_id": "attempt-2", "operation_id": "operation-2"},
        ]
        mappings["operations"] = [
            {"operation_id": "operation-1", "task_id": "task-1"},
            {"operation_id": "operation-2", "task_id": "task-2"},
        ]
        mappings["tasks"] = [{"task_id": "task-1"}, {"task_id": "task-2"}]
        result = telemetry_identity.associate(batch, mappings)
        partitions = {row["task_id"]: row for row in result["economics"]}
        self.assertEqual("0.00", partitions["task-1"]["result"]["totals"]["attributed_cost_subtotal"])
        self.assertEqual("0.00", partitions["task-2"]["result"]["totals"]["attributed_cost_subtotal"])
        for partition in partitions.values():
            self.assertIsNone(partition["result"]["totals"]["fully_loaded_cost"])
            self.assertTrue(any(row["code"] == "charge_attribution_unknown"
                                for row in partition["result"]["findings"]))
        self.assertEqual(1, len(result["unallocated_charges"]))
        self.assertEqual(Decimal("1"), Decimal(result["unallocated_charges"][0]["amount"]))
        self.assertNotIn("totals", result)

    def test_charge_exact_repeat_across_request_and_session_grains_is_unallocated(self):
        request_batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 1, "currency": "USD", "charge_id": "shared-charge"},
        ], "litellm")
        session_batch = telemetry_adapter.normalize([
            {"session": "session-1", "total_cost": 1, "currency": "USD", "charge_id": "shared-charge"},
        ], "ccusage")
        mappings = chain_mappings()
        mappings["requests"] = [mappings["requests"][0]]
        mappings["observations"] = [{"source": "ccusage", "external_ids": {"session_id": "session-1"},
                                     "attempt_id": "attempt-3"}]
        mappings["charge_mappings"] = [
            {"source": "litellm", "charge_id": "shared-charge", "canonical_charge_id": "bill-shared"},
            {"source": "ccusage", "charge_id": "shared-charge", "canonical_charge_id": "bill-shared"},
        ]
        result = telemetry_identity.associate([request_batch, session_batch], mappings)
        partitions = {row["grain"]: row for row in result["economics"]}
        for partition in partitions.values():
            self.assertEqual("0.00", partition["result"]["totals"]["attributed_cost_subtotal"])
            self.assertIsNone(partition["result"]["totals"]["fully_loaded_cost"])
        self.assertEqual(1, len(result["unallocated_charges"]))
        self.assertEqual(Decimal("1"), Decimal(result["unallocated_charges"][0]["amount"]))

    def test_charge_cross_currency_conflict_is_open_in_every_affected_partition(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 1, "currency": "USD", "charge_id": "shared-charge"},
            {"request_id": "r2", "response_cost": 1, "currency": "EUR", "charge_id": "shared-charge"},
        ], "litellm")
        result = telemetry_identity.associate(batch, chain_mappings())
        self.assertEqual(2, len(result["economics"]))
        for partition in result["economics"]:
            self.assertIsNone(partition["result"]["totals"]["fully_loaded_cost"])
            self.assertTrue(any(row["code"] == "charge_amount_mismatch"
                                for row in partition["result"]["findings"]))
        conflict = next(row for row in result["open_items"]
                        if row["code"] == "charge_amount_mismatch")
        self.assertEqual("source:litellm:shared-charge", conflict["charge_id"])
        self.assertEqual(2, len(conflict["association_ids"]))
        self.assertNotIn("totals", result)

    def test_ambiguous_charge_id_cannot_produce_complete_precise_cost(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 5, "currency": "USD", "charge_id": "observation-charge"},
        ], "litellm")
        mappings = chain_mappings()
        mappings["requests"] = [dict(mappings["requests"][0], charge_id="mapping-charge")]
        mappings["requests"][0]["request_id"] = "r1"
        result = telemetry_identity.associate(batch, mappings)
        self.assertIn("ambiguous_charge", {row["code"] for row in result["open_items"]})
        economics = result["economics"][0]["result"]
        self.assertEqual("0.00", economics["totals"]["attributed_cost_subtotal"])
        self.assertIsNone(economics["totals"]["fully_loaded_cost"])
        self.assertTrue(economics["unallocated"])

    def test_unidentified_exact_repeat_is_deduplicated_before_explicit_economics(self):
        rows = [
            {"trace_id": "trace-1", "attributes": {"verovo.cost": 1, "verovo.currency": "USD"}},
            {"trace_id": "trace-1", "attributes": {"verovo.cost": 1, "verovo.currency": "USD"}},
            {"trace_id": "trace-1", "attributes": {"verovo.cost": 2, "verovo.currency": "USD"}},
        ]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            telemetry_adapter.normalize(rows[:2], "otel")
        batch = telemetry_adapter.normalize(rows, "otel", strict=False)
        self.assertEqual((3, 2, 1, 0), tuple(batch[key] for key in
                                             ("raw", "accepted", "duplicates", "invalid")))
        mappings = chain_mappings()
        mappings["observations"] = [{"source": "otel", "external_ids": {"trace_id": "trace-1"},
                                     "attempt_id": "attempt-1"}]
        mappings["requests"] = []
        mappings["spans"] = []
        result = telemetry_identity.associate(batch, mappings)
        self.assertEqual(2, result["counts"]["associated"])
        self.assertEqual("3.00", result["economics"][0]["result"]["totals"]["fully_loaded_cost"])

    def test_direct_mapping_cannot_override_protocol_candidate(self):
        batch = telemetry_adapter.normalize([
            {"request_id": "r1", "response_cost": 1, "currency": "USD"},
        ], "litellm")
        mappings = chain_mappings()
        mappings["requests"] = [mappings["requests"][0]]
        mappings["observations"] = [{"source": "litellm", "external_ids": {"request_id": "r1"},
                                     "attempt_id": "attempt-2"}]
        result = telemetry_identity.associate(batch, mappings)
        self.assertEqual("ambiguous", result["associations"][0]["status"])
        self.assertEqual([], result["economics"])
        self.assertIn("ambiguous_association", {row["code"] for row in result["open_items"]})

    def test_same_request_object_id_in_different_sources_does_not_collapse(self):
        documents = [
            observation("source-a", {"request_id": "external-a"}),
            observation("source-b", {"request_id": "external-b"}),
        ]
        mappings = chain_mappings()
        mappings["requests"] = [
            {"id": "shared-request-object", "source": "source-a", "request_id": "external-a",
             "attempt_id": "attempt-1"},
            {"id": "shared-request-object", "source": "source-b", "request_id": "external-b",
             "attempt_id": "attempt-2"},
        ]
        mappings["attempts"] = [
            {"attempt_id": "attempt-1", "operation_id": "operation-1"},
            {"attempt_id": "attempt-2", "operation_id": "operation-2"},
        ]
        result = telemetry_identity.associate(documents, mappings)
        requests = result["objects"]["Request"]
        self.assertEqual(2, len(requests))
        self.assertEqual({"source-a", "source-b"}, {row["source"] for row in requests})
        request_edges = [row for row in result["edges"] if row["from_type"] == "Request"]
        self.assertEqual({"source-a", "source-b"}, {row["from_source"] for row in request_edges})

    def test_charge_attribution_is_permutation_invariant(self):
        forwards = telemetry_identity.associate(shared_charge_documents(), shared_charge_mappings())
        backwards = telemetry_identity.associate(list(reversed(shared_charge_documents())),
                                                 shared_charge_mappings())
        self.assertEqual(economics_signature(forwards), economics_signature(backwards))
        self.assertEqual(1, len(forwards["unallocated_charges"]))
        self.assertEqual(Decimal("1"), Decimal(forwards["unallocated_charges"][0]["amount"]))

    def test_association_is_idempotent_for_the_same_documents(self):
        first = telemetry_identity.associate(shared_charge_documents(), shared_charge_mappings())
        second = telemetry_identity.associate(shared_charge_documents(), shared_charge_mappings())
        self.assertEqual(economics_signature(first), economics_signature(second))
        self.assertEqual(1, len(first["unallocated_charges"]))
        self.assertEqual(first["open_items"], second["open_items"])

    def test_explicit_charge_attribution_assigns_one_task_in_any_order(self):
        mappings = shared_charge_mappings()
        mappings["charge_attributions"] = [
            {"canonical_charge_id": "bill-shared", "task_id": "task-1"}]
        forwards = telemetry_identity.associate(shared_charge_documents(), mappings)
        backwards = telemetry_identity.associate(list(reversed(shared_charge_documents())), mappings)
        for result in (forwards, backwards):
            partitions = {row["task_id"]: row for row in result["economics"]}
            self.assertEqual("1.00",
                             partitions["task-1"]["result"]["totals"]["attributed_cost_subtotal"])
            self.assertEqual("0.00",
                             partitions["task-2"]["result"]["totals"]["attributed_cost_subtotal"])
            self.assertEqual([], result["unallocated_charges"])
        self.assertEqual(economics_signature(forwards), economics_signature(backwards))

    def assert_unknown_charge_partitions_open(self, result):
        self.assertEqual(2, len(result["economics"]))
        for partition in result["economics"]:
            with self.subTest(partition=(partition["task_id"], partition["grain"],
                                          partition["currency"])):
                economics = partition["result"]
                self.assertIsNone(economics["totals"]["fully_loaded_cost"])
                self.assertEqual("unknown", economics["totals"]["cost_status"])
                self.assertTrue(economics["unallocated"])
                self.assertEqual("open", economics["allocation_coverage"][0]["status"])
                self.assertEqual("partial_result", economics["task_result"]["status"])
                self.assertTrue(all(row.get("financial_status") != "represented_by_bill"
                                    for row in partition["case"]["usage"]))
                self.assertTrue(any(row["code"] == "charge_coverage_unknown"
                                    for row in economics["findings"]))
        self.assertIn("charge_coverage_unknown", {row["code"] for row in result["open_items"]})
        self.assertNotIn("totals", result)

    def test_unknown_charge_signatures_stay_open_across_tasks(self):
        for mode in ("cost", "currency", "both"):
            with self.subTest(mode=mode):
                rows = []
                for request_id in ("r1", "r2"):
                    row = {"request_id": request_id, "charge_id": "shared-unknown"}
                    if mode not in ("cost", "both"):
                        row["response_cost"] = 1
                    if mode not in ("currency", "both"):
                        row["currency"] = "USD"
                    rows.append(row)
                batch = telemetry_adapter.normalize(rows, "litellm")
                mappings = chain_mappings()
                mappings["attempts"] = [
                    {"attempt_id": "attempt-1", "operation_id": "operation-1"},
                    {"attempt_id": "attempt-2", "operation_id": "operation-2"},
                ]
                mappings["operations"] = [
                    {"operation_id": "operation-1", "task_id": "task-1"},
                    {"operation_id": "operation-2", "task_id": "task-2"},
                ]
                mappings["tasks"] = [{"task_id": "task-1"}, {"task_id": "task-2"}]
                self.assert_unknown_charge_partitions_open(
                    telemetry_identity.associate(batch, mappings))

    def test_unknown_charge_signatures_stay_open_across_request_and_session_grains(self):
        for mode in ("cost", "currency", "both"):
            with self.subTest(mode=mode):
                request = {"request_id": "r1", "charge_id": "shared-unknown"}
                session = {"session": "session-1", "charge_id": "shared-unknown"}
                if mode not in ("cost", "both"):
                    request["response_cost"] = 1
                    session["total_cost"] = 1
                if mode not in ("currency", "both"):
                    request["currency"] = "USD"
                    session["currency"] = "USD"
                batches = [telemetry_adapter.normalize([request], "litellm"),
                           telemetry_adapter.normalize([session], "ccusage")]
                mappings = chain_mappings()
                mappings["requests"] = [mappings["requests"][0]]
                mappings["observations"] = [{
                    "source": "ccusage", "external_ids": {"session_id": "session-1"},
                    "attempt_id": "attempt-3",
                }]
                mappings["charge_mappings"] = [
                    {"source": "litellm", "charge_id": "shared-unknown",
                     "canonical_charge_id": "bill-unknown"},
                    {"source": "ccusage", "charge_id": "shared-unknown",
                     "canonical_charge_id": "bill-unknown"},
                ]
                self.assert_unknown_charge_partitions_open(
                    telemetry_identity.associate(batches, mappings))


if __name__ == "__main__":
    unittest.main()
