import tempfile
import unittest
from pathlib import Path

import pandas as pd

from breakout_engine import detectors, paper, records


def bars(day, sym, prices, volume=100):
    return pd.DataFrame([{"day": day, "sym": sym, "m": 555 + i, "o": p, "h": p, "l": p, "c": p, "v": volume} for i, p in enumerate(prices)])


class BreakoutEngineTests(unittest.TestCase):
    def test_early_needs_volume_move_and_open_interest(self):
        history = pd.concat([bars(f"d{i}", "AAA", [100] * 30) for i in range(5)])
        today = bars("t", "AAA", [100] * 24 + [100, 100.2, 100.4] + [100.4] * 3)
        today.loc[today.m.between(579, 581), "v"] = 500
        norm = detectors.norms(detectors.resample(history, 3))
        oi = pd.DataFrame({"sym": "AAA", "min": [566, 581], "oi": [1000, 1010]})
        found = detectors.early(detectors.resample(today, 3), norm, oi)
        self.assertEqual([(r.sym, r.side, r.m) for r in found.itertuples()], [("AAA", 1, 582)])
        self.assertTrue(detectors.early(detectors.resample(today, 3), norm, oi.assign(oi=1000)).empty)

    def test_confirmed_break_of_yesterdays_high(self):
        history = pd.concat([bars(f"d{i}", "AAA", [100] * 60) for i in range(5)])
        today = bars("t", "AAA", [100] * 25 + [101] * 10)
        today.loc[today.m.between(580, 584), "v"] = 400
        norm = detectors.norms(detectors.resample(history, 5))
        found = detectors.confirmed(detectors.resample(today, 5), norm, {"AAA": (100.5, 99)}, {"AAA": "X"})
        self.assertEqual([(r.sym, r.side, r.m) for r in found.itertuples()], [("AAA", 1, 585)])

    def test_context_records_what_was_known_at_the_signal(self):
        history = pd.concat([bars(f"d{i}", "AAA", [100] * 60) for i in range(5)])
        today = bars("t", "AAA", [100] * 25 + [101] * 10)
        found = pd.DataFrame([{"sym": "AAA", "side": 1, "m": 585, "price": 101.0}])
        oi = pd.DataFrame({"sym": "AAA", "min": [570, 585], "oi": [1000, 1010]})
        got = detectors.context(found, today, history, oi, {"AAA": (100.5, 99)}, {"AAA": "X"})[0]
        self.assertEqual((got["level"], got["rel_volume"], got["oi_chg_pct"], got["market_pct"]), (100.5, 1.0, 1.0, 1.0))
        self.assertGreater(got["vwap_pct"], 0)

    def test_trade_needs_a_3_percent_rise_and_keeps_the_stop(self):
        self.assertEqual(paper.price_trade([(600, 100, 101, 99, 100)], 600)[0], "NO_FOLLOW_THROUGH")
        status, entry, result = paper.price_trade([(600, 100, 104, 100, 104), (605, 103, 104, 80, 85)], 600)
        self.assertEqual((status, round(entry, 2), result), ("TRADED", 103.0, -17.0))

    def test_futures_file_is_read_by_its_contract_column(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data" / "futures"
            path.mkdir(parents=True)
            pd.DataFrame([{"captured_at": "2026-12-30T09:20:00+05:30", "symbol": "AAA", "kind": "STK", "contract": c, "oi": 5} for c in ("NEAR", "NEXT")]
                         ).to_csv(path / "2026-12-30.csv.gz", index=False)
            f = paper.futures_oi("2026-12-30", Path(folder))
        self.assertEqual(f.to_dict("records"), [{"sym": "AAA", "min": 560, "oi": 5}])

    def test_waits_while_the_request_budget_is_used_up(self):
        calls, waits = [], []

        def call():
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("shared Upstox budget (low) used up")
            return "ok"

        self.assertEqual(paper.patient(call, sleep=waits.append), "ok")
        self.assertEqual(len(waits), 2)

    def test_saved_rows_are_summarised(self):
        row = {k: "" for k in records.FIELDS}
        with tempfile.TemporaryDirectory() as folder:
            records.save("2026-12-30", [{**row, "day": "2026-12-30", "detector": "EARLY", "status": "TRADED", "result_pct": 4}], Path(folder))
            s = records.summary(records.load(Path(folder)))
        self.assertEqual((s["EARLY"]["trades"], s["EARLY"]["average"], s["CONFIRMED"]["trades"]), (1, 4.0, 0))


if __name__ == "__main__":
    unittest.main()
