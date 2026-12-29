import unittest

import derived_tags
import reversal_shadow as rs

PUT = {"entry_time": "2026-12-30T09:45:00+05:30", "option_type": "PE", "entry_price": 100, "quantity": 10, "net_pnl": 0, "gross_pnl": 100, "option_stop": 84}
BARS = [("09:30", 100, 99, 99, -5), ("09:35", 99, 98, 98, -5), ("09:40", 98, 97, 97, -5), ("09:45", 97, 96, 96, -5), ("10:00", 101, 96, 100, 9)]
AT = 36000                                        # 10:00:00


class ReversalShadowTests(unittest.TestCase):
    def test_put_sold_when_buyers_take_over_after_20_percent(self):
        ticks = [(AT, 125, 125), (AT + 300, 118, 118), (AT + 600, 150, 150), (15 * 3600 + 1800, 150, 150)]
        self.assertEqual(rs.reversal_end("09:45", False, BARS), AT + 300)
        self.assertEqual(rs.reversal_pnl(PUT, ticks, BARS), 18 * 10 - 100)

    def test_left_alone_when_it_was_never_up_20(self):
        ticks = [(AT, 110, 110), (AT + 300, 105, 105), (15 * 3600 + 1800, 108, 108)]
        self.assertEqual(rs.reversal_pnl(PUT, ticks, BARS), 8 * 10 - 100)

    def test_not_counted_before_30_december_or_without_footprint(self):
        ticks = [(AT, 125, 125)]
        self.assertIsNone(rs.reversal_pnl({**PUT, "entry_time": "2026-12-29T09:45:00+05:30"}, ticks, BARS))
        self.assertIsNone(rs.reversal_pnl(PUT, ticks, None))
        self.assertIn("dx_x_reversal20", derived_tags.FORWARD_VARIANTS)


if __name__ == "__main__":
    unittest.main()
