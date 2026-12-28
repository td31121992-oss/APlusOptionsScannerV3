import unittest

import footprint_chart as fc


def ticks(*rows):
    return [(minute, price, qty, side) for minute, price, qty, side in rows]


class FootprintTests(unittest.TestCase):
    def test_levels_delta_and_poc(self):
        bar = fc.build(ticks(("09:15", 100.0, 10, "B"), ("09:16", 100.0, 30, "S"), ("09:17", 101.0, 5, "B")), 1.0)[0]
        self.assertEqual(bar["levels"], {100: [30, 10], 101: [0, 5]})
        self.assertEqual((bar["delta"], bar["volume"], bar["poc"]), (-15, 45, 100))

    def test_min_and_max_delta_inside_the_candle(self):
        bar = fc.build(ticks(("09:15", 100, 30, "S"), ("09:16", 100, 50, "B"), ("09:17", 100, 5, "S")), 1.0)[0]
        self.assertEqual((bar["min_delta"], bar["max_delta"], bar["delta"]), (-30, 20, 15))

    def test_candles_are_five_minutes_and_delta_accumulates(self):
        bars = fc.build(ticks(("09:19", 100, 10, "B"), ("09:20", 100, 4, "S")), 1.0)
        self.assertEqual([b["time"] for b in bars], ["09:15", "09:20"])
        self.assertEqual(bars[-1]["cum_delta"], 6)

    def test_three_imbalances_in_a_row_are_stacked(self):
        rows = [("09:15", p, q, s) for p in (101, 102, 103) for q, s in ((90, "B"), (5, "S"))]
        self.assertIn("stacked buying", fc.build(ticks(*rows), 1.0)[0]["flags"])

    def test_heavy_buying_that_closes_lower_is_absorbed(self):
        bar = fc.build(ticks(("09:15", 101, 100, "B"), ("09:16", 100, 10, "S")), 1.0)[0]
        self.assertIn("buying absorbed", bar["flags"])

    def test_a_missing_stock_does_not_break_the_page(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("No recorded ticks", fc.page({"symbol": "<x>"}, Path(folder)))


if __name__ == "__main__":
    unittest.main()
