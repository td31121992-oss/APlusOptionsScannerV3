import csv
import tempfile
import unittest
from pathlib import Path

import daily_bias as db

HEAD = ["day", "symbol", "close", "prev_close", "ttl_qty", "turnover_cr", "trades", "deliv_qty", "deliv_per", "fut_expiry", "fut_oi", "fut_oi_chg", "fut_close", "fut_settle", "call_oi", "put_oi", "call_vol", "put_vol", "call_prem_cr", "put_prem_cr"]


def _write(root: Path, day: str, rows: list[list]):
    folder = root / "data" / "nse_daily" / "summary"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{day}.csv").open("w", encoding="utf-8", newline="") as h:
        w = csv.writer(h)
        w.writerow(HEAD)
        w.writerows(rows)


def _row(day, sym, close, prev, oi, doi, call_oi, put_oi, expiry="2026-12-29"):
    return [day, sym, close, prev, 1000, 10, 100, 500, 40, expiry, oi, doi, close, close, call_oi, put_oi, 1, 1, 1, 1]


class DailyBiasTests(unittest.TestCase):
    def test_rules_and_scoring(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            d1 = [_row("2026-12-01", f"S{i:03d}", 100.0, 100.0, 1000, 10, 1000, 500 + i) for i in range(100)]
            d1[0] = _row("2026-12-01", "S000", 103.0, 100.0, 1100, 100, 1000, 500)        # +3% with OI up ~10% -> BIG_BUILDUP bullish
            d1[1] = _row("2026-12-01", "S001", 97.0, 100.0, 1100, 100, 1000, 500)         # -3% with OI up -> BIG_BUILDUP bearish
            d1[2] = _row("2026-12-01", "S002", 100.0, 100.0, 1000, 10, 1000, 900, expiry="2026-12-01")  # top put/call but expiry day -> left out
            _write(root, "2026-12-01", d1)
            out = db.bias("2026-12-01", root)
            got = {(r["symbol"], r["rule"], r["side"]) for r in out["rows"]}
            self.assertIn(("S000", "BIG_BUILDUP", "BULLISH"), got)
            self.assertIn(("S001", "BIG_BUILDUP", "BEARISH"), got)
            self.assertFalse(any(r["symbol"] == "S002" for r in out["rows"]))
            self.assertTrue(any(r["rule"] == "PUT_CALL_TOP" for r in out["rows"]))
            d2 = [_row("2026-12-02", r[1], float(r[2]) * (1.02 if r[1] == "S000" else 0.99 if r[1] == "S001" else 1.0), r[2], 1000, 0, 1000, 500) for r in d1]
            _write(root, "2026-12-02", d2)
            mv = db.score_day("2026-12-02", root)
            self.assertGreater(len(mv), 1)
            self.assertEqual(db.score_day("2026-12-01", root), [])                  # no earlier file

    def test_fall_on_delivery_rule_and_rule_split(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for k in range(12):                                         # 12 earlier files: delivery 40 for every stock
                day = f"2026-11-{k + 1:02d}"
                _write(root, day, [_row(day, f"S{i:03d}", 100.0, 100.0, 1000, 10, 1000, 500) for i in range(100)])
            day = "2026-11-20"
            rows = [_row(day, f"S{i:03d}", 100.0, 100.0, 1000, 10, 1000, 500) for i in range(100)]
            rows[0] = _row(day, "S000", 98.0, 100.0, 1000, 10, 1000, 500)               # down 2% ...
            rows[0][8] = 60                                                              # ... on delivery 60 = 1.5x its 40 average -> FALL_ON_DELIVERY
            rows[1] = _row(day, "S001", 98.0, 100.0, 1000, 10, 1000, 500)               # down 2% on normal delivery -> no
            _write(root, day, rows)
            got = {(r["symbol"], r["rule"]) for r in db.bias(day, root)["rows"]}
            self.assertIn(("S000", "FALL_ON_DELIVERY"), got)
            self.assertNotIn(("S001", "FALL_ON_DELIVERY"), got)
            nxt = "2026-11-21"
            _write(root, nxt, [_row(nxt, f"S{i:03d}", 101.0 if i == 0 else 100.0, 100.0, 1000, 0, 1000, 500) for i in range(100)])
            moves = db.score_day(nxt, root, db.S05_RULES)
            self.assertEqual(len(moves), 1)
            self.assertAlmostEqual(moves[0], 1.0, places=1)                              # S000 rose 1% while the market median was flat

    def test_missing_files(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(db.bias(None, Path(t))["ok"])


if __name__ == "__main__":
    unittest.main()
