import unittest

import market_turn_alert as mt


def series(*levels):
    """One value per minute from 09:20."""
    return [(f"{9 + (20 + i) // 60:02d}:{(20 + i) % 60:02d}", v) for i, v in enumerate(levels)]


class TurnTests(unittest.TestCase):
    def test_red_to_green_needs_twenty_points_from_the_low_held_three_minutes(self):
        self.assertEqual(mt.turns(series(0.30, 0.18, 0.18, 0.39, 0.40)), [])
        found = mt.turns(series(0.30, 0.18, 0.18, 0.39, 0.40, 0.45))
        self.assertEqual([(t["minute"], t["to"], t["from_share"], t["share"]) for t in found], [("09:25", "GREEN", 0.18, 0.45)])

    def test_the_next_alert_is_only_the_opposite_turn_from_the_new_high(self):
        found = mt.turns(series(0.20, 0.45, 0.45, 0.45, 0.70, 0.70, 0.70, 0.49, 0.49, 0.49))
        self.assertEqual([t["to"] for t in found], ["GREEN", "RED"])
        self.assertEqual(found[1]["from_share"], 0.70)

    def test_open_trades_on_the_wrong_side_are_listed(self):
        trades = [{"status": "OPEN", "symbol": "A", "option_type": "PE"}, {"status": "OPEN", "symbol": "B", "option_type": "CE"},
                  {"status": "CLOSED", "symbol": "C", "option_type": "PE"}]
        text = mt.message({"minute": "10:40", "to": "GREEN", "from_share": 0.18, "share": 0.45}, trades)
        self.assertIn("RED to GREEN", text)
        self.assertIn("A PE", text)
        self.assertNotIn("B CE", text)
        self.assertNotIn("C PE", text)


class ShadowExitTests(unittest.TestCase):
    TRADE = {"entry_time": "2026-12-29T09:40:00+05:30", "exit_time": "2026-12-29T11:00:00+05:30", "entry_price": 100, "exit_price": 80,
             "quantity": 10, "option_type": "PE", "gross_pnl": -200, "net_pnl": -300}
    SHARE = dict(series(*([0.20] * 30 + [0.45] * 120)))                  # 20% up at entry, 45% up from 09:50

    def ticks(self, price):
        return [(h * 3600 + m * 60, price, price) for h in (9, 10) for m in range(60)]

    def test_cuts_a_losing_trade_when_twenty_points_of_stocks_switch_against_it(self):
        self.assertAlmostEqual(mt.switch_exit_pnl(self.TRADE, self.ticks(90.0), self.SHARE), (90 - 100) * 10 - 100)

    def test_a_trade_in_profit_is_left_alone(self):
        self.assertEqual(mt.switch_exit_pnl(self.TRADE, self.ticks(110.0), self.SHARE), -300)

    def test_nothing_before_the_first_forward_day(self):
        old = {**self.TRADE, "entry_time": "2026-12-28T09:40:00+05:30", "exit_time": "2026-12-28T11:00:00+05:30"}
        self.assertIsNone(mt.switch_exit_pnl(old, self.ticks(90.0), self.SHARE))


if __name__ == "__main__":
    unittest.main()
