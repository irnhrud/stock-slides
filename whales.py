"""Радар купівель інсайдерів: хто з керівників і директорів купував акції своєї компанії за власні гроші.

Джерело - форми 4 у SEC EDGAR: безкоштовно, із затримкою до двох робочих днів.
Рахуються лише ринкові купівлі (код P); гранти, опціони, подарунки й продажі відкинуто.

  python whales.py --email you@example.com                 # за списком watchlist.txt, 30 днів
  python whales.py --email you@example.com --market --days 3   # увесь ринок; повільно, хвилини на кожен день
  python whales.py --email you@example.com --analyze 3     # одразу зробити розбори для трьох перших

Купівля інсайдера - привід подивитися на компанію, а не сигнал купувати.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

from fetch import http

TICKER_RE = re.compile(r"^[A-Z][A-Z.\-]{0,5}$")
CACHE = Path("data/cache/form4")


def _txt(node, path):
    el = node.find(path)
    return el.text.strip() if el is not None and el.text else ""


def parse_form4(text):
    """Повертає ринкові купівлі з однієї форми 4 (повний текст подання або сам XML)."""
    m = re.search(r"<ownershipDocument>.*?</ownershipDocument>", text, re.S)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(0))
    except ET.ParseError:
        return []
    ticker = _txt(doc, "issuer/issuerTradingSymbol").upper()
    if not TICKER_RE.match(ticker):
        return []
    owner = doc.find("reportingOwner")
    name = _txt(owner, "reportingOwnerId/rptOwnerName") if owner is not None else ""
    rel = owner.find("reportingOwnerRelationship") if owner is not None else None
    role = ""
    if rel is not None:
        role = _txt(rel, "officerTitle") or ("директор" if _txt(rel, "isDirector") in ("1", "true") else
                                             "власник 10%+" if _txt(rel, "isTenPercentOwner") in ("1", "true") else "")
    out = []
    for tr in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        if _txt(tr, "transactionCoding/transactionCode") != "P":
            continue
        if _txt(tr, "transactionAmounts/transactionAcquiredDisposedCode/value") != "A":
            continue
        try:
            shares = float(_txt(tr, "transactionAmounts/transactionShares/value"))
            price = float(_txt(tr, "transactionAmounts/transactionPricePerShare/value"))
        except ValueError:
            continue
        if shares <= 0 or price <= 0:
            continue
        out.append({"ticker": ticker, "company": _txt(doc, "issuer/issuerName"), "insider": name.title(), "role": role,
                    "date": _txt(tr, "transactionDate/value"), "shares": shares, "price": price, "value": shares * price})
    return out


def aggregate(purchases, since, min_value=100_000):
    """Зводить купівлі за компаніями: сума, кількість різних покупців, остання дата."""
    by = {}
    for p in purchases:
        if p["date"] < since.isoformat():
            continue
        row = by.setdefault(p["ticker"], {"ticker": p["ticker"], "company": p["company"], "value": 0.0,
                                          "buyers": {}, "last": ""})
        row["value"] += p["value"]
        row["buyers"][p["insider"]] = p["role"]
        row["last"] = max(row["last"], p["date"])
    rows = [dict(r, buyers=[{"name": n, "role": ro} for n, ro in r["buyers"].items()], buyer_count=len(r["buyers"]),
                 value=round(r["value"])) for r in by.values() if r["value"] >= min_value]
    # спершу ті, де купували кілька людей, далі за сумою
    return sorted(rows, key=lambda r: (-r["buyer_count"], -r["value"]))


def _get(url, email):
    """Завантаження з кешем на диску й паузою, щоб не перевищити ліміт SEC (10 запитів/с)."""
    key = CACHE / re.sub(r"[^A-Za-z0-9.]+", "_", url.split("/Archives/")[-1])
    if key.exists():
        return key.read_text(encoding="utf-8", errors="replace")
    time.sleep(0.13)
    text = http(url, email).decode("utf-8", errors="replace")
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(text, encoding="utf-8")
    return text


def form4_urls_for_company(cik, since, email):
    sub = json.loads(http(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", email))
    r = sub["filings"]["recent"]
    for form, acc, filed in zip(r["form"], r["accessionNumber"], r["filingDate"]):
        if form == "4" and filed >= since.isoformat():
            yield f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}.txt"


def form4_urls_from_index(idx_text):
    """Адреси форм 4 з денного індексу EDGAR (кожне подання трапляється двічі - прибираємо дублікати)."""
    seen = set()
    for line in idx_text.splitlines():
        if not line.startswith("4 "):
            continue
        m = re.search(r"(edgar/data/\d+/(\d{10}-\d{2}-\d{6})\.txt)", line)
        if m and m.group(2) not in seen:
            seen.add(m.group(2))
            yield "https://www.sec.gov/Archives/" + m.group(1)


def scan_watchlist(tickers, since, email):
    table = json.loads(http("https://www.sec.gov/files/company_tickers.json", email))
    ciks = {v["ticker"]: v["cik_str"] for v in table.values()}
    found = []
    for t in tickers:
        if t not in ciks:
            print(f"{t}: немає в списку SEC, пропущено")
            continue
        time.sleep(0.13)
        for url in form4_urls_for_company(ciks[t], since, email):
            found += parse_form4(_get(url, email))
    return found


def scan_market(days, email, today=None):
    today, found = today or date.today(), []
    for back in range(days + 1):
        day = today - timedelta(days=back)
        if day.weekday() > 4:
            continue
        q = (day.month - 1) // 3 + 1
        url = f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx"
        try:
            urls = list(form4_urls_from_index(_get(url, email)))
        except Exception as e:  # свято або індекс ще не опубліковано
            print(f"{day}: індексу немає ({type(e).__name__})")
            continue
        print(f"{day}: форм 4 - {len(urls)}, завантажую…")
        for u in urls:
            try:
                found += parse_form4(_get(u, email))
            except Exception:
                continue
    return found


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True, help="контактний email для SEC")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--market", action="store_true", help="сканувати всі форми 4 за останні дні (повільно)")
    ap.add_argument("--watchlist", default="watchlist.txt")
    ap.add_argument("--min-value", type=float, default=100_000, help="мінімальна сума купівель по компанії, $")
    ap.add_argument("--analyze", type=int, default=0, help="зробити розбір для N перших компаній")
    a = ap.parse_args(argv)
    since = date.today() - timedelta(days=a.days)

    if a.market:
        purchases = scan_market(a.days, a.email)
    else:
        wl = Path(a.watchlist)
        if not wl.exists():
            raise SystemExit(f"Немає файлу {wl}: по одному тикеру на рядок.")
        tickers = [x.strip().upper() for x in wl.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
        purchases = scan_watchlist(tickers, since, a.email)

    rows = aggregate(purchases, since, a.min_value)
    out = {"generated": datetime.now().isoformat(timespec="minutes"), "days": a.days,
           "scope": "увесь ринок" if a.market else f"список {a.watchlist}", "rows": rows,
           "note": "Лише ринкові купівлі інсайдерів (форма 4, код P). Не є рекомендацією."}
    Path("data").mkdir(exist_ok=True)
    Path("data/whales.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    if not rows:
        print(f"За {a.days} днів купівель інсайдерів на суму від ${a.min_value:,.0f} не знайдено.")
        return
    print(f"\nКупівлі інсайдерів за {a.days} днів ({out['scope']}):")
    for r in rows[:25]:
        who = ", ".join(f"{b['name']}" + (f" ({b['role']})" if b["role"] else "") for b in r["buyers"][:3])
        print(f"  {r['ticker']:<6} ${r['value']:>12,.0f}  покупців: {r['buyer_count']}  остання: {r['last']}  {who}")
    for r in rows[:a.analyze]:
        print(f"\nРозбір {r['ticker']}…")
        if subprocess.run([sys.executable, "fetch.py", r["ticker"], "--email", a.email]).returncode == 0:
            subprocess.run([sys.executable, "render.py", f"data/{r['ticker'].lower()}.json", "out/"])


if __name__ == "__main__":
    main()
