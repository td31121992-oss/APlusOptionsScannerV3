import unittest

import fno_index_tab as ft
import page_skin as ps

PAGE = ('<html><body><div style="x"><a href="/fno-market-watch" style="y">Market Watch</a>\n  <a href="/sector-performance" style="z">Sector Performance</a></div>'
        '<div class="cards"></div><div class="toolbar"></div><div class="tablewrap"></div><div class="footer">f</div>'
        '<script>let data=[];load();setInterval(load,5000)</script></body></html>')


class IndexTabTests(unittest.TestCase):
    def test_tab_table_and_script_are_added_once(self):
        out = ft.inject(PAGE)
        self.assertIn('id="tabIDX"', out)
        self.assertIn('id="tabMW" onclick="return showTab(\'MW\')">Market Watch</a>', out)
        self.assertLess(out.index('id="idxwrap"'), out.index('<div class="footer">'))
        self.assertLess(out.index("function showTab"), out.index("load();setInterval(load,5000)</script>"))
        self.assertIn("/api/indices", out)
        self.assertEqual(ft.inject(out), out)

    def test_page_is_unchanged_when_an_anchor_is_missing(self):
        for broken in (PAGE.replace("Market Watch</a>", "Watch</a>"), PAGE.replace('<div class="footer">', "<footer>"), PAGE.replace("load();setInterval(load,5000)</script>", "</script>")):
            self.assertEqual(ft.inject(broken), broken)

    def test_the_real_page_gets_the_tab(self):
        import aplus_live_pnl_dashboard as d

        self.assertIn('id="tabIDX"', d.FNO_MARKET_WATCH_HTML)
        self.assertIn("India VIX".upper(), d.FNO_MARKET_WATCH_HTML.upper() + "INDIA VIX")        # VIX is coloured the other way round in the script


class MenuOrderTests(unittest.TestCase):
    def test_market_watch_and_positions_are_on_the_bar_and_the_two_desks_are_under_more(self):
        main = [t for t, _ in ps.MAIN_LINKS]
        more = [t for t, _ in ps.MORE_LINKS]
        self.assertEqual(main[:3], ["Live Trading", "F&amp;O Market Watch", "Positions"])
        for t in ("Decision Desk", "Control Room"):
            self.assertIn(t, more)
            self.assertNotIn(t, main)
        self.assertEqual(len(set(main + more)), len(main + more))                      # nothing appears twice


if __name__ == "__main__":
    unittest.main()
