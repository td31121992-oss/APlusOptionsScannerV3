import csv
import gzip
import tempfile
import unittest
from pathlib import Path

import ob_list

# flat candles, then one red candle and a strong green break: a bullish block
PRICES = [(100, 101, 99, 100)] * 18 + [(100, 100.5, 99, 99.2), (99.2, 108, 99.2, 107)]


def tick_file(path: Path, candles) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["ts", "sym", "ltp", "vol", "tq", "side"])
        volume = 0
        for i, candle in enumerate(candles):
            minute = 555 + i * 5
            for second, price in enumerate(candle):
                volume += 10
                writer.writerow([f"{minute // 60:02d}:{minute % 60:02d}:{second:02d}", "ABC", price, volume, 10, "B"])


class ObListTests(unittest.TestCase):
    def test_bullish_block_listed_with_the_time_it_became_known(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tick_file(root / "data" / "ticks" / "2026-12-29" / "ABC.csv.gz", PRICES)
            out = ob_list.build(root)
        row = out["rows"][0]
        self.assertEqual((out["day"], row["symbol"], row["side"]), ("2026-12-29", "ABC", "bull"))
        self.assertEqual(row["known"], "10:55")
        self.assertEqual((row["low"], row["high"]), (99.0, 100.5))
        self.assertEqual(row["buy_share"], 100)

    def test_the_candle_still_forming_is_left_out(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ABC.csv.gz"
            tick_file(path, PRICES)
            self.assertEqual(len(ob_list.candles(path, until=555 + 19 * 5 + 2)), 19)

    def test_no_ticks_gives_an_empty_list(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(ob_list.build(Path(folder))["rows"], [])


if __name__ == "__main__":
    unittest.main()
