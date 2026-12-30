import unittest
from types import SimpleNamespace
from unittest.mock import patch

import shadow_scoreboard
import supertrend_shadow as st


def candles(closes, start=555):
    return [SimpleNamespace(hm=f"{(start + i * 5) // 60:02d}:{(start + i * 5) % 60:02d}", open=c, high=c + 0.5, low=c - 0.5, close=c) for i, c in enumerate(closes)]


FALL = [100.0] * 10 + [100.0 - i for i in range(20)]


class SuperTrendShadowTests(unittest.TestCase):
    def test_direction_follows_a_sustained_move(self):
        self.assertEqual(st.direction(candles(FALL)), -1)
        self.assertEqual(st.direction(candles(FALL + [81.0 + 2 * i for i in range(1, 12)])), 1)

    def test_marks_a_call_bought_into_a_fall(self):
        with patch.object(st, "day_candles", lambda day, root: {"ABC": candles(FALL)}), patch.object(st, "previous_day", lambda day, root: None):
            self.assertTrue(st.tags({"entry_time": "2026-12-31T13:00", "symbol": "ABC", "option_type": "CE"})["dx_st_against"])
            self.assertFalse(st.tags({"entry_time": "2026-12-31T13:00", "symbol": "ABC", "option_type": "PE"})["dx_st_against"])
            self.assertIsNone(st.tags({"entry_time": "2026-12-31T09:30", "symbol": "ABC", "option_type": "CE"})["dx_st_against"])

    def test_scoreboard_counts_only_from_31_december(self):
        rule = next(f for name, (_k, f) in shadow_scoreboard.GATES.items() if name.startswith("SuperTrend"))
        self.assertTrue(rule({"entry_time": "2026-12-31T10:00:00", "dx_st_against": True}))
        self.assertIsNone(rule({"entry_time": "2026-12-30T10:00:00", "dx_st_against": True}))


if __name__ == "__main__":
    unittest.main()
