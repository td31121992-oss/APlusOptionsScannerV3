import gzip
import json
import tempfile
import unittest
from pathlib import Path

import chart_lab
import chart_lab_replay as rp


class ReplayTests(unittest.TestCase):
    def test_payload_has_the_day_the_warmup_and_the_trades(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for day in ("2026-12-24", "2026-12-28"):
                (root / "data/ticks" / day).mkdir(parents=True)
                with gzip.open(root / "data/ticks" / day / "ABC.csv.gz", "wt", encoding="utf-8") as handle:
                    handle.write("ts,ltp,tq,side,bq,aq\n09:15:01.000,10,100,B,1,1\n09:16:00.000,11,50,S,1,1\n")
            (root / "data/reports").mkdir(parents=True)
            row = {"symbol": "ABC", "entry_time": "2026-12-28T09:16:00+05:30", "exit_time": "2026-12-28T10:00:00+05:30", "strike": 10.0, "option_type": "PE", "entry_price": 2, "exit_price": 3, "net_pnl": 5}
            (root / rp.TRADES).write_text(json.dumps({"paper_trades": [row, {**row, "symbol": "XYZ"}]}), encoding="utf-8")
            out = rp.payload("abc", "2026-12-28", root)
        self.assertEqual((out["day"], len(out["candles"]), len(out["delta"]), len(out["trades"])), ("2026-12-28", 4, 2, 1))
        self.assertEqual((out["trades"][0]["option"], out["trades"][0]["bull"]), ("10PE", False))
        self.assertEqual(out["candles"][2]["t"] % 86400, 555 * 60)          # chart times read as IST 09:15

    def test_bad_symbols_are_refused_and_the_page_has_the_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(rp.payload("../x", "", Path(folder))["ok"])
        for part in ('id="rpstart"', "function rpApply", "rpMarkers()"):
            self.assertIn(part, chart_lab.CHART_LAB_HTML)


if __name__ == "__main__":
    unittest.main()
