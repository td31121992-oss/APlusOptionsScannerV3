import unittest
from unittest.mock import patch

import shadow_scoreboard


class WallSpreadQualityTests(unittest.TestCase):
    def test_keeps_only_trades_with_all_three_from_31_december(self):
        rule = next(f for name, (_k, f) in shadow_scoreboard.GATES.items() if name.startswith("Only with no GEX wall"))
        good = {"entry_time": "2026-12-31T10:00:00", "gs_spread_wide": False, "q_score": 5}
        with patch("gex_levels.into_wall", lambda t: False):
            self.assertFalse(rule(good))
            self.assertTrue(rule({**good, "q_score": 3}))
            self.assertTrue(rule({**good, "gs_spread_wide": True}))
            self.assertIsNone(rule({**good, "entry_time": "2026-12-30T10:00:00"}))
        with patch("gex_levels.into_wall", lambda t: True):
            self.assertTrue(rule(good))
        with patch("gex_levels.into_wall", lambda t: None):
            self.assertIsNone(rule(good))


if __name__ == "__main__":
    unittest.main()
