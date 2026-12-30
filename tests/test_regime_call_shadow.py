import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gate_whatif as g


def row(sym, direction):
    return {"time": "2026-12-31T10:00:00", "symbol": sym, "direction": direction, "status": "PASSED_ALL_GATES"}


class RegimeCallTests(unittest.TestCase):
    def test_records_calls_passed_while_the_market_was_bearish(self):
        rows = [row("UP", "BULLISH"), row("DOWN", "BEARISH"), row("TAKEN", "BULLISH")]
        priced = {"entry": 10.0, "exit": 12.0, "why": "TRAIL", "gross_pct": 20.0, "peak_ltp_pct": 25.0, "net_rs": 500.0}
        with tempfile.TemporaryDirectory() as folder, patch.object(g, "days", lambda r: ["2026-12-30", "2026-12-31"]), patch.object(g, "load", lambda d, r: rows), \
                patch.object(g, "_regime_at", lambda d, t, r: "BEAR"), patch("late_runner._chain", lambda r, d, s: {}), patch.object(g, "outcome", lambda *a: priced), \
                patch("agent_run.load_trades", lambda r: [{"entry_time": "2026-12-31T09:30", "symbol": "TAKEN", "option_type": "CE"}]):
            out = g.regime_call_rows(Path(folder))
            self.assertTrue(Path(folder, "data", "gate_whatif", "regime_call_trades.csv").exists())
        self.assertEqual(out, [["2026-12-31", "dx_x_regime_call", 1, 0.0, 500.0]])


if __name__ == "__main__":
    unittest.main()
