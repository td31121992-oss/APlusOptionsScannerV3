import unittest

import derived_tags
import shadow_scoreboard
import stall_shadow as ss

TRADE = {"entry_time": "2026-12-30T09:40:00+05:30", "option_type": "PE", "entry_price": 100, "quantity": 10, "net_pnl": 0, "gross_pnl": 100, "option_stop": 84, "recent_move_15m_percent": -0.5}
TEN = 10 * 3600


class StallShadowTests(unittest.TestCase):
    def test_sold_after_an_hour_without_a_new_high_once_up_20(self):
        ticks = [(TEN, 130, 130), (TEN + 1800, 120, 120), (TEN + 3600, 118, 118), (TEN + 4000, 160, 160)]
        self.assertEqual(ss.stall_pnl(TRADE, ticks), 18 * 10 - 100)

    def test_a_trade_that_was_never_up_20_is_left_alone(self):
        ticks = [(TEN, 110, 110), (TEN + 7200, 105, 105), (15 * 3600 + 1800, 108, 108)]
        self.assertEqual(ss.stall_pnl(TRADE, ticks), 8 * 10 - 100)

    def test_put_after_a_fall(self):
        self.assertTrue(ss.put_after_fall(TRADE))
        self.assertFalse(ss.put_after_fall({**TRADE, "option_type": "CE"}))
        self.assertFalse(ss.put_after_fall({**TRADE, "recent_move_15m_percent": -0.2}))
        self.assertIsNone(ss.put_after_fall({**TRADE, "entry_time": "2026-12-29T09:40:00+05:30"}))

    def test_both_are_on_the_records(self):
        self.assertIn("dx_x_stall60", derived_tags.FORWARD_VARIANTS)
        self.assertTrue(any("after a fall" in name for name in shadow_scoreboard.__dict__.get("RULES", {})) or "dx_e_putfall_block" in open(shadow_scoreboard.__file__, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
