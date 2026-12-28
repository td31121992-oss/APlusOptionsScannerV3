import shutil
import tempfile
import unittest
from pathlib import Path

import derived_tags
import vwap_shadow as vs

TRADE = {"entry_time": "2026-12-29T09:40:00+05:30", "option_type": "PE", "symbol": "ABC", "entry_price": 100, "quantity": 10, "net_pnl": 0, "gross_pnl": 100, "option_stop": 84}
NOON = 12 * 3600


class VwapShadowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "data" / "order_book").mkdir(parents=True)
        rows = ["time,symbol,ltp,avg_price"]
        for clock, price in (("10:01", 98), ("11:01", 97), ("12:01", 103)):     # below VWAP (100) until the 12:00 candle closes above it
            rows.append(f"2026-12-29T{clock}:00+05:30,ABC,{price},100")
        (self.root / "data" / "order_book" / "2026-12-29.csv").write_text("\n".join(rows), encoding="utf-8")

    def value(self, ticks, trade=TRADE):
        return vs.tags(trade, ticks, self.root)["dx_x_vwap"]

    def test_a_put_is_held_below_vwap_and_sold_when_a_candle_closes_above_it(self):
        ticks = [(11 * 3600, 130, 130), (NOON + 300, 150, 150), (NOON + 600, 90, 90)]
        self.assertEqual(self.value(ticks), 50 * 10 - 100)

    def test_the_initial_stop_still_applies(self):
        self.assertEqual(self.value([(10 * 3600, 80, 80), (NOON + 300, 150, 150)]), -20 * 10 - 100)

    def test_nothing_is_recorded_when_the_option_record_stops_early_or_before_the_first_day(self):
        self.assertIsNone(self.value([(10 * 3600, 110, 110)]))
        self.assertIsNone(self.value([(NOON + 300, 150, 150)], {**TRADE, "entry_time": "2026-12-28T09:40:00+05:30"}))

    def test_it_is_on_the_scoreboard_list(self):
        self.assertIn("dx_x_vwap", derived_tags.FORWARD_VARIANTS)


if __name__ == "__main__":
    unittest.main()
