from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from verovo_healthcheck import execution_usage, task_economics


def usage_record(**overrides):
    record = {
        "schema": "ovo.execution-usage/1",
        "usage_id": "usage-001",
        "task_id": "t1",
        "run_id": "r1",
        "step_id": "render.highlight",
        "product": "vidovo",
        "occurred_at": "2026-12-14T09:30:05Z",
        "provider": {
            "provider_ref": "local-renderer",
            "provider_version": "1.0",
            "capability_id": "media.highlight-render",
        },
        "resources": {
            "wall_seconds": 42.5,
            "cpu_seconds": 12.0,
            "gpu_seconds": 41.0,
            "energy_kwh": 0.02,
            "tokens_in": 0,
            "tokens_out": 0,
            "storage_bytes": 73400320,
        },
        "attempts": {"count": 1, "retries": 0, "failures": 0},
        "timing": {
            "started_at": "2026-12-14T09:29:22Z",
            "first_output_at": "2026-12-14T09:30:05Z",
            "completed_at": "2026-12-14T09:30:05Z",
        },
        "outcome": {"status": "succeeded", "acceptance_state": "pending"},
        "cost_refs": [],
        "evidence_refs": [],
    }
    record.update(overrides)
    return record


def clean_case():
    return {
        "schema_version": "1.0",
        "case_id": "cpao-1",
        "currency": "USD",
        "period": {"start": "2026-12-01", "end": "2026-12-31"},
        "tasks": [{"task_id": "t1", "type": "agent_execution"}],
        "runs": [{"run_id": "r1", "task_id": "t1"}],
        "cost_items": [{
            "cost_id": "c1", "task_id": "t1", "amount": "0.50",
            "currency": "USD", "source_ref": "bill:1", "vendor": "gpu",
        }],
        "outcomes": [{
            "task_id": "t1", "status": "success", "verified": True,
            "source_ref": "buyer:1", "source_party": "buyer",
            "source_affiliation": "buyer", "control_domain": "buyer",
            "collector_party": "buyer", "confirmation_process": "buyer_reviewed",
            "collection_method": "buyer_review", "independence": "buyer_independent",
        }],
    }


class ExecutionUsageBridgeTest(unittest.TestCase):
    def test_quantities_are_imported_without_inventing_cost(self):
        merged = execution_usage.merge_case(clean_case(), [usage_record()])
        rows = merged["usage"]
        self.assertEqual(7, len(rows))
        self.assertTrue(all(row["financialized"] is False for row in rows))
        self.assertIn("usage-001:gpu_seconds",
                      [row["usage_id"] for row in rows])
        self.assertNotIn("cost", rows[0])

    def test_cpao_reuses_existing_task_economics(self):
        payload = execution_usage.evaluate_with_usage(
            clean_case(), [usage_record()])
        self.assertEqual("0.50",
                         payload["result"]["totals"]["cost_per_verified_success"])
        self.assertEqual("defined", payload["cpao"]["status"])
        self.assertEqual("0.50", payload["cpao"]["cpao"])
        self.assertEqual(1, payload["cpao"]["verified_success_tasks"])

    def test_product_acceptance_is_not_buyer_verification(self):
        case = clean_case()
        case.pop("outcomes")
        record = usage_record(outcome={
            "status": "succeeded",
            "acceptance_state": "accepted",
            "acceptance_ref": "accept-001",
            "quality_evaluation_ref": "critic-1",
        })
        payload = execution_usage.evaluate_with_usage(case, [record])
        self.assertEqual("undefined", payload["cpao"]["status"])
        self.assertIsNone(payload["cpao"]["verified_success_tasks"])
        self.assertIn("product_acceptance",
                      [item["kind"] for item in payload["case"]["open_items"]])
        self.assertFalse(payload["case"].get("outcomes"))

    def test_cpao_is_undefined_when_cost_is_missing(self):
        case = clean_case()
        case.pop("cost_items")
        payload = execution_usage.evaluate_with_usage(case, [usage_record()])
        self.assertEqual("undefined", payload["cpao"]["status"])
        self.assertIn("cost", payload["cpao"]["reason"].lower())

    def test_merge_is_idempotent(self):
        first = execution_usage.merge_case(clean_case(), [usage_record()])
        second = execution_usage.merge_case(first, [usage_record()])
        self.assertEqual(len(first["tasks"]), len(second["tasks"]))
        self.assertEqual(len(first["runs"]), len(second["runs"]))
        self.assertEqual(len(first["usage"]), len(second["usage"]))
        self.assertEqual(len(first["open_items"]), len(second["open_items"]))

    def test_conflicting_usage_row_is_rejected(self):
        case = clean_case()
        case["usage"] = [{
            "usage_id": "usage-001:gpu_seconds", "run_id": "r1",
            "quantity": 999, "unit": "s", "financialized": False,
        }]
        with self.assertRaises(execution_usage.UsageBridgeError):
            execution_usage.merge_case(case, [usage_record()])

    def test_bad_schema_and_negative_quantity_are_rejected(self):
        with self.assertRaises(execution_usage.UsageBridgeError):
            execution_usage.validate_record({"schema": "wrong"})
        bad = usage_record()
        bad["resources"]["gpu_seconds"] = -1
        with self.assertRaises(execution_usage.UsageBridgeError):
            execution_usage.validate_record(bad)

    def test_conflicting_duplicate_usage_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first.json"
            second = Path(tmp) / "second.json"
            first.write_text(json.dumps(usage_record()), encoding="utf-8")
            changed = usage_record()
            changed["resources"]["wall_seconds"] = 99.0
            second.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaises(execution_usage.UsageBridgeError):
                execution_usage.load_records([first, second])

    def test_ab_fixture_reproduces_the_documented_cpao(self):
        def case(attempt_cost: str, accepted: int):
            tasks = [{"task_id": "t%d" % i, "type": "agent_execution"}
                     for i in range(1, 11)]
            runs = [{"run_id": "r%d" % i, "task_id": "t%d" % i}
                    for i in range(1, 11)]
            costs = [{"cost_id": "c%d" % i, "task_id": "t%d" % i,
                      "amount": attempt_cost, "currency": "USD",
                      "source_ref": "bill:%d" % i, "vendor": "vendor"}
                     for i in range(1, 11)]
            outcomes = []
            for i in range(1, 11):
                if i <= accepted:
                    outcomes.append({
                        "task_id": "t%d" % i, "status": "success", "verified": True,
                        "source_ref": "buyer:%d" % i, "source_party": "buyer",
                        "source_affiliation": "buyer", "control_domain": "buyer",
                        "collector_party": "buyer",
                        "confirmation_process": "buyer_reviewed",
                        "collection_method": "buyer_review",
                        "independence": "buyer_independent",
                    })
                else:
                    outcomes.append({
                        "task_id": "t%d" % i, "status": "failure", "verified": True,
                        "source_ref": "buyer:%d" % i, "source_party": "buyer",
                        "source_affiliation": "buyer", "control_domain": "buyer",
                        "collector_party": "buyer",
                        "confirmation_process": "buyer_reviewed",
                        "collection_method": "buyer_review",
                        "independence": "buyer_independent",
                    })
            records = [usage_record(
                usage_id="usage-%d" % i, task_id="t%d" % i, run_id="r%d" % i,
                outcome={"status": "succeeded", "acceptance_state": "pending"})
                for i in range(1, 11)]
            return {
                "schema_version": "1.0", "case_id": "ab-%d" % accepted,
                "currency": "USD",
                "period": {"start": "2026-12-01", "end": "2026-12-31"},
                "tasks": tasks, "runs": runs, "cost_items": costs,
                "outcomes": outcomes,
            }, records

        # 10 attempts: A costs $0.01 each and wins 1; B costs $0.05 each and wins 8.
        # Unquantized CPAO is $0.10 vs $0.0625; the cents contract rounds B to $0.06.
        case_a, usage_a = case("0.01", 1)
        case_b, usage_b = case("0.05", 8)
        result_a = execution_usage.evaluate_with_usage(case_a, usage_a)["cpao"]
        result_b = execution_usage.evaluate_with_usage(case_b, usage_b)["cpao"]
        self.assertEqual("defined", result_a["status"])
        self.assertEqual("defined", result_b["status"])
        self.assertEqual("0.10", result_a["cpao"])
        self.assertEqual("0.06", result_b["cpao"])
        self.assertGreater(float(result_a["cpao"]), float(result_b["cpao"]))

    def test_cli_merges_and_evaluates(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_path = Path(tmp) / "case.json"
            usage_path = Path(tmp) / "usage.json"
            out_path = Path(tmp) / "merged.json"
            case_path.write_text(json.dumps(clean_case()), encoding="utf-8")
            usage_path.write_text(json.dumps(usage_record()), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = execution_usage.main([
                    "--case", str(case_path), "--usage", str(usage_path),
                    "--out", str(out_path), "--evaluate",
                ])
            self.assertEqual(0, code)
            payload = json.loads(output.getvalue())
            self.assertEqual("defined", payload["cpao"]["status"])
            self.assertTrue(out_path.is_file())
            self.assertEqual("cpao-1", json.loads(out_path.read_text())["case_id"])


class ExecutionUsageIntegrityTest(unittest.TestCase):
    """Economic audit inputs fail closed: no NaN, no naive stamps, no identity drift."""

    def test_non_finite_quantities_are_refused(self):
        for bad in (float("nan"), float("inf"), float("-inf"), True, "12"):
            with self.subTest(value=bad):
                record = usage_record()
                record["resources"]["wall_seconds"] = bad
                with self.assertRaises(execution_usage.UsageBridgeError) as ctx:
                    execution_usage.validate_record(record)
                self.assertIn("finite non-negative", str(ctx.exception))

    def test_naive_or_unparseable_timestamps_are_refused(self):
        for field_path, bad in (
            (("occurred_at",), "2026-12-14 09:30:05"),
            (("occurred_at",), "yesterday"),
            (("timing", "started_at"), "2026-12-14T09:29:22"),
            (("timing", "completed_at"), "not-a-date"),
        ):
            with self.subTest(field=field_path):
                record = usage_record()
                target = record
                for key in field_path[:-1]:
                    target = target[key]
                target[field_path[-1]] = bad
                with self.assertRaises(execution_usage.UsageBridgeError):
                    execution_usage.validate_record(record)

    def test_usage_outside_the_case_period_is_refused(self):
        record = usage_record(occurred_at="2027-01-05T09:30:05Z",
                              timing={"started_at": "2027-01-05T09:29:22Z",
                                      "completed_at": "2027-01-05T09:30:05Z"})
        with self.assertRaises(execution_usage.UsageBridgeError) as ctx:
            execution_usage.merge_case(clean_case(), [record])
        self.assertIn("outside the case period", str(ctx.exception))
        # The last day of a date-only period is inclusive up to 23:59:59.
        edge = usage_record(occurred_at="2026-12-31T23:59:59Z")
        merged = execution_usage.merge_case(clean_case(), [edge])
        self.assertEqual(7, len(merged["usage"]))

    def test_task_window_ignores_input_order(self):
        late = usage_record(usage_id="u-late", occurred_at="2026-12-14T10:00:00Z",
                            timing={"started_at": "2026-12-14T09:58:00Z",
                                    "completed_at": "2026-12-14T10:00:00Z"})
        early = usage_record(usage_id="u-early", occurred_at="2026-12-14T09:30:05Z",
                             timing={"started_at": "2026-12-14T09:29:22Z",
                                     "completed_at": "2026-12-14T09:30:05Z"})
        for order in ([late, early], [early, late]):
            with self.subTest(order=[r["usage_id"] for r in order]):
                fragment = execution_usage.build_case_fragment(
                    order, case_id="c", currency="USD",
                    period_start="2026-12-01", period_end="2026-12-31")
                task = fragment["tasks"][0]
                self.assertEqual("2026-12-14T09:29:22Z", task["started_at"])
                self.assertEqual("2026-12-14T10:00:00Z", task["ended_at"])

    def test_one_run_cannot_change_product_or_provider(self):
        other = usage_record(usage_id="u-2", occurred_at="2026-12-14T09:40:00Z")
        other["provider"]["provider_ref"] = "cloud-renderer"
        with self.assertRaises(execution_usage.UsageBridgeError) as ctx:
            execution_usage.merge_case(clean_case(), [usage_record(), other])
        self.assertIn("two products or providers", str(ctx.exception))

    def test_split_batches_cannot_change_product_or_provider(self):
        other = usage_record(usage_id="u-2", occurred_at="2026-12-14T09:40:00Z")
        other["provider"]["provider_ref"] = "cloud-renderer"
        for records in ((usage_record(), other), (other, usage_record())):
            with self.subTest(order=[r["provider"]["provider_ref"] for r in records]):
                first = execution_usage.merge_case(clean_case(), [records[0]])
                snapshot = json.dumps(first, sort_keys=True)
                with self.assertRaises(execution_usage.UsageBridgeError) as ctx:
                    execution_usage.merge_case(first, [records[1]])
                self.assertIn("two products or providers", str(ctx.exception))
                self.assertEqual(snapshot, json.dumps(first, sort_keys=True))

    def test_prebuilt_records_cannot_skip_validation_or_dedup(self):
        broken = usage_record()
        broken["resources"]["tokens_in"] = float("nan")
        with self.assertRaises(execution_usage.UsageBridgeError):
            execution_usage.build_case_fragment(
                [broken], case_id="c", currency="USD",
                period_start="2026-12-01", period_end="2026-12-31")
        conflict = usage_record()
        conflict["resources"]["wall_seconds"] = 1.0
        with self.assertRaises(execution_usage.UsageBridgeError):
            execution_usage.build_case_fragment(
                [usage_record(), conflict], case_id="c", currency="USD",
                period_start="2026-12-01", period_end="2026-12-31")
        merged = execution_usage.merge_case(clean_case(), [usage_record(), usage_record()])
        self.assertEqual(7, len(merged["usage"]))


if __name__ == "__main__":
    unittest.main()
