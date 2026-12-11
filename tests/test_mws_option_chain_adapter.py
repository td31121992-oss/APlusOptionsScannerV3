import csv
import tempfile
import unittest
import sys
from pathlib import Path

RESEARCH_DIR = Path(__file__).resolve().parents[1] / "research" / "mws-inspired"
sys.path.insert(0, str(RESEARCH_DIR))

from mws_option_chain_adapter import (
    AdapterError,
    load_instrument_master,
    normalize_row,
    run,
)

MASTER_FIELDS = [
    "EXCH_ID", "SEGMENT", "SECURITY_ID", "INSTRUMENT",
    "UNDERLYING_SECURITY_ID", "UNDERLYING_SYMBOL", "SYMBOL_NAME",
    "SM_EXPIRY_DATE", "STRIKE_PRICE", "OPTION_TYPE", "LOT_SIZE", "TICK_SIZE",
]
SOURCE_FIELDS = [
    "captured_at", "symbol", "underlying_security_id", "expiry", "spot",
    "strike", "side", "option_security_id", "ltp", "average_price", "oi",
    "previous_oi", "oi_change", "volume", "previous_volume", "iv", "delta",
    "gamma", "theta", "vega", "bid", "bid_qty", "ask", "ask_qty",
    "previous_close",
]


def master_row(**overrides):
    row = dict(
        EXCH_ID="NSE", SEGMENT="D", SECURITY_ID="1001", INSTRUMENT="OPTSTK",
        UNDERLYING_SECURITY_ID="500", UNDERLYING_SYMBOL="ABC",
        SYMBOL_NAME="ABC26DEC100CE", SM_EXPIRY_DATE="2026-12-31",
        STRIKE_PRICE="100", OPTION_TYPE="CE", LOT_SIZE="25", TICK_SIZE="5.0",
    )
    row.update(overrides)
    return row


def source_row(**overrides):
    row = dict(
        captured_at="2026-12-12T10:00:00+05:30", symbol="ABC",
        underlying_security_id="500", expiry="2026-12-31", spot="101",
        strike="100", side="CE", option_security_id="1001", ltp="5.5",
        average_price="5.2", oi="1000", previous_oi="900", oi_change="100",
        volume="500", previous_volume="400", iv="20", delta="0.5",
        gamma="0.02", theta="-1", vega="0.3", bid="5.4", bid_qty="100",
        ask="5.6", ask_qty="120", previous_close="5.0",
    )
    row.update(overrides)
    return row


class AdapterTests(unittest.TestCase):
    def _contracts(self):
        return {
            "1001": {
                "instrument_key": "1001", "underlying_security_id": "500",
                "underlying": "ABC", "trading_symbol": "ABC26DEC100CE",
                "expiry": "2026-12-31", "strike": 100.0, "option_type": "CE",
                "lot_size": 25, "tick_size": 0.05,
            }
        }

    def test_loads_exact_contract_and_converts_tick_paise_to_rupees(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "master.csv"
            with path.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=MASTER_FIELDS)
                writer.writeheader()
                writer.writerow(master_row())
            contract = load_instrument_master(path)["1001"]
            self.assertEqual(contract["lot_size"], 25)
            self.assertAlmostEqual(contract["tick_size"], 0.05)

    def test_rejects_missing_option_security_id(self):
        with self.assertRaisesRegex(AdapterError, "option_security_id is missing"):
            normalize_row(source_row(option_security_id=""), self._contracts())

    def test_rejects_contract_identity_mismatch(self):
        with self.assertRaisesRegex(AdapterError, "contract mismatch"):
            normalize_row(source_row(strike="105"), self._contracts())

    def test_requires_timezone_aware_timestamp(self):
        with self.assertRaisesRegex(AdapterError, "must include a timezone"):
            normalize_row(source_row(captured_at="2026-12-12T10:00:00"), self._contracts())

    def test_timestamp_is_normalized_to_utc(self):
        row = normalize_row(source_row(), self._contracts())
        self.assertEqual(row["snapshot_ts_utc"], "2026-12-12T04:30:00.000000Z")

    def test_missing_greeks_are_null_and_mark_partial(self):
        row = normalize_row(source_row(gamma="", vega=""), self._contracts())
        self.assertIsNone(row["gamma"])
        self.assertIn("gamma", row["missing_fields"])
        self.assertEqual(row["field_quality"], "PARTIAL")

    def test_crossed_bid_ask_is_flagged_not_silently_repaired(self):
        row = normalize_row(source_row(bid="5.8", ask="5.6"), self._contracts())
        self.assertEqual(row["bid"], 5.8)
        self.assertEqual(row["ask"], 5.6)
        self.assertEqual(row["field_quality"], "INVALID_BID_ASK")

    def test_rejects_duplicate_master_security_id(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "master.csv"
            with path.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=MASTER_FIELDS)
                writer.writeheader()
                writer.writerow(master_row())
                writer.writerow(master_row(SYMBOL_NAME="duplicate"))
            with self.assertRaisesRegex(AdapterError, "duplicate instrument-master"):
                load_instrument_master(path)

    def test_run_writes_separate_outputs_and_preserves_source_csv(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source_dir = root / "input" / "2026-12-12"
            source_dir.mkdir(parents=True)
            master = root / "master.csv"
            with master.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=MASTER_FIELDS)
                writer.writeheader()
                writer.writerow(master_row())
            source = source_dir / "option_chain_rows.csv"
            with source.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=SOURCE_FIELDS)
                writer.writeheader()
                writer.writerow(source_row())
            before = source.read_bytes()
            output = root / "output"
            result = run(root / "input", master, output)
            self.assertEqual(result["normalized_rows"], 1)
            self.assertTrue((output / "manifest.json").exists())
            self.assertTrue((output / "normalized_option_chain.csv").exists())
            self.assertEqual(source.read_bytes(), before)

    def test_output_is_non_authorizing(self):
        row = normalize_row(source_row(), self._contracts())
        self.assertTrue(row["research_only"])
        self.assertFalse(row["authorizes_trade"])


if __name__ == "__main__":
    unittest.main()
