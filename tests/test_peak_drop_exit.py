import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import paper_trade_journal as pj

IST = timezone(timedelta(hours=5, minutes=30))
VARS = ("APLUS_PEAK_DROP_MODE", "APLUS_PEAK_DROP_PCT", "APLUS_PEAK_DROP_ACTIVATE")


def _trade():
    return {"paper_trade_id": "PT-20261217-1", "symbol": "TEST", "direction": "BEARISH", "status": "OPEN", "option_security_id": "123", "option_transaction": "BUY",
            "entry_price": 100.0, "quantity": 100, "capital_deployed": 10000.0, "option_stop": 80.0, "option_target1": 120.0, "spread_percent": 1.0,
            "entry_time": "2026-12-17T09:31:00+05:30", "last_option_price": 100.0, "highest_option_price": 100.0, "lowest_option_price": 100.0}


class PeakDropExitTests(unittest.TestCase):
    def setUp(self):
        self._old = {k: os.environ.pop(k, None) for k in VARS}

    def tearDown(self):
        for k, v in self._old.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def run_prices(self, prices):
        with tempfile.TemporaryDirectory() as tmp:
            journal = pj.PaperTradeJournal(state_dir=Path(tmp, "state"), report_dir=Path(tmp, "reports"))
            journal.notifier = type("N", (), {"notify_exit": lambda *a: None, "notify_entry": lambda *a: None})()
            journal.trading_date = "2026-12-17"
            journal.trades = [_trade()]
            for i, p in enumerate(prices):
                journal.update_open_positions(option_quotes={"123": {"last_price": p}}, when=datetime(2026, 12, 17, 9, 32 + i, tzinfo=IST))
            return dict(journal.trades[0])

    def test_default_is_shadow_and_changes_nothing(self):
        self.assertEqual(pj.PaperTradeJournal._peak_drop_mode(), "SHADOW")
        self.assertEqual(pj.PaperTradeJournal._peak_drop_floor(100.0, 150.0), 0.0)
        t = self.run_prices((125.0, 118.0, 100.0))          # +25% then back to cost: no real peak-drop exit
        self.assertNotIn("peak_drop_stop", t)

    def test_floor_when_enforced(self):
        os.environ["APLUS_PEAK_DROP_MODE"] = "ENFORCE"
        f = pj.PaperTradeJournal._peak_drop_floor
        self.assertEqual(f(100.0, 119.9), 0.0)                # not yet up 20%
        self.assertAlmostEqual(f(100.0, 120.0), 110.4)        # 8% under the peak
        self.assertAlmostEqual(f(100.0, 150.0), 138.0)
        self.assertEqual(f(0.0, 150.0), 0.0)

    def test_settings_are_read_and_bad_values_disable_it(self):
        os.environ.update({"APLUS_PEAK_DROP_MODE": "ENFORCE", "APLUS_PEAK_DROP_PCT": "0.10", "APLUS_PEAK_DROP_ACTIVATE": "0.30"})
        self.assertAlmostEqual(pj.PaperTradeJournal._peak_drop_floor(100.0, 140.0), 126.0)
        self.assertEqual(pj.PaperTradeJournal._peak_drop_floor(100.0, 125.0), 0.0)
        os.environ["APLUS_PEAK_DROP_PCT"] = "abc"
        self.assertEqual(pj.PaperTradeJournal._peak_drop_floor(100.0, 140.0), 0.0)
        os.environ["APLUS_PEAK_DROP_PCT"] = "0.9"             # a 90% drop is not a protection rule
        self.assertEqual(pj.PaperTradeJournal._peak_drop_floor(100.0, 140.0), 0.0)

    def test_enforced_rule_exits_the_trade_8_percent_under_the_peak(self):
        os.environ["APLUS_PEAK_DROP_MODE"] = "ENFORCE"
        t = self.run_prices((125.0, 118.0, 114.0))            # peak 125 -> stop 115: 118 stays open, 114 exits
        self.assertEqual(t["status"].upper(), "CLOSED")
        self.assertEqual(t["exit_reason"], "PROFIT_PROTECTION_EXIT")
        self.assertEqual(t["exit_price"], 114.0)
        self.assertEqual(t["peak_drop_stop"], 115.0)

    def test_enforced_rule_leaves_a_runner_alone_and_never_loosens_a_stop(self):
        os.environ["APLUS_PEAK_DROP_MODE"] = "ENFORCE"
        t = self.run_prices((130.0, 140.0, 150.0, 146.0))     # keeps making highs; a 3% dip is inside the 8% room
        self.assertEqual(t["status"].upper(), "OPEN")
        self.assertEqual(t["peak_drop_stop"], 138.0)

    def test_the_shadow_comparison_stays_clean_when_enforced(self):
        os.environ["APLUS_PEAK_DROP_MODE"] = "ENFORCE"
        t = self.run_prices((125.0, 118.0, 114.0))
        self.assertEqual(t["shadow_peak8_a20_exit_price"], 114.0)   # the shadow still records its own exit, so it can be compared with the real one


if __name__ == "__main__":
    unittest.main()


class MorningPeakShadowTests(unittest.TestCase):
    def test_fires_only_before_eleven_and_only_after_twenty_percent(self):
        from datetime import datetime, timedelta, timezone
        ist = timezone(timedelta(hours=5, minutes=30))
        journal = object.__new__(pj.PaperTradeJournal)

        def run(high, price, hour, minute):
            trade = {"entry_time": "2026-12-29T09:30:00+05:30", "quantity": 100}
            journal._record_stop_shadows(trade, 100.0, high, price, datetime(2026, 12, 29, hour, minute, tzinfo=ist))
            return trade.get("shadow_peak8_am_exit_price")

        self.assertEqual(run(130.0, 119.0, 10, 30), 119.0)
        self.assertIsNone(run(130.0, 119.0, 11, 0))         # from 11:00 it holds
        self.assertIsNone(run(119.0, 105.0, 10, 30))        # never up 20%
        self.assertIsNone(run(130.0, 121.0, 10, 30))        # not yet 8% under the best
        self.assertIn("peak8_am", pj.STOP_SHADOW_NAMES)
