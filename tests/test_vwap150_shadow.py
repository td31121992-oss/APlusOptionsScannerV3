import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gate_whatif as g


def row(sym, status, vwap, time="10:25", direction="BEARISH"):
    sign = -1 if direction == "BEARISH" else 1
    return {"time": f"2026-12-31T{time}:00", "symbol": sym, "direction": direction, "status": status, "vwap_dist_pct": sign * vwap, "recent_5m_pct": sign * 0.5,
            "recent_10m_pct": sign * 0.5, "rel_volume": 2, "trade_quality": 80, "clean_trend": 90, "trend_alignment": 90, "fresh_day": 1}


class Vwap150Tests(unittest.TestCase):
    def test_records_only_signals_a_1_5_limit_would_let_through(self):
        held = "A_PLUS_WAIT_LATE_VWAP_EXTENSION"
        rows = [row("NEAR", held, 0.9), row("NEAR", held, 1.0, "10:30"), row("FAR", held, 1.6), row("ANYWAY", held, 0.9), row("ANYWAY", "PASSED_ALL_GATES", 0.5), row("BLIND", held, 1.2)]
        priced = {"entry": 10.0, "exit": 12.0, "why": "TRAIL", "gross_pct": 20.0, "peak_ltp_pct": 25.0, "net_rs": 3000.0}
        with tempfile.TemporaryDirectory() as folder, patch.object(g, "days", lambda r: ["2026-12-30", "2026-12-31"]), patch.object(g, "load", lambda d, r: rows), \
                patch("late_runner._chain", lambda r, d, s: {x: x for x in s}), patch.object(g, "outcome", lambda chain, d, t: {} if chain == "BLIND" else priced):
            out = g.vwap150_rows(Path(folder))
            with open(Path(folder) / "data" / "gate_whatif" / "lvwap150_trades.csv", newline="") as handle:
                recorded = list(csv.DictReader(handle))
        self.assertEqual(out, [["2026-12-31", "dx_x_lvwap150", 1, 0.0, 3000.0]])
        self.assertEqual([(r["symbol"], r["time"], r["net_rs"]) for r in recorded], [("NEAR", "10:25", "3000.0"), ("BLIND", "10:25", "")])


if __name__ == "__main__":
    unittest.main()
