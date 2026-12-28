import unittest
from datetime import date

import option_month_archive as om


class OptionMonthArchiveTests(unittest.TestCase):
    def test_runs_on_expiry_day_and_the_trading_day_before(self):
        expiry = date(2026, 12, 29)                                     # Tuesday
        self.assertTrue(om.due(date(2026, 12, 29), expiry))
        self.assertTrue(om.due(date(2026, 12, 28), expiry))
        self.assertFalse(om.due(date(2026, 12, 24), expiry))
        self.assertTrue(om.due(date(2026, 12, 24), date(2026, 12, 28)))  # holiday and weekend in between

    def test_long_ranges_are_split_into_pieces_of_at_most_28_days(self):
        pieces = om.chunks(date(2026, 11, 24), date(2026, 12, 29))
        self.assertEqual(pieces, [(date(2026, 11, 24), date(2026, 12, 21)), (date(2026, 12, 22), date(2026, 12, 29))])

    def test_at_the_money_strike_per_day(self):
        self.assertEqual(om.atm_strikes({"d1": 104.0, "d2": 111.0}, [90.0, 100.0, 110.0, 120.0]), {"d1": 100.0, "d2": 110.0})

    def test_premium_move_is_first_open_to_last_close_of_the_day(self):
        candles = [["2026-12-01T09:20:00+05:30", 12, 15, 11, 14, 5], ["2026-12-01T09:15:00+05:30", 10, 13, 9, 12, 5],
                   ["2026-12-02T09:15:00+05:30", 20, 21, 19, 18, 5]]
        self.assertEqual(om.day_move(candles, "2026-12-01"), (10, 14, 15))
        self.assertIsNone(om.day_move(candles, "2026-12-03"))


if __name__ == "__main__":
    unittest.main()
