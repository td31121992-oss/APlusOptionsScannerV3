import tempfile
import unittest
from pathlib import Path

import market_rule_shadow as mr
import shadow_scoreboard


class MarketRuleShadowTests(unittest.TestCase):
    def test_needs_the_market_on_the_trades_side_and_still_moving_that_way(self):
        rising = {555: 0.1, 560: 0.2, 565: 0.3, 570: 0.4, 575: 0.5}
        fading = {555: 0.9, 560: 0.8, 565: 0.7, 570: 0.6, 575: 0.5}
        self.assertTrue(mr.takes("CE", 580, rising))
        self.assertFalse(mr.takes("PE", 580, rising))
        self.assertFalse(mr.takes("CE", 580, fading))       # above the open but falling back
        self.assertFalse(mr.takes("PE", 580, fading))       # falling but still above the open
        self.assertIsNone(mr.takes("CE", 559, rising))      # no completed candle yet

    def test_median_of_the_days_footprint(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "data" / "ticks" / "footprint" / "2026-12-31.csv"
            path.parent.mkdir(parents=True)
            rows = ["day,symbol,minute,open,close"] + [f"2026-12-31,S{i},{m},100,{100 + step}" for i in range(101) for m, step in ((555, 1), (560, 2))]
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")
            self.assertEqual({m: round(v, 2) for m, v in mr.market("2026-12-31", root).items()}, {555: 1.0, 560: 2.0})
            self.assertTrue(mr.tags({"entry_time": "2026-12-31T09:25:00", "option_type": "CE"}, root)["dx_market_rule"])

    def test_scoreboard_counts_only_from_31_december(self):
        rule = next(f for name, (_k, f) in shadow_scoreboard.GATES.items() if name.startswith("Market rule"))
        self.assertTrue(rule({"entry_time": "2026-12-31T10:00:00", "dx_market_rule": False}))
        self.assertFalse(rule({"entry_time": "2026-12-31T10:00:00", "dx_market_rule": True}))
        self.assertIsNone(rule({"entry_time": "2026-12-30T10:00:00", "dx_market_rule": False}))
        self.assertIsNone(rule({"entry_time": "2026-12-31T10:00:00", "dx_market_rule": None}))


if __name__ == "__main__":
    unittest.main()
