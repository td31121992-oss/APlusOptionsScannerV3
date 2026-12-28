import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import news_agent as na

TRADE = {"paper_trade_id": "T1", "symbol": "ABC", "option_type": "CE", "entry_time": "2026-12-29T09:45:00+05:30", "net_pnl": 100}


class Client:
    def __init__(self, text='{"decision": "TAKE", "reason": "order win"}', stop="end_turn"):
        self.sent = []
        self.messages = SimpleNamespace(create=self.create)
        self.text, self.stop = text, stop

    def create(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=self.text)],
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0))


class NewsAgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name) / "data" / "news_intelligence"
        folder.mkdir(parents=True)
        rows = [{"symbol": "ABC", "published_at": when, "desc": name, "text": name, "severity": "HIGH", "url": "x.pdf"}
                for name, when in (("before", "2026-12-28T18:00:00+05:30"), ("after", "2026-12-29T10:00:00+05:30"), ("old", "2026-12-01T10:00:00+05:30"))]
        (folder / "announcements.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        self.news = na.News(Path(self.tmp.name))

    def test_only_news_from_before_the_entry_is_sent(self):
        client = Client()
        rows = na.run([TRADE], self.news, na.NewsJudge(client=client), set(), read_pdf=lambda url: "filing body")
        packet = json.loads(client.sent[0]["messages"][0]["content"])
        self.assertEqual([f["type"] for f in packet["filings"]], ["before"])
        self.assertEqual(packet["filings"][0]["filing"], "filing body")
        self.assertNotIn("net_pnl", packet)
        self.assertEqual(rows[0]["decision"], "TAKE")
        self.assertAlmostEqual(rows[0]["usd"], 0.003)

    def test_no_news_costs_nothing_and_a_failed_answer_is_not_kept(self):
        client = Client(stop="max_tokens")
        judge = na.NewsJudge(client=client)
        self.assertEqual(na.run([{**TRADE, "symbol": "XYZ"}], self.news, judge, set(), None)[0]["decision"], "NO_NEWS")
        self.assertEqual(client.sent, [])
        self.assertEqual(na.run([TRADE], self.news, judge, set(), None), [])

    def test_judged_trades_are_not_sent_again_and_the_report_counts_them(self):
        self.assertEqual(na.run([TRADE], self.news, na.NewsJudge(client=Client()), {"T1"}, None), [])
        text = na.report([{"paper_trade_id": "T1", "day": "2026-12-29", "symbol": "ABC", "side": "CE", "decision": "TAKE", "reason": "r"}], [TRADE])
        self.assertIn("| TAKE | 1 | 1 | +100 |", text)
        self.assertIn("day 1 of 20", text)


class PdfReaderTests(unittest.TestCase):
    def test_the_pdf_text_comes_from_the_filing_reader(self):
        from unittest import mock

        import filing_pdf

        with mock.patch.object(filing_pdf, "fetch", return_value=(b"x", "")), mock.patch.object(filing_pdf, "extract_text", return_value="a\n  b"):
            self.assertEqual(na.pdf_text("u"), "a b")


if __name__ == "__main__":
    unittest.main()
