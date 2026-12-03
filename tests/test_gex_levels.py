import unittest
from datetime import date

import gex_levels as g


def chain(spot=100.0):
    rows = []
    for k, ce, pe in ((80, 10, 900), (90, 50, 400), (100, 300, 300), (110, 700, 40), (120, 100, 10)):
        for side, oi in (("CE", ce), ("PE", pe)):
            rows.append({"spot": spot, "expiry": "2026-12-29", "strike": k, "side": side, "oi": oi * 100, "ltp": 5.0})
    return rows


class T(unittest.TestCase):
    def test_walls_are_oi_peaks_on_the_right_side(self):
        lv = g.stock_levels(date(2026, 12, 3), chain())
        self.assertEqual(lv["call_wall"], 110)
        self.assertEqual(lv["put_wall"], 80)
        self.assertTrue(lv["put_wall_edge"])
        self.assertFalse(lv["call_wall_edge"])

    def test_thin_chain_gives_none(self):
        self.assertIsNone(g.stock_levels(date(2026, 12, 3), chain()[:4]))

    def test_gamma_peaks_at_the_money(self):
        self.assertGreater(g.gamma(100, 100, 0.3, 0.05), g.gamma(100, 130, 0.3, 0.05))

    def test_strike_table_totals(self):
        lv = g.stock_levels(date(2026, 12, 3), chain())
        t = g.strike_table(lv)
        self.assertEqual(len(t["rows"]), 5)
        self.assertAlmostEqual(t["net_gex"], t["call_gex"] + t["put_gex"], places=2)
        self.assertGreater(t["call_gex"], 0)
        self.assertLess(t["put_gex"], 0)
        self.assertGreater(t["total_gex"], abs(t["net_gex"]) - 1e-9)

    def test_into_wall(self):
        g._CACHE[("x", "2026-12-03")] = {"AAA": {"spot": 100.0, "call_wall": 100.3, "put_wall": 90.0}}
        from pathlib import Path
        t = {"entry_time": "2026-12-03T10:00:00", "symbol": "AAA", "option_type": "CE", "underlying_entry": 100.0}
        self.assertTrue(g.into_wall(t, 0.5, Path("x")))
        self.assertFalse(g.into_wall({**t, "option_type": "PE"}, 0.5, Path("x")))
        self.assertIsNone(g.into_wall({**t, "symbol": "ZZZ"}, 0.5, Path("x")))


if __name__ == "__main__":
    unittest.main()
