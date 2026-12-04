import csv
import tempfile
import unittest
from pathlib import Path

import breakout_candidates as bc
import breakout_page


def _day(root: Path, day: str, series: dict[str, list[float]], sector="Banks"):
    folder = root / "data" / "chart_history" / day
    folder.mkdir(parents=True)
    with (folder / "market_watch_1m.csv").open("w", encoding="utf-8", newline="") as h:
        w = csv.writer(h)
        w.writerow(["timestamp", "date", "minute", "symbol", "security_id", "sector", "ltp", "open_0915", "previous_close", "gap_pct", "from_open_pct", "from_prev_close_pct", "day_high", "day_low", "range_position_pct", "direction"])
        for sym, px in series.items():
            hi = lo = px[0]
            for i, p in enumerate(px):
                hi, lo = max(hi, p), min(lo, p)
                m = 9 * 60 + 15 + i
                w.writerow(["", day, f"{m // 60:02d}:{m % 60:02d}", sym, "1", sector, p, px[0], px[0], 0, 0, (p / px[0] - 1) * 100, hi, lo, 50, "UP"])


class BreakoutTests(unittest.TestCase):
    def test_bullish_breakout_and_inside_range(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            flat = [100.0 + (0.05 if i % 2 else 0) for i in range(15)]          # opening range 100..100.05
            up = flat + [100.1] * 5 + [100.5] * 5 + [101.0] * 5
            _day(root, "2026-12-04", {"UP1": up, "UP2": up, "UP3": up, "FLAT": flat + [100.02] * 15})
            res = bc.scan("2026-12-04", "09:44", root)
            syms = {r["symbol"]: r for r in res}
            self.assertIn("UP1", syms)
            self.assertNotIn("FLAT", syms)
            self.assertEqual(syms["UP1"]["side"], "BULLISH")
            self.assertEqual(syms["UP1"]["level"], 100.05)
            self.assertGreater(syms["UP1"]["ext_pct"], 0.5)
            out = breakout_page.payload("2026-12-04", "09:44", root)
            self.assertTrue(out["ok"])
            self.assertEqual(out["n"], len(res))

    def test_before_opening_range_ends_is_empty(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            _day(root, "2026-12-04", {"A": [100.0] * 20})
            self.assertEqual(bc.scan("2026-12-04", "09:20", root), [])

    def test_missing_day(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(bc.scan("2026-01-01", None, Path(t)), [])


if __name__ == "__main__":
    unittest.main()
