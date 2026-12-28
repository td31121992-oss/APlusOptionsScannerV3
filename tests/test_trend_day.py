import unittest

import trend_day as td


def day(closes, vwap):
    return [{"m": 555 + 5 * i, "h": c + 0.5, "l": c - 0.5, "c": c, "vwap": vwap} for i, c in enumerate(closes)]


class TrendDayTests(unittest.TestCase):
    def test_a_held_downtrend_signals_at_the_first_close_under_yesterdays_low(self):
        bars = day([99, 98, 98, 97, 97, 96, 96, 96, 96, 96, 94, 93], 100)
        self.assertEqual(td.find(bars, 110, 95), [{"side": "DOWN", "candle": "10:05", "price": 94}])

    def test_no_signal_when_price_kept_crossing_vwap(self):
        bars = day([99, 98, 98, 101, 101, 101, 96, 96, 96, 96, 94, 93], 100)
        self.assertEqual(td.find(bars, 110, 95), [])

    def test_the_up_side_is_the_mirror(self):
        bars = day([101, 102, 102, 103, 103, 104, 104, 104, 104, 104, 106, 107], 100)
        self.assertEqual(td.find(bars, 105, 90)[0]["side"], "UP")


if __name__ == "__main__":
    unittest.main()
