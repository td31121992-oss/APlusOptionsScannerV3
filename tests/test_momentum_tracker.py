import unittest
from datetime import date, datetime, timedelta

import momentum_tracker as mt


def sessions(n, start=date(2026, 1, 5)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


DAYS = sessions(60)


def market(upto):
    """12 stocks; S0 rises fastest, S11 slowest. Open = previous close."""
    data = {}
    for i in range(12):
        step = (12 - i) * 0.002
        close, rows = 100.0, {}
        for d in DAYS[:upto]:
            prev, close = close, close * (1 + step)
            rows[d] = (prev, close)
        data[f"S{i}"] = rows
    return data


def evening(day):
    return datetime.fromisoformat(f"{day}T18:00:00")


class MomentumTrackerTests(unittest.TestCase):
    def test_first_cohort_takes_the_ten_strongest_of_the_past_month(self):
        ledger = mt.update([], market(30), evening(DAYS[29]))
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["signal_date"], DAYS[29])
        self.assertEqual(ledger[0]["picks"], [f"S{i}" for i in range(10)])
        self.assertIsNone(ledger[0]["entry_date"])

    def test_no_new_cohort_once_the_entry_session_has_opened(self):
        during_next_session = datetime.fromisoformat(f"{DAYS[30]}T11:00:00")
        self.assertEqual(mt.update([], market(30), during_next_session), [])

    def test_a_friday_group_can_still_be_recorded_on_the_weekend_or_before_monday_open(self):
        friday = "2026-12-18"
        for when in ("2026-12-19T12:00:00", "2026-12-21T08:30:00"):
            self.assertTrue(mt.entry_not_yet_open(friday, datetime.fromisoformat(when)), when)
        self.assertFalse(mt.entry_not_yet_open(friday, datetime.fromisoformat("2026-12-21T09:20:00")))
        self.assertFalse(mt.entry_not_yet_open(friday, datetime.fromisoformat("2026-12-22T08:00:00")))

    def test_a_new_cohort_every_five_sessions_and_never_twice(self):
        ledger = mt.update([], market(30), evening(DAYS[29]))
        ledger = mt.update(ledger, market(30), evening(DAYS[29]))
        ledger = mt.update(ledger, market(34), evening(DAYS[33]))
        self.assertEqual(len(ledger), 1)
        ledger = mt.update(ledger, market(35), evening(DAYS[34]))
        self.assertEqual([c["signal_date"] for c in ledger], [DAYS[29], DAYS[34]])

    def test_result_is_next_open_to_twentieth_close_after_cost_against_the_average(self):
        ledger = mt.update([], market(30), evening(DAYS[29]))
        ledger = mt.update(ledger, market(55), evening(DAYS[54]))
        c = ledger[0]
        self.assertEqual((c["entry_date"], c["status"], c["last_date"]), (DAYS[30], "CLOSED", DAYS[49]))
        grow = [((1 + (12 - i) * 0.002) ** 20 - 1) * 100 for i in range(12)]
        self.assertAlmostEqual(c["picks_pct"], sum(grow[:10]) / 10 - mt.COST_PCT, places=6)
        self.assertAlmostEqual(c["average_pct"], sum(grow) / 12, places=6)
        self.assertAlmostEqual(c["edge_pct"], c["picks_pct"] - c["average_pct"], places=9)

    def test_a_split_sized_jump_drops_that_stock_from_the_result(self):
        ledger = mt.update([], market(30), evening(DAYS[29]))
        data = market(35)
        o, c = data["S0"][DAYS[32]]
        data["S0"][DAYS[32]] = (o / 5, c / 5)
        ledger = mt.update(ledger, data, evening(DAYS[34]))
        self.assertEqual(ledger[0]["excluded"], ["S0"])


if __name__ == "__main__":
    unittest.main()
