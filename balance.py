"""Баланс портфеля за секторами і добірка кандидатів для власного аналізу.

  python balance.py --email you@example.com NVDA MSFT GOOGL AMZN
  python balance.py --email you@example.com NVDA:5000 MSFT:3000 KO:1000     # із сумами в доларах
  python balance.py --email you@example.com NVDA MSFT --sector "Health Care" --analyze 2

Що робить:
1. Визначає сектор кожної акції (список S&P 500 з Вікіпедії; для решти - Yahoo, якщо є yfinance).
2. Показує частки секторів, концентрацію і секторів, яких у портфелі немає.
3. Для кількох відсутніх секторів перебирає компанії S&P 500 і ставить першими ті,
   що проходять більше порогів якості та мають менше червоних прапорців.

Це скринінг для подальшого вивчення, а не порада купувати. Скрипт не бачить ваших
ETF, облігацій, готівки, податків і цілей, а пороги якості погано підходять банкам,
нерухомості та комунальним компаніям.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

from fetch import http

SECTORS = ["Information Technology", "Health Care", "Financials", "Consumer Discretionary", "Communication Services",
           "Industrials", "Consumer Staples", "Energy", "Utilities", "Real Estate", "Materials"]
UA = {"Information Technology": "Технології", "Health Care": "Охорона здоров'я", "Financials": "Фінанси",
      "Consumer Discretionary": "Споживчі товари вибору", "Communication Services": "Комунікації та медіа",
      "Industrials": "Промисловість", "Consumer Staples": "Товари повсякденного попиту", "Energy": "Енергетика",
      "Utilities": "Комунальні послуги", "Real Estate": "Нерухомість", "Materials": "Матеріали"}
YAHOO = {"Technology": "Information Technology", "Healthcare": "Health Care", "Financial Services": "Financials",
         "Consumer Cyclical": "Consumer Discretionary", "Consumer Defensive": "Consumer Staples",
         "Basic Materials": "Materials"}
POOR_FIT = {"Financials", "Real Estate", "Utilities"}   # пороги якості розраховані на інший тип бізнесу
LIMITS = {"position": 0.25, "sector": 0.40, "min_positions": 5}
TICKER_RE = re.compile(r"^[A-Z][A-Z.\-]{0,5}$")
FACTS_CACHE = Path("data/cache/facts")


def parse_positions(args):
    """['NVDA', 'MSFT'] -> рівні частки; ['NVDA:5000', 'MSFT:3000'] -> частки за сумами."""
    pos = {}
    for a in args:
        t, _, amt = a.upper().partition(":")
        t = t.replace(".", "-")
        if not TICKER_RE.match(t):
            raise ValueError(f"Незрозумілий тикер: {a}")
        if amt:
            try:
                v = float(amt)
            except ValueError:
                raise ValueError(f"Незрозуміла сума: {a}")
            if v <= 0:
                raise ValueError(f"Сума має бути додатною: {a}")
            pos[t] = pos.get(t, 0) + v
        else:
            pos[t] = None
    given = [v for v in pos.values() if v is not None]
    if given and len(given) != len(pos):
        raise ValueError("Вкажіть суми для всіх позицій або для жодної.")
    total = sum(given) if given else len(pos)
    return {t: (v if given else 1) / total for t, v in pos.items()}


class _Table(HTMLParser):
    """Дістає рядки першої таблиці з id='constituents'."""
    def __init__(self):
        super().__init__()
        self.rows, self._row, self._cell, self._in, self._done = [], None, None, False, False

    def handle_starttag(self, tag, attrs):
        if tag == "table" and dict(attrs).get("id") == "constituents" and not self._done:
            self._in = True
        elif self._in and tag == "tr":
            self._row = []
        elif self._in and tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self._in:
            self._in, self._done = False, True
        elif self._in and tag in ("td", "th") and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif self._in and tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_sp500(html):
    """{тикер: (назва, сектор)} з таблиці складу S&P 500."""
    p = _Table()
    p.feed(html)
    out = {}
    for r in p.rows:
        if len(r) >= 3 and r[2] in SECTORS:
            t = r[0].upper().replace(".", "-")
            if TICKER_RE.match(t):
                out[t] = (r[1], r[2])
    return out


def assess(weights, sector_of):
    """Частки секторів, концентрація і відсутні сектори."""
    shares, unknown = {}, []
    for t, w in weights.items():
        s = sector_of.get(t)
        if s is None:
            unknown.append(t)
            continue
        shares[s] = shares.get(s, 0) + w
    notes = []
    big = sorted(((w, t) for t, w in weights.items() if w > LIMITS["position"]), reverse=True)
    for w, t in big:
        notes.append(f"{t} займає {w:.0%} портфеля (орієнтир - до {LIMITS['position']:.0%} на позицію)")
    for s, w in sorted(shares.items(), key=lambda x: -x[1]):
        if w > LIMITS["sector"]:
            notes.append(f"Сектор «{UA[s]}» - {w:.0%} портфеля (орієнтир - до {LIMITS['sector']:.0%})")
    if len(weights) < LIMITS["min_positions"]:
        notes.append(f"Позицій лише {len(weights)}: результат однієї компанії сильно впливає на весь портфель")
    missing = [s for s in SECTORS if s not in shares]
    return {"shares": dict(sorted(shares.items(), key=lambda x: -x[1])), "missing": missing,
            "unknown": unknown, "notes": notes}


def score(facts):
    """Оцінка компанії для скринінгу: пройдені пороги якості мінус підняті прапорці."""
    import flags
    import quality
    q, f = quality.checklist(facts), flags.red_flags(facts)
    return {"passed": q["passed"], "known": q["known"], "raised": f["raised"], "flags_known": f["known"],
            "score": q["passed"] - f["raised"],
            "raised_labels": [r["label"] for r in f["rows"] if r["status"] == "raised"]}


def rank(candidates, top=5, min_known=4):
    """Сортує кандидатів; компанії з малою кількістю даних не потрапляють у добірку."""
    ok = [c for c in candidates if c["known"] >= min_known]
    return sorted(ok, key=lambda c: (-c["score"], -c["passed"], c["raised"], c["ticker"]))[:top]


def load_facts(cik, email, max_age_days=7):
    path = FACTS_CACHE / f"{int(cik)}.json"
    if path.exists() and time.time() - path.stat().st_mtime < max_age_days * 86400:
        return json.loads(path.read_text(encoding="utf-8"))
    time.sleep(0.13)
    raw = http(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json", email)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return json.loads(raw)


def yahoo_sector(ticker):
    try:
        import yfinance as yf
        s = (yf.Ticker(ticker).info or {}).get("sector")
        return YAHOO.get(s, s) if s in YAHOO or s in SECTORS else None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("positions", nargs="+", help="тикери або ТИКЕР:сума")
    ap.add_argument("--email", required=True)
    ap.add_argument("--sectors", type=int, default=3, help="у скількох відсутніх секторах шукати кандидатів")
    ap.add_argument("--sector", action="append", help="шукати в конкретному секторі (англійська назва GICS)")
    ap.add_argument("--top", type=int, default=5, help="скільки кандидатів показати на сектор")
    ap.add_argument("--analyze", type=int, default=0, help="зробити повний розбір для N перших кандидатів загалом")
    a = ap.parse_args(argv)
    try:
        weights = parse_positions(a.positions)
    except ValueError as e:
        raise SystemExit(str(e))

    sp = parse_sp500(http("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", a.email).decode("utf-8", "replace"))
    if len(sp) < 400:
        raise SystemExit("Не вдалося прочитати склад S&P 500 з Вікіпедії: формат сторінки змінився.")
    sector_of = {t: sp[t][1] for t in weights if t in sp}
    for t in weights:
        if t not in sector_of:
            s = yahoo_sector(t)
            if s:
                sector_of[t] = s
    res = assess(weights, sector_of)

    print("\nСектори у вашому портфелі:")
    for s, w in res["shares"].items():
        print(f"  {w:>5.0%}  {UA[s]}")
    if res["unknown"]:
        print("  сектор не визначено:", ", ".join(res["unknown"]))
    for n in res["notes"]:
        print("  !", n)
    print("\nСекторів немає в портфелі:", ", ".join(UA[s] for s in res["missing"]) or "усі представлені")

    # де шукати: вибрані вручну або найбільші за кількістю компаній в індексі серед відсутніх
    size = {s: sum(1 for v in sp.values() if v[1] == s) for s in SECTORS}
    if a.sector:
        bad = [s for s in a.sector if s not in SECTORS]
        if bad:
            raise SystemExit(f"Невідомий сектор: {bad[0]}. Доступні: {', '.join(SECTORS)}")
        targets = a.sector
    else:
        targets = sorted(res["missing"], key=lambda s: -size[s])[:a.sectors]

    table = json.loads(http("https://www.sec.gov/files/company_tickers.json", a.email))
    ciks = {v["ticker"]: v["cik_str"] for v in table.values()}
    picks = {}
    for s in targets:
        names = sorted(t for t, v in sp.items() if v[1] == s and t not in weights and t in ciks)
        print(f"\n{UA[s]}: перевіряю {len(names)} компаній (перший запуск повільний, далі з кешу)…")
        cands = []
        for t in names:
            try:
                cands.append({"ticker": t, "company": sp[t][0], **score(load_facts(ciks[t], a.email))})
            except (Exception, SystemExit):
                continue  # замало даних у звітності або нестандартна структура
        picks[s] = rank(cands, a.top)
        if s in POOR_FIT:
            print("  увага: пороги якості погано підходять цьому сектору, сприймайте список обережно")
        for c in picks[s]:
            fl = f"; прапорці: {', '.join(c['raised_labels'])}" if c["raised_labels"] else ""
            print(f"  {c['ticker']:<6} якість {c['passed']}/{c['known']}, прапорців {c['raised']}/{c['flags_known']}  {c['company']}{fl}")
        if not picks[s]:
            print("  кандидатів із достатніми даними не знайдено")

    out = {"weights": weights, "sectors": res, "candidates": {s: picks[s] for s in picks},
           "note": "Скринінг для подальшого вивчення, а не рекомендація. Не враховує ETF, облігації, готівку й ваші цілі."}
    Path("data").mkdir(exist_ok=True)
    Path("data/balance.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nЗбережено data/balance.json. Це список для власного аналізу, а не порада купувати.")

    best = sorted((c for s in picks for c in picks[s]), key=lambda c: (-c["score"], -c["passed"]))[:a.analyze]
    for c in best:
        print(f"\nРозбір {c['ticker']}…")
        if subprocess.run([sys.executable, "fetch.py", c["ticker"], "--email", a.email]).returncode == 0:
            subprocess.run([sys.executable, "render.py", f"data/{c['ticker'].lower()}.json", "out/"])


if __name__ == "__main__":
    main()
