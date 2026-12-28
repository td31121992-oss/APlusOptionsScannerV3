import gzip
import tempfile
import unittest
from pathlib import Path

import chart_lab


class RecordedCandleTests(unittest.TestCase):
    def test_a_day_missing_from_history_is_built_from_the_ticks(self):
        with tempfile.TemporaryDirectory() as folder:
            day = Path(folder) / "data" / "ticks" / "2026-12-28"
            day.mkdir(parents=True)
            with gzip.open(day / "ABC.csv.gz", "wt", encoding="utf-8") as handle:
                handle.write("ts,ltp,tq\n09:05:00.000,9,5\n09:15:01.000,10,100\n09:19:59.000,12,50\n09:20:00.000,11,10\n09:21:00.000,8,\n")
            five = chart_lab.recorded("ABC", "2026-12-24", 5, Path(folder))
            self.assertEqual([(r["o"], r["h"], r["l"], r["c"], r["v"]) for r in five], [(10, 12, 10, 12, 150), (11, 11, 11, 11, 10)])
            one_day = chart_lab.recorded("ABC", "2026-12-24", 0, Path(folder))
            self.assertEqual((one_day[0]["d"], one_day[0]["h"], one_day[0]["v"]), ("2026-12-28", 12, 160))
            self.assertEqual(chart_lab.recorded("ABC", "2026-12-28", 5, Path(folder)), [])


if __name__ == "__main__":
    unittest.main()
