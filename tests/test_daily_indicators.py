from __future__ import annotations

import unittest

import numpy as np

import daily_indicators as di
from stock_alerts import evaluate_rows, rule_catalog


def series(n=260, start=100.0, step=0.5):
    c = [start + i * step for i in range(n)]
    return [x + 1 for x in c], [x - 1 for x in c], c


class IndicatorTests(unittest.TestCase):
    def test_ranges_and_averages_use_completed_days(self) -> None:
        h, l, c = series()
        ind = di.compute_indicators(h, l, c)
        self.assertAlmostEqual(ind["hi_5d"], max(h[-5:]))
        self.assertAlmostEqual(ind["lo_10d"], min(l[-10:]))
        self.assertAlmostEqual(ind["dma50"], float(np.mean(c[-50:])))
        self.assertGreater(ind["ema20"], ind["dma200"])           # rising series: fast average above slow
        self.assertEqual(ind["st_dir"], 1)

    def test_enrich_marks_breakouts_crosses_and_supertrend_flip(self) -> None:
        h, l, c = series()
        ind = {"AAA": di.compute_indicators(h, l, c)}
        top = ind["AAA"]["hi_5d"]
        rows = di.enrich_rows([{"symbol": "AAA", "ltp": top + 5}, {"symbol": "ZZZ", "ltp": 100}], ind)
        a, z = rows
        self.assertTrue(a["range_5d_breakout"])
        self.assertFalse(a["range_5d_breakdown"])
        self.assertFalse(z["range_5d_breakout"])                   # no indicators -> silent
        self.assertEqual(z["supertrend_direction"], "")
        # a crash below the supertrend lower band flips it to "down"
        crash = di.enrich_rows([{"symbol": "AAA", "ltp": ind["AAA"]["st_lower"] - 1}], ind)[0]
        self.assertEqual(crash["supertrend_direction"], "down")

    def test_cross_requires_prev_close_on_the_other_side(self) -> None:
        ind = {"AAA": {"last_close": 99.0, "dma50": 100.0, "dma100": 0.0, "dma200": 0.0, "ema20": 0.0}}
        crossed = di.enrich_rows([{"symbol": "AAA", "ltp": 101.0}], ind)[0]
        self.assertTrue(crossed["dma50_breakout"])
        self.assertFalse(crossed["dma200_breakout"])
        stayed = di.enrich_rows([{"symbol": "AAA", "ltp": 99.5}], ind)[0]
        self.assertFalse(stayed["dma50_breakout"])

    def test_alert_rules_become_available_and_fire(self) -> None:
        h, l, c = series()
        ind = {"AAA": di.compute_indicators(h, l, c)}
        rows = di.enrich_rows([{"symbol": "AAA", "ltp": ind["AAA"]["hi_52w"] + 10, "day_high": 1, "from_open_pct": 0.1}], ind)
        available = [r["rule_id"] for r in rule_catalog(rows) if r["available"]]
        self.assertGreaterEqual(len(available), 18)
        fired = {a["rule_id"] for a in evaluate_rows(rows)}
        self.assertIn("range_52w_bo", fired)
        self.assertIn("range_5d_bo", fired)


class PreviousDayTests(unittest.TestCase):
    def test_previous_day_high_low_breakouts(self) -> None:
        h, l, c = series()
        ind = {"AAA": di.compute_indicators(h, l, c)}
        self.assertEqual((ind["AAA"]["pdh"], ind["AAA"]["pdl"]), (h[-1], l[-1]))
        up = di.enrich_rows([{"symbol": "AAA", "ltp": h[-1] + 1}], ind)[0]
        dn = di.enrich_rows([{"symbol": "AAA", "ltp": l[-1] - 1}], ind)[0]
        self.assertTrue(up["pdh_breakout"] and not up["pdl_breakdown"])
        self.assertTrue(dn["pdl_breakdown"] and not dn["pdh_breakout"])
        fired = {a["rule_id"] for a in evaluate_rows([up, dn])}
        self.assertTrue({"pdh_bo", "pdl_bd"} <= fired)


class OpenedBeyondPreviousDayTests(unittest.TestCase):
    def test_open_above_pdh_and_below_pdl_use_the_0915_open(self) -> None:
        h, l, c = series()
        ind = {"AAA": di.compute_indicators(h, l, c)}
        pdh, pdl = ind["AAA"]["pdh"], ind["AAA"]["pdl"]
        up = di.enrich_rows([{"symbol": "AAA", "ltp": pdh - 5, "open_0915": pdh + 1}], ind)[0]          # opened above PDH, now back below it
        dn = di.enrich_rows([{"symbol": "AAA", "ltp": pdl + 5, "open_0915": pdl - 1}], ind)[0]
        inside = di.enrich_rows([{"symbol": "AAA", "ltp": pdl, "open_0915": (pdh + pdl) / 2}], ind)[0]
        self.assertTrue(up["open_above_pdh"] and not up["open_below_pdl"])
        self.assertTrue(dn["open_below_pdl"] and not dn["open_above_pdh"])
        self.assertFalse(inside["open_above_pdh"] or inside["open_below_pdl"])
        fired = {a["rule_id"] for a in evaluate_rows([up, dn])}
        self.assertTrue({"open_above_pdh", "open_below_pdl"} <= fired)
        self.assertFalse(di.enrich_rows([{"symbol": "AAA", "ltp": 1.0}], ind)[0]["open_below_pdl"])      # no open price -> silent

    def test_yesterdays_volume_move_and_range(self):
        n = 40
        c = [100.0 + i for i in range(n)]
        h, l = [x + 1 for x in c], [x - 1 for x in c]
        vol = [1000.0] * (n - 1) + [2600.0]
        ind = di.compute_indicators(h, l, c, vol)
        self.assertEqual(ind["last_vol"], 2600.0)
        self.assertEqual(ind["vol_x_prev"], 2.6)                                      # vs the 20 days BEFORE the last day (all 1000)
        self.assertAlmostEqual(ind["last_chg_pct"], round((139 / 138 - 1) * 100, 2))
        self.assertAlmostEqual(ind["last_rng_pct"], round(2 / 138 * 100, 2))
        self.assertNotIn("vol_x_prev", di.compute_indicators(h[:10], l[:10], c[:10], vol[:10]))




class CompletedDayTests(unittest.TestCase):
    def test_todays_candle_counts_only_after_the_close(self):
        from datetime import date, datetime

        today = date(2026, 12, 9)
        self.assertTrue(di.completed_day(date(2026, 12, 8), datetime(2026, 12, 9, 10, 0)))
        self.assertFalse(di.completed_day(today, datetime(2026, 12, 9, 15, 0)))      # market still open
        self.assertTrue(di.completed_day(today, datetime(2026, 12, 9, 17, 30)))      # the nightly run keeps the finished day


if __name__ == "__main__":
    unittest.main()
