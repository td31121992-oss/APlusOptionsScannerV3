from __future__ import annotations

import unittest
from unittest.mock import patch

import stock_analysis_tab


class StockAnalysisIntelligenceIntegrationTests(unittest.TestCase):
    def test_analysis_payload_includes_read_only_explainable_context(self) -> None:
        market = {"symbol": "ABC", "sector": "Banking", "direction": "UP", "from_open_pct": 1.0}
        points = [{"time": "10:00", "ltp": 100.0}, {"time": "10:01", "ltp": 100.2}]
        with (
            patch.object(stock_analysis_tab, "_market_row", return_value=market),
            patch.object(stock_analysis_tab, "_load_points", return_value=points),
            patch.object(stock_analysis_tab, "_latest_candidate", return_value={}),
            patch.object(stock_analysis_tab, "_read_market_watch", return_value={"generated_at": "2026-09-29T10:00:00+05:30"}),
        ):
            payload = stock_analysis_tab.analysis_payload("2026-09-29", "abc")

        self.assertTrue(payload["read_only"])
        self.assertTrue(payload["trading_engine_untouched"])
        self.assertFalse(payload["intelligence"]["causality_claimed"])
        self.assertEqual(payload["symbol"], "ABC")
        titles = {section["title"] for section in payload["intelligence"]["sections"]}
        self.assertTrue({"MARKET CONTEXT", "TECHNICAL CONTEXT", "SECTOR CONTEXT",
                         "OPTIONS INTELLIGENCE", "NEWS / CATALYST", "WHY THIS STOCK IS MOVING",
                         "HOLDING THESIS", "INVALIDATION / RISK"}.issubset(titles))
        self.assertIn('id="intelligence"', stock_analysis_tab.STOCK_ANALYSIS_HTML)

    def test_confirmation_derives_vs_nifty_futures_oi_and_pdh_from_local_files(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "data" / "reports"
            mc_dir = root / "data" / "market_context"
            cache_dir = root / "data" / "cache"
            reports.mkdir(parents=True)
            mc_dir.mkdir(parents=True)
            cache_dir.mkdir(parents=True)

            (mc_dir / "2026-12-28.csv").write_text(
                "time,regime,nifty_pct_open\n2026-12-28T10:00:00+05:30,CHOP,0.25\n",
                encoding="utf-8",
            )
            (cache_dir / "futures_oi_state.json").write_text(
                json.dumps({"day": "2026-12-28", "prev_oi": {"ABC": 1000.0}, "last_oi": {"ABC": 1150.0}}),
                encoding="utf-8",
            )
            (reports / "daily_indicators.json").write_text(
                json.dumps({"symbols": {"ABC": {"pdh": 100.0, "pdl": 95.0}}}),
                encoding="utf-8",
            )
            market = {"symbol": "ABC", "sector": "Banking", "direction": "UP", "ltp": 102.0, "from_open_pct": 1.75}
            points = [{"time": "10:00", "ltp": 101.0}, {"time": "10:01", "ltp": 102.0}]
            with (
                patch.object(stock_analysis_tab, "ROOT", root),
                patch.object(stock_analysis_tab, "REPORTS", reports),
                patch.object(stock_analysis_tab, "_market_row", return_value=market),
                patch.object(stock_analysis_tab, "_load_points", return_value=points),
                patch.object(stock_analysis_tab, "_latest_candidate", return_value={}),
                patch.object(stock_analysis_tab, "_read_market_watch", return_value={"generated_at": "2026-12-28T10:00:00+05:30"}),
                patch.object(stock_analysis_tab, "order_flow_payload", return_value={"ok": False}),
            ):
                payload = stock_analysis_tab.analysis_payload("2026-12-28", "ABC")

        cf = payload["confirmation"]
        self.assertEqual(cf["relative_strength_pct"], 1.5)
        self.assertEqual(cf["futures_oi_pct"], 15.0)
        self.assertTrue(cf["structure_checks"]["previous_day_level"])

    def test_chart_fallback_caches_failures_to_prevent_retry_storm(self) -> None:
        from datetime import date
        from types import SimpleNamespace

        today = date.today().isoformat()
        stock_analysis_tab._CHART_FALLBACK_CACHE.clear()
        calls = []

        class FakeLoader:
            def __init__(self, cfg):
                pass

            def load(self, force_refresh=False):
                return self

            def get(self, symbol):
                return SimpleNamespace(security_id=123, exchange_segment="NSE_EQ")

        def boom(cfg):
            calls.append(1)
            raise RuntimeError("UpstoxLimit")

        with (
            patch("core.instrument_loader.InstrumentLoader", FakeLoader),
            patch("core.market_data.build_client", boom),
        ):
            self.assertEqual(stock_analysis_tab._load_dhan_intraday_points(today, "ABC"), [])
            self.assertEqual(stock_analysis_tab._load_dhan_intraday_points(today, "ABC"), [])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
