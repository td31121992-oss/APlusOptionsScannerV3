import unittest
from datetime import datetime

import pandas as pd

import premarket_breakout as pb


def frames(days, **last_close):
    """Flat stocks with a 100-101 range; the last day's close can be overridden per stock."""
    symbols = list(last_close)
    data = {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0}
    out = {field: pd.DataFrame(value, index=days, columns=symbols) for field, value in data.items()}
    for symbol, close in last_close.items():
        out["close"].at[days[-1], symbol] = close
    return out


DAYS = [f"2026-12-{d:02d}" for d in range(1, 24)]          # ends Wed 23 Dec


class BreakoutTests(unittest.TestCase):
    def test_only_stocks_near_the_level_are_listed(self):
        f = frames(DAYS, A=100.5, B=100.0, C=95.0)
        watch, nearest = pb.pick(pb.measures(f), DAYS[-1], "UP")
        self.assertEqual([i["symbol"] for i in nearest], ["A", "B"])
        self.assertEqual(sorted(i["symbol"] for i in watch), ["A", "B"])

    def test_outcome_enters_at_the_level_and_a_gap_enters_at_the_open(self):
        item = {"level": 101}
        self.assertEqual(pb.outcome(item, "UP", 100, 103, 99, 102, 100)["trade_pct"], round((102 / 101 - 1) * 100 - 0.25, 3))
        self.assertEqual(pb.outcome(item, "UP", 102, 103, 99, 102, 100)["trade_pct"], -0.25)
        self.assertIsNone(pb.outcome(item, "UP", 100, 100.5, 99, 100, 100)["trade_pct"])
        self.assertIsNone(pb.outcome(item, "UP", 200, 201, 199, 200, 100))

    def test_down_side_breaks_below(self):
        got = pb.outcome({"level": 99}, "DOWN", 100, 101, 97, 98, 100)
        self.assertTrue(got["broke"] and got["held"])
        self.assertGreater(got["trade_pct"], 0)

    def test_a_list_is_recorded_only_before_the_open_and_scored_later(self):
        f = frames(DAYS, A=100.5)
        self.assertEqual(pb.update([], f, datetime(2026, 12, 24, 10, 0)), [])
        ledger = pb.update([], f, datetime(2026, 12, 24, 8, 45))
        self.assertIsNone(ledger[0]["session"])
        later = frames(DAYS + ["2026-12-24"], A=102.0)
        later["high"].at["2026-12-24", "A"] = 103.0
        later["close"].at[DAYS[-1], "A"] = 100.5
        scored = pb.update(ledger, later, datetime(2026, 12, 24, 18, 0))
        self.assertEqual(scored[0]["session"], "2026-12-24")
        self.assertTrue(scored[0]["lists"][0]["items"][0]["result"]["held"])


if __name__ == "__main__":
    unittest.main()
