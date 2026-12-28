import calendar
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import data_check as dc

NOW = datetime(2026, 12, 29, 11, 0, 30)
CANDLES = lambda symbol, tf: {"ok": True, "candles": [{"t": calendar.timegm(datetime(2026, 12, 29, 10, 55).timetuple())}]}          # noqa: E731


def world(folder, last_minute=59, hour=10, frozen=False, other_price=None):
    """220 stocks in the order book and market watch, fresh tick and futures files."""
    root, day = Path(folder), "2026-12-29"
    symbols = [f"S{i:03d}" for i in range(220)]
    for path, head, column in ((root / "data/order_book" / f"{day}.csv", "time,symbol,ltp", "book"), (root / "data/chart_history" / day / "market_watch_1m.csv", "minute,symbol,ltp", "watch")):
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [head]
        for minute in range(45, last_minute + 1):
            for symbol in symbols:
                price = 100 if frozen else 100 + minute / 100
                if column == "watch" and other_price:
                    price = other_price
                stamp = f"{day}T{hour:02d}:{minute:02d}:00+05:30" if column == "book" else f"{hour:02d}:{minute:02d}"
                rows.append(f"{stamp},{symbol},{price}")
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    ticks = root / "data/ticks" / day
    ticks.mkdir(parents=True, exist_ok=True)
    files = [ticks / f"{s}.csv.gz" for s in symbols] + [root / "data/futures" / f"{day}.csv.gz", root / "data/option_ticks" / day / "1_X.csv.gz", root / "data/signal_snapshots" / f"analysed_{day}.csv"]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        os.utime(path, (NOW.timestamp(), NOW.timestamp()))
    return root


class LiveDataTests(unittest.TestCase):
    def found(self, **kwargs):
        with tempfile.TemporaryDirectory() as folder:
            return " | ".join(dc.live(NOW, world(folder, **kwargs), CANDLES))

    def test_healthy_feeds_report_nothing(self):
        self.assertEqual(self.found(), "")

    def test_a_stopped_feed_frozen_prices_and_disagreeing_feeds_are_found(self):
        self.assertIn("not updated since 10:50", self.found(last_minute=50))
        self.assertIn("prices frozen", self.found(frozen=True))
        self.assertIn("prices disagree", self.found(other_price=130))

    def test_a_message_only_when_something_changes(self):
        sent = []
        send = lambda text: (sent.append(text) or True, "")          # noqa: E731
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(dc, "live", side_effect=[["ticks: x"], ["ticks: x"], []]):
            root = Path(folder)
            results = [dc.run_live(datetime(2026, 12, 29, 11, m), send, root) for m in (0, 6, 12)]
        self.assertEqual(results, [True, False, True])
        self.assertIn("normal again", sent[-1])


if __name__ == "__main__":
    unittest.main()
