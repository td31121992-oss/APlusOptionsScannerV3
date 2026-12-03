import unittest

import option_flow as o


def row(side, strike, ltp, prev, oi, doi, vol, bid=100, ask=100):
    return {"captured_at": "2026-12-03T15:29:01+05:30", "symbol": "X", "expiry": "2026-12-29", "spot": "100", "strike": strike, "side": side, "ltp": ltp, "previous_close": prev,
            "oi": oi, "oi_change": doi, "volume": vol, "bid_qty": bid, "ask_qty": ask, "iv": 0}


class T(unittest.TestCase):
    def test_leg_classification(self):
        self.assertEqual(o.leg(row("CE", 100, 12, 10, 5, 3, 10))["kind"], "long buildup")
        self.assertEqual(o.leg(row("CE", 100, 12, 10, 5, -3, 10))["kind"], "short covering")
        self.assertEqual(o.leg(row("PE", 100, 8, 10, 5, 3, 10))["kind"], "short buildup")
        self.assertEqual(o.leg(row("PE", 100, 8, 10, 5, -3, 10))["kind"], "long unwinding")
        self.assertEqual(o.leg(row("PE", 100, 8, 0, 5, 3, 10))["kind"], "")

    def test_bullish_reading_and_premium(self):
        s = o.summarize("X", [row("CE", 100, 12, 10, 5, 3, 1_000_000), row("PE", 100, 8, 10, 5, 3, 100_000)])
        self.assertEqual(s["reading"], "BULLISH")
        self.assertAlmostEqual(s["ce_cr"], 1.2)
        self.assertAlmostEqual(s["call_share"], 93.8, 1)

    def test_no_volume(self):
        s = o.summarize("X", [row("CE", 100, 12, 10, 5, 0, 0)])
        self.assertIn("No option volume", o.insight(s)[0])

    def test_missing_day_does_not_raise(self):
        from pathlib import Path
        p = o.payload("2000-01-01", None, Path("nonexistent_root"))
        self.assertFalse(p["ok"])


if __name__ == "__main__":
    unittest.main()
