import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import smart_moves as sm


def candle(i, o, h, low, c, buy=50, sell=50):
    return SimpleNamespace(minute=555 + i * 5, open=o, high=h, low=low, close=c, buy=buy, sell=sell)


FLAT = [candle(i, 100, 100.2, 99.8, 100) for i in range(8)]
BREAK = candle(8, 100, 101, 100, 101, buy=300, sell=100)          # minute 595
AFTER = candle(9, 101, 101.2, 100.8, 101)
NORM = {("ABC", 595): 100.0}
OI = {("ABC", 580): 1000.0, ("ABC", 595): 1010.0}


class SmartMoveTests(unittest.TestCase):
    def test_all_signs_together_make_a_signal(self):
        found = sm.signals("ABC", FLAT + [BREAK, AFTER], NORM, OI, 600)
        self.assertEqual([(f["side"], f["minute"], f["volume_x"], f["side_share_pct"]) for f in found], [("BUYING", 595, 4.0, 50)])

    def test_each_missing_sign_stops_it(self):
        candles = FLAT + [BREAK, AFTER]
        self.assertEqual(sm.signals("ABC", candles, {("ABC", 595): 200.0}, OI, 600), [])                        # only 2x volume
        self.assertEqual(sm.signals("ABC", candles, NORM, {("ABC", 580): 1000.0, ("ABC", 595): 1001.0}, 600), [])  # no new futures interest
        self.assertEqual(sm.signals("ABC", FLAT + [candle(8, 100, 101, 100, 101, 210, 190), AFTER], NORM, OI, 600), [])  # nobody pushing
        self.assertEqual(sm.signals("ABC", FLAT + [BREAK], NORM, OI, 600), [])                                  # candle not finished
        self.assertEqual(sm.signals("ABC", candles, NORM, OI, 595), [])                                         # futures not yet past it

    def test_recorded_once_with_a_quote_only_when_found_in_time(self):
        asked = []
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data" / "ticks" / "2026-12-31").mkdir(parents=True)
            (root / "data" / "ticks" / "2026-12-31" / "ABC.csv.gz").write_bytes(b"")
            with patch.object(sm.ob_list, "candles", lambda path: FLAT + [BREAK, AFTER]), patch.object(sm, "futures_oi", lambda day, r: {**OI, ("ABC", 600): 1010.0}):
                for _ in range(2):
                    rows = sm.one_pass("2026-12-31", root, datetime(2026, 12, 31, 10, 2), NORM, lambda *a: asked.append(a) or {"option": "100 CE"})
            self.assertEqual((len(rows), rows[0]["candle_end"], rows[0]["option"], len(asked)), (1, "10:00", "100 CE", 1))
            self.assertTrue(sm.data(root)["watching"])
            (root / "data" / "smart_moves" / "2026-12-31.csv").unlink()
            with patch.object(sm.ob_list, "candles", lambda path: FLAT + [BREAK, AFTER]), patch.object(sm, "futures_oi", lambda day, r: {**OI, ("ABC", 600): 1010.0}):
                late = sm.one_pass("2026-12-31", root, datetime(2026, 12, 31, 11, 0), NORM, lambda *a: asked.append(a) or {})
            self.assertEqual((late[0]["late"], len(asked)), ("yes", 1))


if __name__ == "__main__":
    unittest.main()
