"""Офлайн-тести балансу портфеля і скринінгу кандидатів."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import balance  # noqa: E402
from test_core import make_facts  # noqa: E402

HTML = """<table id="constituents"><tr><th>Symbol</th><th>Security</th><th>GICS Sector</th><th>Sub</th></tr>
<tr><td><a href="#">NVDA</a></td><td><a>Nvidia</a></td><td>Information Technology</td><td>Semis</td></tr>
<tr><td><a href="#">BRK.B</a></td><td>Berkshire Hathaway</td><td>Financials</td><td>Multi</td></tr>
<tr><td>JNJ</td><td>Johnson &amp; Johnson</td><td>Health Care</td><td>Pharma</td></tr>
<tr><td>XXX</td><td>Odd</td><td>Not A Sector</td><td>-</td></tr></table>
<table id="changes"><tr><td>ZZZ</td><td>Other</td><td>Energy</td></tr></table>"""


class BalanceTests(unittest.TestCase):
    def test_equal_weights_and_amounts(self):
        self.assertEqual(balance.parse_positions(["nvda", "MSFT"]), {"NVDA": 0.5, "MSFT": 0.5})
        w = balance.parse_positions(["NVDA:3000", "KO:1000"])
        self.assertAlmostEqual(w["NVDA"], 0.75)
        self.assertEqual(list(balance.parse_positions(["BRK.B"])), ["BRK-B"])

    def test_bad_positions_rejected(self):
        for bad in (["NVDA:5000", "MSFT"], ["NVDA:-1"], ["NVDA:abc"], ["rm -rf"], ["TOOLONGTICKER"]):
            with self.assertRaises(ValueError):
                balance.parse_positions(bad)

    def test_sp500_table_parsed(self):
        sp = balance.parse_sp500(HTML)
        self.assertEqual(sp["NVDA"], ("Nvidia", "Information Technology"))
        self.assertEqual(sp["BRK-B"][1], "Financials")
        self.assertEqual(sp["JNJ"][0], "Johnson & Johnson")
        self.assertNotIn("XXX", sp)
        self.assertNotIn("ZZZ", sp)   # друга таблиця на сторінці не читається

    def test_assess_concentration_and_missing(self):
        w = balance.parse_positions(["NVDA:6000", "MSFT:3000", "JNJ:1000"])
        sec = {"NVDA": "Information Technology", "MSFT": "Information Technology", "JNJ": "Health Care"}
        r = balance.assess(w, sec)
        self.assertAlmostEqual(r["shares"]["Information Technology"], 0.9)
        self.assertNotIn("Information Technology", r["missing"])
        self.assertIn("Energy", r["missing"])
        self.assertEqual(len(r["missing"]), 9)
        text = " ".join(r["notes"])
        self.assertIn("NVDA займає 60%", text)
        self.assertIn("Технології", text)
        self.assertIn("Позицій лише 3", text)

    def test_unknown_sector_is_reported_not_guessed(self):
        r = balance.assess({"AAA": 0.5, "NVDA": 0.5}, {"NVDA": "Information Technology"})
        self.assertEqual(r["unknown"], ["AAA"])
        self.assertAlmostEqual(sum(r["shares"].values()), 0.5)

    def test_score_and_rank(self):
        facts, _ = make_facts()
        s = balance.score(facts)
        self.assertEqual((s["passed"], s["raised"], s["score"]), (6, 3, 3))
        cands = [dict(ticker="A", passed=6, known=6, raised=3, score=3),
                 dict(ticker="B", passed=5, known=6, raised=0, score=5),
                 dict(ticker="C", passed=3, known=3, raised=0, score=3),      # замало даних - не потрапляє
                 dict(ticker="D", passed=4, known=6, raised=1, score=3)]
        self.assertEqual([c["ticker"] for c in balance.rank(cands, top=5)], ["B", "A", "D"])


if __name__ == "__main__":
    unittest.main()
