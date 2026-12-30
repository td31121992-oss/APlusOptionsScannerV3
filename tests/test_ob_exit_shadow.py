import unittest
from types import SimpleNamespace
from unittest.mock import patch

import derived_tags
import ob_exit_shadow as ob


def candle(i, o, h, l, c):
    m = 555 + i * 5
    return SimpleNamespace(hm=f"{m // 60:02d}:{m % 60:02d}", open=o, high=h, low=l, close=c)


# flat candles, then one red candle and a strong green break: a bullish block born after a 10:00 entry
FLAT = [candle(i, 100, 101, 99, 100) for i in range(18)]
BREAK = FLAT + [candle(18, 100, 100.5, 99, 99.2), candle(19, 99.2, 108, 99.2, 107)]
PUT = {"entry_time": "2026-12-30T10:00:00+05:30", "option_type": "PE", "entry_price": 100, "quantity": 10, "net_pnl": 0, "gross_pnl": 100, "option_stop": 84}


class ObExitShadowTests(unittest.TestCase):
    def test_put_sold_when_a_green_block_forms_after_entry(self):
        end = ob.opposite_block_end("10:00", False, BREAK)
        self.assertEqual(end, (555 + 19 * 5) * 60 + 300)
        ticks = [(36000, 100, 100), (end, 120, 120), (15 * 3600 + 1800, 90, 90)]
        self.assertEqual(ob.exit_pnl(PUT, ticks, end, ob.SINCE), 20 * 10 - 100)

    def test_no_block_against_a_call_or_before_the_impulse(self):
        self.assertIsNone(ob.opposite_block_end("10:00", True, BREAK))
        self.assertIsNone(ob.opposite_block_end("10:00", False, FLAT))

    def test_not_counted_before_30_december(self):
        self.assertIsNone(ob.tags({**PUT, "entry_time": "2026-12-29T10:00:00"}, [(36000, 1, 1)])["dx_x_oppob"])
        self.assertIn("dx_x_oppob", derived_tags.FORWARD_VARIANTS)

    def test_entry_confirmation_uses_only_candles_completed_before_entry(self):
        with patch.object(ob, "day_candles", lambda day, root=None: {"ABC": BREAK}), patch.object(ob, "previous_day", lambda day, root=None: None):
            call = {"symbol": "ABC", "option_type": "CE", "entry_time": "2026-12-30T11:00:00"}
            self.assertTrue(ob.entry_confirmed(call))
            self.assertFalse(ob.entry_confirmed({**call, "entry_time": "2026-12-30T10:50:00"}))   # the break candle is still forming
            self.assertFalse(ob.entry_confirmed({**call, "option_type": "PE"}))
            self.assertIsNone(ob.entry_confirmed({**call, "entry_time": "2026-12-29T11:00:00"}))


if __name__ == "__main__":
    unittest.main()
