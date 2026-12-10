from __future__ import annotations

import unittest

import stock_chart as sc
import trade_chart as tc


def candle(t, o, h, l, c):
    return {"t": t, "o": o, "h": h, "l": l, "c": c}


class MarkTests(unittest.TestCase):
    CANDLES = [candle(1_000_000, 100, 101, 99, 100.5), candle(1_000_300, 100.5, 105, 100, 104), candle(1_000_600, 104, 104.5, 97, 98)]

    def test_day_high_and_low_carry_the_time_of_their_candle(self) -> None:
        m = {x["key"]: x for x in sc.marks(self.CANDLES, {"pdh": 103.0, "pdl": 96.0})}
        self.assertEqual((m["dayhigh"]["price"], m["dayhigh"]["time"]), (105, 1_000_300))
        self.assertEqual((m["daylow"]["price"], m["daylow"]["time"]), (97, 1_000_600))
        self.assertEqual((m["pdh"]["price"], m["pdl"]["price"]), (103.0, 96.0))
        self.assertRegex(m["dayhigh"]["hm"], r"^\d\d:\d\d$")

    def test_missing_previous_day_levels_or_candles_are_skipped(self) -> None:
        self.assertEqual([x["key"] for x in sc.marks(self.CANDLES, None)], ["dayhigh", "daylow"])
        self.assertEqual(sc.marks([], {"pdh": 1.0}), [{"key": "pdh", "name": "PDH", "price": 1.0, "time": None, "label": "previous day high"}])

    def test_pages_and_links(self) -> None:
        import aplus_live_pnl_dashboard as dash
        import stock_analysis_tab as sat
        self.assertIn("/api/stock-day-chart", sc.STOCK_CHART_HTML)
        self.assertIn("createPriceLine", sc.STOCK_CHART_HTML)
        self.assertIn("/stock-chart?symbol=", sat.STOCK_ANALYSIS_HTML)
        self.assertIn("stock_marks", tc.TRADE_HTML)
        self.assertIn("id=\"lvchart\"", sat.STOCK_ANALYSIS_HTML)
        self.assertIn("/api/stock-day-chart", sat.STOCK_ANALYSIS_HTML)
        self.assertTrue(callable(dash.stock_chart.payload))


class LocalCandleTests(unittest.TestCase):
    def test_minute_prices_become_five_minute_candles(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "data" / "chart_history" / "2026-12-10"
            folder.mkdir(parents=True)
            rows = [("09:15", "AAA", 100), ("09:16", "AAA", 103), ("09:17", "BBB", 50), ("09:19", "AAA", 99), ("09:20", "AAA", 101)]
            (folder / "market_watch_1m.csv").write_text("minute,symbol,ltp\n" + "".join(f"{m},{s},{p}\n" for m, s, p in rows), encoding="utf-8")
            c = sc.local_candles("AAA", "2026-12-10", Path(tmp))
        self.assertEqual([(x["o"], x["h"], x["l"], x["c"]) for x in c], [(100, 103, 99, 99), (101, 101, 101, 101)])
        self.assertEqual(c[1]["t"] - c[0]["t"], 300)
        self.assertEqual(sc._hm(c[0]["t"]), "09:15")                   # same clock convention as the API candles

    def test_running_day_high_and_low_reach_the_candles(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "data" / "chart_history" / "2026-12-10"
            folder.mkdir(parents=True)
            rows = [("09:15", 100, 104, 98), ("09:16", 101, 104, 98), ("09:21", 99, 104, 96)]      # the open spike to 104 happened before the first saved minute
            (folder / "market_watch_1m.csv").write_text("minute,symbol,ltp,day_high,day_low\n" + "".join(f"{m},AAA,{p},{h},{l}\n" for m, p, h, l in rows), encoding="utf-8")
            c = sc.local_candles("AAA", "2026-12-10", Path(tmp))
        self.assertEqual([(x["h"], x["l"]) for x in c], [(104, 98), (99, 96)])


if __name__ == "__main__":
    unittest.main()
