import unittest

import candle_story


def candles(closes, volumes):
    return [{"c": c, "v": v} for c, v in zip(closes, volumes)]


class PriceVolumeTests(unittest.TestCase):
    def test_the_four_readings_and_no_reading(self):
        for end, volume, text in ((101, 20, "price up, volume up"), (101, 5, "price up, volume down"), (99, 20, "price down, volume up"), (99, 5, "price down, volume down"), (100, 20, ""), (101, 10, "")):
            self.assertEqual(candle_story.price_volume(candles([100, 100, 100, 100, 100, end], [10, 10, 10, volume, volume, volume])), text)
        self.assertEqual(candle_story.price_volume(candles([1, 2], [1, 1])), "")


if __name__ == "__main__":
    unittest.main()
