"""Офлайн-тести розрахунків на синтетичній звітності у форматі SEC.

Запуск:  python -m unittest discover -s tests
Мережа не потрібна. Компанія в тестах вигадана: виручка росте на 10% за квартал.
"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fetch, flags, quality, scenarios  # noqa: E402


def make_facts():
    """Два фінроки (з 1 лютого), як у SEC: квартали Q1-Q3 окремо, Q4 лише в річному підсумку."""
    def row(s, e, v):
        r = {"end": str(e), "val": v, "filed": str(e)}
        if s:
            r["start"] = str(s)
        return r

    rev, expected, base = [], {}, 20e9
    quarters = []
    for fy in (2024, 2025):
        fs, cum, start = date(fy, 2, 1), 0, date(fy, 2, 1)
        for i, e in enumerate([date(fy, 4, 30), date(fy, 7, 31), date(fy, 10, 31), date(fy + 1, 1, 31)]):
            v, base = base, base * 1.1
            cum += v
            expected[e] = v
            quarters.append((start, e, fs, cum, i))
            start = e + timedelta(days=1)

    def flow(scale, ytd_only=False):
        """Потік, пропорційний виручці. ytd_only - як у звіті про рух грошей (лише з початку року)."""
        out = []
        for s, e, fs, cum, i in quarters:
            if ytd_only:
                out.append(row(fs, e, cum * scale))
            else:
                if i < 3:
                    out.append(row(s, e, expected[e] * scale))
                if i > 0:
                    out.append(row(fs, e, cum * scale))
        return {"units": {"USD": out}}

    ends = [q[1] for q in quarters]
    inst = lambda v: {"units": {"USD": [row(None, e, v) for e in ends]}}
    gaap = {
        "Revenues": flow(1), "GrossProfit": flow(0.6), "OperatingIncomeLoss": flow(0.35), "NetIncomeLoss": flow(0.3),
        "NetCashProvidedByUsedInOperatingActivities": flow(0.2, True), "PaymentsToAcquireProductiveAssets": flow(0.03, True),
        "DepreciationDepletionAndAmortization": flow(0.02, True), "ShareBasedCompensation": flow(0.08, True),
        "PaymentsForRepurchaseOfCommonStock": flow(0.25, True), "IncomeTaxExpenseBenefit": flow(0.05),
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": flow(0.35),
        "AccountsReceivableNetCurrent": {"units": {"USD": [row(None, e, expected[e] * 0.5) for e in ends]}},
        "StockholdersEquity": inst(60e9), "LongTermDebt": inst(8e9),
        "CashAndCashEquivalentsAtCarryingValue": inst(10e9), "MarketableSecuritiesCurrent": inst(20e9),
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            row(s, e, 2e9 * (1 - 0.004 * n)) for n, (s, e, fs, cum, i) in enumerate(quarters) if i < 3]}},
    }
    facts = {"entityName": "Test Corp", "facts": {"us-gaap": gaap, "dei": {"EntityCommonStockSharesOutstanding": {
        "units": {"shares": [row(None, ends[-1], 2e9)]}}}}}
    return facts, expected


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.facts, self.expected = make_facts()

    def test_quarterly_derives_q4_and_ytd_flows(self):
        rev = fetch.quarterly(fetch.entries(self.facts, fetch.REVENUE))
        ocf = fetch.quarterly(fetch.entries(self.facts, "NetCashProvidedByUsedInOperatingActivities"))
        for end, v in self.expected.items():
            self.assertAlmostEqual(rev[end], v, delta=1)
            self.assertAlmostEqual(ocf[end], v * 0.2, delta=1)

    def test_sixteen_week_fourth_quarter(self):
        """Рітейл із кварталами 12+12+12+16 тижнів: Q4 = рік мінус 36 тижнів."""
        fs = date(2025, 9, 1)
        e1, e2, e3, e4 = (fs + timedelta(days=n) for n in (83, 167, 251, 363))
        rows = [{"start": str(fs), "end": str(e1), "val": 10, "filed": "a"},
                {"start": str(e1 + timedelta(days=1)), "end": str(e2), "val": 11, "filed": "b"},
                {"start": str(fs), "end": str(e2), "val": 21, "filed": "b"},
                {"start": str(e2 + timedelta(days=1)), "end": str(e3), "val": 12, "filed": "c"},
                {"start": str(fs), "end": str(e3), "val": 33, "filed": "c"},
                {"start": str(fs), "end": str(e4), "val": 50, "filed": "d"}]
        q = fetch.quarterly(rows)
        self.assertEqual([q[e] for e in (e1, e2, e3, e4)], [10, 11, 12, 17])

    def test_fundamentals(self):
        f = fetch.fundamentals(self.facts)
        self.assertAlmostEqual(f["revenue"] / f["revenue_year_ago"], 1.1 ** 4, places=6)
        self.assertAlmostEqual(f["gross_margin"], 0.6, places=6)
        self.assertAlmostEqual(f["dso"], 45.5, places=3)

    def test_quality_checklist(self):
        q = quality.checklist(self.facts)
        status = {r["label"]: r["status"] for r in q["rows"]}
        self.assertEqual(q["passed"], 6)
        self.assertEqual(status["Борг / EBITDA"], "pass")
        self.assertEqual(status["Кількість акцій за рік"], "pass")

    def test_missing_data_is_not_failure(self):
        del self.facts["facts"]["us-gaap"]["LongTermDebt"]
        q = quality.checklist(self.facts)
        status = {r["label"]: r["status"] for r in q["rows"]}
        self.assertEqual(status["Борг / EBITDA"], "nodata")
        self.assertEqual(q["known"], 4)  # ROIC теж залежить від боргу

    def test_red_flags(self):
        fl = flags.red_flags(self.facts)
        status = {r["label"]: r["status"] for r in fl["rows"]}
        self.assertEqual(status["Гроші відстають від прибутку"], "raised")      # 0.2 / 0.3 = 67% < 80%
        self.assertEqual(status["Винагорода акціями з'їдає грошовий потік"], "raised")  # 0.08 / 0.17 = 47%
        self.assertEqual(status["Викуп акцій більший за грошовий потік"], "raised")
        self.assertEqual(status["Валова маржа падає"], "clear")
        self.assertEqual(status["Кількість акцій росте"], "clear")

    def test_scenarios_arithmetic(self):
        r = scenarios.calculate({"price": 100, "years": 5, "target_return": 0.15,
                                 "scenarios": [{"name": "base", "metric_per_share": 10, "multiple": 20}]})["scenarios"][0]
        self.assertAlmostEqual(r["price_cagr"], 2 ** 0.2 - 1, places=9)
        self.assertAlmostEqual(r["entry_price_for_target_return"], 200 / 1.15 ** 5, places=6)

    def test_whatif_value_low_point_and_benchmark(self):
        d0 = date(2025, 1, 1)
        prices = [(d0 + timedelta(days=i), 100 + i * 0.1) for i in range(400)]   # 100 -> 139.9
        prices[200] = (prices[200][0], 80.0)                                         # провал у середині
        bench = [(d0 + timedelta(days=i), 50.0) for i in range(400)]                 # індекс без змін
        w = fetch.whatif_block("TEST", prices, 1000, 365, bench)
        start = 100 + 34 * 0.1                                                       # ціна за 365 днів до останньої
        self.assertEqual(w["value"], round(1000 * 139.9 / start))
        self.assertEqual(w["low"]["value"], round(1000 * 80 / start))
        self.assertEqual(w["bench"]["value"], 1000)

    def test_whatif_needs_enough_history(self):
        prices = [(date(2026, 1, 1) + timedelta(days=i), 10.0) for i in range(30)]
        self.assertIsNone(fetch.whatif_block("TEST", prices, 1000, 365))

    def _entry_data(self, draft):
        return {"quality": {"passed": 6, "known": 6, "raw": {"revenue_growth": 0.4, "fcf_growth": 0.3}},
                "flags": {"raised": 1, "raw": {"fcf_ttm": 50e9, "sbc_ttm": 5e9}},
                "drawdowns": {"items": [{"label": "2022", "value": -60}, {"label": "зараз", "value": -30, "current": True}]},
                "scenarios": {"draft": draft, "target": 15, "rows": [{"name": "базовий", "entry": 120}]}}

    def test_entry_checklist(self):
        e = fetch.entry_block(self._entry_data(False), price=100, mcap=1000e9, eps_this=5, eps_next=6)
        status = {r["label"]: r["status"] for r in e["rows"]}
        self.assertEqual(status["Бізнес у порядку"], "met")
        self.assertEqual(status["Ціна впала, а показники ростуть"], "met")
        self.assertEqual(status["Ціна не вища за ціну входу базового сценарію"], "met")   # 100 <= 120
        self.assertEqual(status["P/E виправданий ростом (PEG)"], "met")                    # (100/5)/20 = 1.0
        self.assertEqual(status["Грошовий потік після винагороди акціями"], "met")        # 45/1000 = 4.5%
        self.assertEqual((e["met"], e["known"]), (5, 5))
        self.assertTrue(e["private"])

    def test_entry_with_draft_scenarios_and_expensive_price(self):
        e = fetch.entry_block(self._entry_data(True), price=300, mcap=3000e9, eps_this=5, eps_next=5.5)
        status = {r["label"]: r["status"] for r in e["rows"]}
        self.assertEqual(status["Ціна не вища за ціну входу базового сценарію"], "nodata")  # чернетка не рахується
        self.assertEqual(status["P/E виправданий ростом (PEG)"], "unmet")                    # 60/10 = 6
        self.assertEqual(status["Грошовий потік після винагороди акціями"], "unmet")        # 1.5%
        self.assertEqual(e["known"], 4)

    def test_entry_never_reaches_slides_or_caption(self):
        import render
        d = {"company": "X", "ticker": "X", "headline": "h", "lede": "l", "disclaimer": "d",
             "price": {"series": [2, 1], "start_label": "a", "end_label": "b"},
             "entry": fetch.entry_block(self._entry_data(False), 100, 1000e9, 5, 6),
             "summary": {"title": "Коротко", "rows": [["A", "1"]]}}
        html = " ".join(render.build_slides(d)) + render.caption(d)
        self.assertNotIn("Умови входу", html)
        self.assertNotIn("ціну входу", html)

    def test_yahoo_failure_is_graceful(self):
        import yahoo
        out = yahoo.extras("X", _ticker_obj=object())
        self.assertEqual(set(out), {"_errors"})


if __name__ == "__main__":
    unittest.main()
