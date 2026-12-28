import calendar
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import data_check as dc


def candle(day_text):
    stamp = calendar.timegm(datetime.fromisoformat(day_text).timetuple())
    return lambda symbol, tf: {"ok": True, "candles": [{"t": stamp}]}


class DataCheckTests(unittest.TestCase):
    def test_the_last_session_skips_weekends_and_waits_for_the_close(self):
        self.assertEqual(dc.last_session(datetime(2026, 12, 29, 9, 0)).isoformat(), "2026-12-28")
        self.assertEqual(dc.last_session(datetime(2026, 12, 29, 18, 30)).isoformat(), "2026-12-29")
        self.assertEqual(dc.last_session(datetime(2026, 12, 28, 9, 0)).isoformat(), "2026-12-24")

    def test_an_old_chart_is_a_problem(self):
        self.assertEqual(dc.chart("2026-12-28", candle("2026-12-28T15:25:00")), [])
        self.assertIn("2026-12-24", dc.chart("2026-12-28", candle("2026-12-24T15:25:00"))[0])

    def test_missing_records_are_listed(self):
        with tempfile.TemporaryDirectory() as folder:
            found = " | ".join(dc.check(datetime(2026, 12, 29, 9, 0), "morning", Path(folder), candle("2026-12-28T15:25:00")))
        for part in ("order book", "futures", "ticks", "watchlist", "momentum", "filings"):
            self.assertIn(part, found)

    def test_a_nearly_full_drive_is_a_problem(self):
        self.assertEqual(dc.disk(Path("."), int(20e9)), [])
        self.assertIn("7.4 GB", dc.disk(Path("."), int(7.4e9))[0])

    def test_one_message_per_slot_and_none_when_all_is_well(self):
        sent = []
        send = lambda text: (sent.append(text) or True, "")          # noqa: E731
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(dc, "check", return_value=["x"]):
            root = Path(folder)
            self.assertTrue(dc.run(datetime(2026, 12, 29, 9, 0), send, root))
            self.assertFalse(dc.run(datetime(2026, 12, 29, 9, 1), send, root))
            self.assertFalse(dc.run(datetime(2026, 12, 29, 14, 0), send, root))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(dc, "check", return_value=[]):
            self.assertFalse(dc.run(datetime(2026, 12, 29, 18, 30), send, Path(folder)))
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
