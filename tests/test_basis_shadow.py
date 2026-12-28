import tempfile
import unittest
from pathlib import Path

import basis_shadow as bs


class BasisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        import gzip
        folder = self.root / "data" / "futures"
        folder.mkdir(parents=True)
        with gzip.open(folder / "2026-12-29.csv.gz", "wt", encoding="utf-8") as handle:
            handle.write("captured_at,symbol,contract,basis_pct\n"
                         "2026-12-29T09:40:02+05:30,A,NEAR,0.30\n2026-12-29T09:50:02+05:30,A,NEAR,0.20\n"
                         "2026-12-29T09:51:02+05:30,A,NEAR,0.90\n2026-12-29T09:50:02+05:30,A,NEXT,5\n")

    def tag(self, side, when="2026-12-29T09:51:20+05:30", symbol="A"):
        return bs.tags({"entry_time": when, "symbol": symbol, "option_type": side}, self.root)

    def test_a_falling_gap_is_against_a_call_and_with_a_put(self):
        self.assertEqual(self.tag("CE"), {"dx_basis_chg10": -0.1, "dx_basis_against": True})
        self.assertFalse(self.tag("PE")["dx_basis_against"])

    def test_no_reading_no_tag(self):
        self.assertIsNone(self.tag("CE", symbol="B")["dx_basis_against"])
        self.assertIsNone(self.tag("CE", when="2026-12-29T09:45:00+05:30")["dx_basis_against"])


if __name__ == "__main__":
    unittest.main()
