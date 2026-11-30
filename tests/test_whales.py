"""Офлайн-тести радара інсайдерів на синтетичних формах 4."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import whales  # noqa: E402


def form4(ticker="ACME", owner="DOE JOHN", title="Chief Executive Officer", director="0", rows=()):
    tx = "".join(f"""<nonDerivativeTransaction><transactionDate><value>{d}</value></transactionDate>
<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>{sh}</value></transactionShares>
<transactionPricePerShare><value>{px}</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>{ad}</value></transactionAcquiredDisposedCode></transactionAmounts>
</nonDerivativeTransaction>""" for d, code, sh, px, ad in rows)
    return f"""<SEC-DOCUMENT>header<XML><?xml version="1.0"?>
<ownershipDocument><issuer><issuerCik>1</issuerCik><issuerName>Acme Corp</issuerName>
<issuerTradingSymbol>{ticker}</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>{owner}</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>{director}</isDirector><officerTitle>{title}</officerTitle></reportingOwnerRelationship>
</reportingOwner><nonDerivativeTable>{tx}</nonDerivativeTable></ownershipDocument></XML></SEC-DOCUMENT>"""


class WhaleTests(unittest.TestCase):
    def test_only_open_market_purchases_count(self):
        text = form4(rows=[("2026-11-10", "P", "1000", "50", "A"),    # купівля: рахується
                           ("2026-11-10", "S", "500", "50", "D"),     # продаж
                           ("2026-11-10", "A", "9000", "0", "A"),     # грант
                           ("2026-11-10", "M", "100", "10", "A")])    # виконання опціону
        got = whales.parse_form4(text)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["value"], 50_000)
        self.assertEqual(got[0]["insider"], "Doe John")
        self.assertEqual(got[0]["role"], "Chief Executive Officer")

    def test_bad_input_is_ignored(self):
        self.assertEqual(whales.parse_form4("not a filing"), [])
        self.assertEqual(whales.parse_form4(form4(ticker="rm -rf /", rows=[("2026-11-10", "P", "1", "1", "A")])), [])
        self.assertEqual(whales.parse_form4("<ownershipDocument><broken></ownershipDocument>"), [])

    def test_aggregate_ranks_cluster_buys_first(self):
        p = whales.parse_form4(form4("BIG", "ONE BUYER", rows=[("2026-11-10", "P", "100000", "50", "A")]))
        p += whales.parse_form4(form4("CLU", "A PERSON", rows=[("2026-11-11", "P", "2000", "50", "A")]))
        p += whales.parse_form4(form4("CLU", "B PERSON", "", "1", rows=[("2026-11-12", "P", "2000", "50", "A")]))
        p += whales.parse_form4(form4("OLD", rows=[("2026-01-01", "P", "100000", "50", "A")]))   # до періоду
        p += whales.parse_form4(form4("TINY", rows=[("2026-11-12", "P", "10", "50", "A")]))      # замала сума
        rows = whales.aggregate(p, date(2026, 10, 15))
        self.assertEqual([r["ticker"] for r in rows], ["CLU", "BIG"])
        self.assertEqual(rows[0]["buyer_count"], 2)
        self.assertEqual(rows[0]["value"], 200_000)
        self.assertEqual(rows[0]["last"], "2026-11-12")
        self.assertEqual(rows[0]["buyers"][1]["role"], "директор")

    def test_daily_index_urls_deduplicated(self):
        idx = ("Form Type   Company Name   CIK   Date Filed   File Name\n"
               "4           ACME CORP      1     20261113     edgar/data/1/0000000001-26-000001.txt\n"
               "4           DOE JOHN       2     20261113     edgar/data/2/0000000001-26-000001.txt\n"
               "4/A         ACME CORP      1     20261113     edgar/data/1/0000000001-26-000002.txt\n"
               "10-Q        ACME CORP      1     20261113     edgar/data/1/0000000001-26-000003.txt\n")
        urls = list(whales.form4_urls_from_index(idx))
        self.assertEqual(urls, ["https://www.sec.gov/Archives/edgar/data/1/0000000001-26-000001.txt"])


if __name__ == "__main__":
    unittest.main()
