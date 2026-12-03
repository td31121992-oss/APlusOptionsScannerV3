import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import ask_lookups as L

NOW = datetime(2026, 12, 3, 16, 0, tzinfo=L.IST)
EXP = int(datetime(2026, 12, 29, tzinfo=L.IST).timestamp() * 1000)
EXP2 = int(datetime(2027, 1, 25, tzinfo=L.IST).timestamp() * 1000)
MASTER = [
    {"underlying_symbol": "ADANIENT", "instrument_type": "CE", "strike_price": 2550.0, "expiry": EXP, "instrument_key": "K1"},
    {"underlying_symbol": "ADANIENT", "instrument_type": "CE", "strike_price": 2550.0, "expiry": EXP2, "instrument_key": "K2"},
    {"underlying_symbol": "ADANIPORTS", "instrument_type": "CE", "strike_price": 1500.0, "expiry": EXP, "instrument_key": "K3"},
    {"underlying_symbol": "FORTIS", "instrument_type": "CE", "strike_price": 820.0, "expiry": EXP, "instrument_key": "K4"},
]
UNI = ["ADANIENT", "ADANIPORTS", "FORTIS", "TCS"]


class FakeClient:
    def _get(self, path, params, auth=True):
        self.path = path
        c = [["2026-12-03T09:16:00+05:30", 100, 101, 99, 100, 10, 5], ["2026-12-03T09:17:00+05:30", 100, 120, 98, 110, 20, 6]]
        return {"data": {"candles": c[::-1]}}


class T(unittest.TestCase):
    def root(self, trades):
        d = Path(tempfile.mkdtemp())
        (d / "data" / "reports").mkdir(parents=True)
        (d / "data" / "reports" / "paper_trade_history.json").write_text(json.dumps(trades), encoding="utf-8")
        return d

    def trade(self, **kw):
        t = {"paper_trade_id": "1", "symbol": "FORTIS", "option_type": "CE", "strike": 820, "entry_time": "2026-12-03T09:36:00", "exit_time": "2026-12-03T15:30:00", "entry_price": 35, "exit_price": 68,
             "net_pnl": 25000, "status": "CLOSED", "exit_reason": "SESSION_END"}
        t.update(kw)
        return t

    def test_yes_and_no(self):
        r = self.root([self.trade()])
        self.assertIn("YES", L.trades_answer(["FORTIS"], date(2026, 12, 3), "today", r))
        self.assertIn("NO - we have not traded TCS", L.trades_answer(["TCS"], date(2026, 12, 3), "today", r))

    def test_open_trade_flagged(self):
        r = self.root([self.trade(status="OPEN", exit_time=None)])
        self.assertIn("STILL OPEN", L.trades_answer(["FORTIS"], date(2026, 12, 3), "today", r))

    def test_trade_answer_needs_trade_words_and_symbol(self):
        r = self.root([self.trade()])
        self.assertIsNotNone(L.trade_answer("have we traded fortis today?", NOW, r, UNI))
        self.assertIsNone(L.trade_answer("why is the market red", NOW, r, UNI))

    def test_prefix_expands(self):
        self.assertEqual(L.match_symbols(["have", "we", "taken", "adani"], UNI), ["ADANIENT", "ADANIPORTS"])
        self.assertEqual(L.match_symbols(["fortis"], UNI), ["FORTIS"])

    def test_option_parse_and_resolve(self):
        spec = L.parse_option("check adani 2550 CE today")
        self.assertEqual((spec["strike"], spec["side"]), (2550.0, "CE"))
        row, note = L.resolve_contract(MASTER, spec, date(2026, 12, 3))
        self.assertEqual(row["instrument_key"], "K1")
        self.assertIn("29 Dec", note)
        row, why = L.resolve_contract(MASTER, L.parse_option("adani 9999 ce"), date(2026, 12, 3))
        self.assertIsNone(row)

    def test_option_answer_path_and_chart(self):
        r = L.option_answer("check adani 2550 CE today", NOW, self.root([]), FakeClient(), MASTER)
        self.assertTrue(r["ok"])
        self.assertIn("Opened 100.00", r["answer"])
        self.assertIn("high 120.00", r["answer"])
        self.assertEqual(len(r["chart"]["points"]), 2)

    def test_non_matching_returns_none(self):
        self.assertIsNone(L.option_answer("how is the market", NOW, self.root([]), FakeClient(), MASTER))


if __name__ == "__main__":
    unittest.main()
