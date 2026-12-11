import csv
import json
import tempfile
import unittest
from pathlib import Path

from shadow_data_audit import audit


def pair(root, rows):
    folder = root / "data" / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    fields = ["paper_trade_id", "symbol", "timestamp", "status"]
    with (folder / "paper_trade_history.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    (folder / "paper_trade_history.json").write_text(
        json.dumps({"paper_trades": rows}), encoding="utf-8")


def dashboard(root, rows):
    path = root / "data" / "reports" / "dashboard_trade_history.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["paper_trade_id", "symbol", "timestamp", "status"])
        writer.writeheader()
        writer.writerows(rows)


def snapshot(root, symbol, stamp):
    folder = root / "data" / "options_intelligence" / stamp[:10]
    folder.mkdir(parents=True, exist_ok=True)
    item = {"metadata": {"captured_at": stamp, "symbol": symbol}, "rows": [{"strike": 100}]}
    with (folder / "option_chain_snapshots.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(item) + "\n")


class ShadowDataAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.rows = [{"paper_trade_id": "PT-20261027-092700-HAL-155F01",
                      "symbol": "HAL", "timestamp": "2026-10-27T09:27:00+05:30",
                      "status": "CLOSED"}]

    def tearDown(self):
        self.temp.cleanup()

    def add_valid_data(self):
        pair(self.root, self.rows)
        dashboard(self.root, self.rows)
        snapshot(self.root, "HAL", "2026-10-27T09:26:30+05:30")

    def test_archives_are_compared_only_within_their_folder(self):
        self.add_valid_data()
        archive = self.root / "data" / "missed_move_audit_old" / "data" / "reports"
        archive.mkdir(parents=True)
        archived = [{"paper_trade_id": "PT-20261026-092700-TCS-155F01",
                     "symbol": "TCS", "timestamp": "2026-10-26T09:27:00+05:30",
                     "status": "CLOSED"}]
        with (archive / "paper_trade_history.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(archived[0]))
            writer.writeheader()
            writer.writerows(archived)
        (archive / "paper_trade_history.json").write_text(
            json.dumps({"paper_trades": archived}), encoding="utf-8")
        result = audit(self.root)
        self.assertTrue(result["ledger_integrity_ok"])
        self.assertEqual({x["scope"] for x in result["history_reconciliation"]},
                         {"current_data_reports_pair", "archive_pair"})
        self.assertTrue(result["ready_for_strategy_replay"])

    def test_current_csv_json_mismatch_blocks_integrity(self):
        self.add_valid_data()
        (self.root / "data" / "reports" / "paper_trade_history.json").write_text(
            json.dumps({"paper_trades": []}), encoding="utf-8")
        self.assertFalse(audit(self.root)["ledger_integrity_ok"])

    def test_dashboard_mismatch_blocks_readiness(self):
        pair(self.root, self.rows)
        dashboard(self.root, [])
        snapshot(self.root, "HAL", "2026-10-27T09:26:30+05:30")
        result = audit(self.root)
        self.assertTrue(result["ledger_integrity_ok"])
        self.assertEqual(result["dashboard_history_export_status"], "MISMATCH")
        self.assertFalse(result["ready_for_strategy_replay"])

    def test_dashboard_export_required_for_readiness(self):
        pair(self.root, self.rows)
        snapshot(self.root, "HAL", "2026-10-27T09:26:30+05:30")
        result = audit(self.root)
        self.assertEqual(result["dashboard_history_export_status"], "NOT_FOUND")
        self.assertFalse(result["ready_for_strategy_replay"])

    def test_future_snapshot_is_never_used(self):
        self.add_valid_data()
        folder = self.root / "data" / "options_intelligence" / "2026-10-27"
        (folder / "option_chain_snapshots.jsonl").write_text("", encoding="utf-8")
        snapshot(self.root, "HAL", "2026-10-27T09:27:01+05:30")
        result = audit(self.root)
        self.assertEqual(result["timestamp_alignment"]["aligned_trade_rows"], 0)

    def test_symbol_and_maximum_age_are_enforced(self):
        self.add_valid_data()
        folder = self.root / "data" / "options_intelligence" / "2026-10-27"
        (folder / "option_chain_snapshots.jsonl").write_text("", encoding="utf-8")
        snapshot(self.root, "TCS", "2026-10-27T09:26:00+05:30")
        snapshot(self.root, "HAL", "2026-10-27T09:20:00+05:30")
        result = audit(self.root, max_snapshot_age_seconds=180)
        self.assertEqual(result["timestamp_alignment"]["aligned_trade_rows"], 0)

    def test_trade_id_provides_timestamp_and_symbol_fallback(self):
        rows = [{"paper_trade_id": "PT-20261027-092700-HAL-155F01", "status": "CLOSED"}]
        pair(self.root, rows)
        dashboard(self.root, rows)
        snapshot(self.root, "HAL", "2026-10-27T09:26:30+05:30")
        result = audit(self.root)
        self.assertEqual(result["timestamp_alignment"]["aligned_trade_rows"], 1)
        self.assertEqual(result["timestamp_alignment"]["timestamp_sources"],
                         {"trade_id_encoded_time": 1})
        self.assertFalse(result["timestamp_alignment"]["all_timestamps_explicit"])
        self.assertFalse(result["ready_for_strategy_replay"])

    def test_missing_timestamp_does_not_mark_ready(self):
        rows = [{"paper_trade_id": "PT-1", "symbol": "HAL", "status": "CLOSED"}]
        pair(self.root, rows)
        dashboard(self.root, rows)
        snapshot(self.root, "HAL", "2026-10-27T09:26:30+05:30")
        result = audit(self.root)
        self.assertEqual(result["timestamp_alignment"]["missing_trade_timestamp_rows"], 1)
        self.assertFalse(result["ready_for_strategy_replay"])

    def test_duplicate_and_blank_current_ids_fail_integrity(self):
        rows = [{"paper_trade_id": "PT-1", "status": "CLOSED"},
                {"paper_trade_id": "PT-1", "status": "OPEN"},
                {"paper_trade_id": "", "status": "OPEN"}]
        pair(self.root, rows)
        result = audit(self.root)
        self.assertFalse(result["ledger_integrity_ok"])

    def test_missing_data_is_not_invented(self):
        result = audit(self.root)
        self.assertEqual(result["snapshot_coverage"]["valid_records"], 0)
        self.assertFalse(result["ledger_integrity_ok"])
        self.assertFalse(result["ready_for_strategy_replay"])


if __name__ == "__main__":
    unittest.main()
