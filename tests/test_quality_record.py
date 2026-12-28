import unittest

import quality_record as q


def trade(day, net, six=False, gap=False):
    t = {"entry_time": f"{day}T09:40:00+05:30", "symbol": "A", "option_type": "CE", "net_pnl": net, "dx_check6_block": six, "dx_basis_against": gap}
    t.update(q.tags(t))
    return t


class QualityTests(unittest.TestCase):
    def test_a_quality_trade_must_pass_both_checks(self):
        self.assertFalse(trade("2026-12-29", 1)["dx_quality_block"])
        self.assertTrue(trade("2026-12-29", 1, six=True)["dx_quality_block"])
        self.assertTrue(trade("2026-12-29", 1, gap=True)["dx_quality_block"])
        self.assertIsNone(trade("2026-12-29", 1, gap=None)["dx_quality_block"])

    def test_older_trades_are_not_counted(self):
        text = q.report([trade("2026-12-28", 500), trade("2026-12-29", 100), trade("2026-12-29", -40, gap=True)])
        self.assertIn("| Quality | 1 | 1 | +100 |", text)
        self.assertIn("| All trades with both readings | 2 | 1 | +60 |", text)
        self.assertIn("day 1 of 20", text)

    def test_the_pass_mark_needs_all_three(self):
        self.assertIn("PASSED", q.verdict({"net": 5, "without_best": 1, "trades": 40}, 20))
        self.assertIn("FAILED", q.verdict({"net": 5, "without_best": -1, "trades": 40}, 20))


if __name__ == "__main__":
    unittest.main()
