import unittest

import market_mood as mm


class MorningChecklistTests(unittest.TestCase):
    def test_lines(self):
        lines = mm.morning({"vix": "16.2"}, [{"from_prev_close_pct": 1}, {"from_prev_close_pct": -2}, {"from_prev_close_pct": 3}], "Nasdaq +1.00%")
        self.assertEqual(lines, ["US last close: Nasdaq +1.00%", "India VIX: 16.2 (above 15: wider swings)", "F&O stocks: 2 up / 1 down"])
        self.assertIn("from 09:15", mm.morning(None, [], "x")[1])

    def test_a_failed_download_is_shown_and_the_result_is_kept(self):
        calls = []

        def broken(symbol):
            calls.append(symbol)
            raise OSError("offline")

        mm._US.update(at=0.0, text="")
        first = mm.us_line(broken, now=1000.0)
        self.assertEqual((first, mm.us_line(broken, now=1100.0), len(calls)), ("Nasdaq not available · Dow not available", first, 2))
        mm._US.update(at=0.0, text="")


if __name__ == "__main__":
    unittest.main()
