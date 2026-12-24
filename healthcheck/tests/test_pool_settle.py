import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import _support

from verovo_healthcheck import canonical_finance, cli, pool_settle


def case():
    return {
        "schema": "verovo.pool-settlement-input/1",
        "settlement_id": "synthetic-pool-1",
        "currency": "USD",
        "minor_units": 2,
        "pool_minor": 10000,
        "original_bps": 2000,
        "distribution_bps": 1000,
        "participants": [
            {"participant_id": "creator-a", "impact_weight": 2, "original_weight": 1, "distribution_weight": 1},
            {"participant_id": "creator-b", "impact_weight": 1, "original_weight": 1, "distribution_weight": 1, "disputed": True},
        ],
    }


class PoolSettlementTest(unittest.TestCase):
    def test_three_ledgers_and_escrow_conserve_minor_units(self):
        result = pool_settle.settle(case())
        self.assertEqual(result["ledgers"]["impact"]["pool_minor"], 7000)
        self.assertEqual(result["ledgers"]["original_retention"]["pool_minor"], 2000)
        self.assertEqual(result["ledgers"]["distribution_reach"]["pool_minor"], 1000)
        self.assertEqual(result["totals"], {
            "paid_impact_minor": 4667,
            "paid_original_retention_minor": 1000,
            "paid_distribution_reach_minor": 500,
            "escrow_minor": 3833,
            "conservation_minor": 10000,
        })
        self.assertEqual(len(result["escrow"]["entries"]), 3)
        self.assertFalse(result["invariants"]["payment_executed"])
        self.assertEqual(result, canonical_finance.run_pool_settlement(case()))

    def test_input_order_and_ties_do_not_change_bytes(self):
        document = case()
        reversed_case = dict(document, participants=list(reversed(document["participants"])))
        self.assertEqual(pool_settle.canonical(pool_settle.settle(document)),
                         pool_settle.canonical(pool_settle.settle(reversed_case)))
        tie = {
            "schema": "verovo.pool-settlement-input/1",
            "settlement_id": "tie", "currency": "USD", "minor_units": 2,
            "pool_minor": 3, "original_bps": 0, "distribution_bps": 0,
            "participants": [
                {"participant_id": "z", "impact_weight": 1},
                {"participant_id": "a", "impact_weight": 1},
            ],
        }
        result = pool_settle.settle(tie)
        amounts = {row["participant_id"]: row["paid_minor"]
                   for row in result["ledgers"]["impact"]["participants"]}
        self.assertEqual(amounts, {"a": 2, "z": 1})

    def test_zero_weights_go_to_escrow(self):
        document = case()
        for row in document["participants"]:
            row.update({"impact_weight": 0, "original_weight": 0, "distribution_weight": 0})
            row.pop("disputed", None)
        result = pool_settle.settle(document)
        self.assertEqual(result["totals"]["escrow_minor"], 10000)
        self.assertEqual(result["totals"]["paid_impact_minor"], 0)
        self.assertTrue(any(row["reason"] == "no_positive_weight" for row in result["escrow"]["entries"]))

    def test_currency_minor_units_and_rate_guard(self):
        document = dict(case(), currency="KWD", minor_units=3)
        self.assertEqual(pool_settle.settle(document)["minor_units"], 3)
        with self.assertRaisesRegex(pool_settle.PoolSettlementError, "minor_units"):
            pool_settle.settle(dict(document, currency="KWD", minor_units=2))
        with self.assertRaisesRegex(pool_settle.PoolSettlementError, "10000"):
            pool_settle.settle(dict(case(), original_bps=9000, distribution_bps=2000))

    def test_cli_writes_canonical_json_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            out = root / "settlement.json"
            case_path.write_text(json.dumps(case()), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.main(["pool-settle", "--case", str(case_path), "--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertEqual(stdout.getvalue(), out.read_text(encoding="utf-8"))
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"], "TRIAL")
            with contextlib.redirect_stdout(io.StringIO()):
                second = cli.main(["pool-settle", "--case", str(case_path), "--out", str(out)])
            self.assertEqual(second, 2)


if __name__ == "__main__":
    unittest.main()
