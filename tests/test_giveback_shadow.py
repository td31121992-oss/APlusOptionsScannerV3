import unittest

import giveback_shadow as gs

T0 = 9 * 3600 + 40 * 60
TRADE = {"entry_time": "2026-12-29T09:40:00+05:30", "entry_price": 100, "quantity": 10, "net_pnl": 0, "gross_pnl": 100, "option_stop": 85}


def ticks(*prices):
    return [(T0 + 60 * (i + 1), p, p) for i, p in enumerate(prices)]


class GiveBackTests(unittest.TestCase):
    def test_lock_half_sells_when_half_of_the_best_gain_is_gone(self):
        self.assertEqual(gs.tags(TRADE, ticks(130, 114, 90))["dx_x_lockhalf"], 14 * 10 - 100)

    def test_waiting_buys_at_the_higher_price_and_skips_a_dud(self):
        self.assertEqual(gs.tags(TRADE, ticks(103, 120, 110))["dx_e_trig3"], round((110 - 103) * 10 - 100, 2))
        self.assertEqual(gs.tags(TRADE, ticks(101, 90, 80))["dx_e_trig3"], 0.0)

    def test_nothing_before_the_first_day_or_without_prices(self):
        self.assertIsNone(gs.tags({**TRADE, "entry_time": "2026-12-28T09:40:00+05:30"}, ticks(103))["dx_e_trig3"])
        self.assertIsNone(gs.tags(TRADE, None)["dx_x_lockhalf"])


if __name__ == "__main__":
    unittest.main()
