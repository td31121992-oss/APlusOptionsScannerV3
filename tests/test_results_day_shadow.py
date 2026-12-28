import unittest
from datetime import date

import results_day_shadow as rd


def minutes(pairs):
    """{"HH:MM": (open, close)}"""
    return dict(pairs)


STOCK_UP = {"09:15": (100.0, 100.2), "09:29": (100.6, 100.8), "09:30": (100.9, 101.0), "15:09": (102.9, 103.0), "15:20": (90.0, 90.0)}


class ResultsDayShadowTests(unittest.TestCase):
    def test_stocks_are_those_that_reported_since_the_previous_trading_day(self):
        events = [("AAA", "2026-12-24", "RESULTS"), ("BBB", "2026-12-26", "FINANCIAL RESULTS"), ("CCC", "2026-12-28", "RESULTS"),
                  ("DDD", "2026-12-23", "RESULTS"), ("EEE", "2026-12-24", "DIVIDEND")]
        # Monday 28 Dec 2026: the previous trading day is Thursday 24 Dec (25 is a holiday), so the weekend filing counts too
        self.assertEqual(rd.reporting_stocks(events, date(2026, 12, 28)), ["AAA", "BBB"])

    def test_follows_the_first_fifteen_minutes_from_0930_to_1510(self):
        r = rd.stock_result(STOCK_UP)
        self.assertEqual((r["direction"], r["signal_price"]), ("UP", 100.8))
        self.assertAlmostEqual(r["first_move_pct"], 0.8, places=6)
        self.assertAlmostEqual(r["stock_pct"], (103.0 / 100.9 - 1) * 100, places=6)

    def test_a_falling_stock_counts_the_fall_as_the_gain(self):
        down = {"09:15": (100.0, 99.8), "09:29": (99.3, 99.2), "09:30": (99.1, 99.0), "15:09": (97.2, 97.0)}
        r = rd.stock_result(down)
        self.assertEqual(r["direction"], "DOWN")
        self.assertAlmostEqual(r["stock_pct"], (1 - 97.0 / 99.1) * 100, places=6)

    def test_no_case_when_the_first_move_is_small_or_prices_are_missing(self):
        self.assertIsNone(rd.stock_result({"09:15": (100.0, 100.0), "09:29": (100.3, 100.4), "09:30": (100.4, 100.4), "15:09": (103.0, 103.0)}))
        self.assertIsNone(rd.stock_result({"09:15": (100.0, 100.0), "09:29": (101.0, 101.0), "09:30": (101.0, 101.0), "11:00": (102.0, 102.0)}))

    def test_option_is_bought_at_the_0930_open_and_sold_at_1510_after_cost(self):
        option = {"09:30": (20.0, 21.0), "12:00": (26.0, 27.0), "15:09": (23.0, 24.0), "15:25": (5.0, 5.0)}
        r = rd.option_result(option)
        self.assertEqual((r["option_entry"], r["option_exit"]), (20.0, 24.0))
        self.assertAlmostEqual(r["option_pct"], 20.0 - rd.OPTION_COST_PCT, places=6)
        self.assertIsNone(rd.option_result({"10:15": (20.0, 21.0), "15:09": (23.0, 24.0)}))   # nothing to buy at 09:30

    def test_verdict_needs_fifty_cases_and_drops_the_two_best_days(self):
        cases = [{"day": f"2027-01-{d:02d}", "stock_pct": 0.1, "option_pct": -1.0} for d in range(1, 26) for _ in range(2)]
        for c in cases:
            if c["day"] in ("2027-01-01", "2027-01-02"):
                c["stock_pct"], c["option_pct"] = 20.0, 90.0
        v = rd.verdict(cases)
        self.assertEqual((v["cases"], v["ready"], v["passed"]), (50, True, False))
        self.assertAlmostEqual(v["stock_without_best_days"], 0.1 - rd.STOCK_COST_PCT, places=6)
        self.assertFalse(rd.verdict(cases[:49])["ready"])


if __name__ == "__main__":
    unittest.main()
