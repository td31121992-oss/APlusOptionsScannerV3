import tempfile
import unittest
from pathlib import Path

import check7_shadow as c7


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write("data/reference/fno_sector_map.csv", "symbol,sector\nA,IT\nB,IT\nC,IT\nD,IT\n")
        self.write("data/chart_history/2026-12-29/market_watch_1m.csv",
                   "minute,symbol,from_open_pct\n09:40,A,1\n09:40,B,1\n09:40,C,1\n09:40,D,-1\n11:00,B,-5\n11:00,C,-5\n")
        self.write("data/signal_snapshots/2026-12-29.csv",
                   "time,symbol,direction,status,rel_volume\n2026-12-29T09:40:00+05:30,A,BULLISH,PASSED_ALL_GATES,2.0\n")
        self.trade = {"entry_time": "2026-12-29T09:41:00+05:30", "symbol": "A", "option_type": "CE", "direction": "BULLISH", "rule_nifty_pct_open": 0.2,
                      "fut_oi_chg_day_pct": 3, "kl_orh_dist_pct": 0.4, "kl_pdh_dist_pct": -0.1, "oc_os_ratio": 2, "oc_room_pct": 5}

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_six_of_seven_passes_and_later_prices_are_not_used(self):
        self.assertEqual(c7.tags(self.trade, self.root), {"dx_check7_count": 6, "dx_check6_block": False})

    def test_five_of_seven_is_blocked(self):
        self.assertTrue(c7.tags({**self.trade, "oc_room_pct": 1}, self.root)["dx_check6_block"])

    def test_an_unknown_item_leaves_the_tag_empty(self):
        self.assertIsNone(c7.tags({**self.trade, "oc_os_ratio": None}, self.root)["dx_check6_block"])


if __name__ == "__main__":
    unittest.main()
