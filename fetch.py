"""Збирає реальні дані для слайдів: звітність із SEC EDGAR + ціни -> data/<ticker>.json

Запуск:  python fetch.py NVDA --email you@example.com
Потім:   python render.py data/nvda.json out/

Лише стандартна бібліотека. SEC вимагає контактний email у User-Agent.
Офлайн-режим для тестів: --facts companyfacts.json --prices prices.csv --cik 123

Що скрипт НЕ робить: не бере прогнози аналітиків (їх немає в безкоштовних
джерелах) і не пише висновків. Тексти нейтральні, згенеровані з цифр;
заголовок і примітки варто відредагувати вручну перед публікацією.
"""
import argparse
import csv
import io
import json
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
          "серпня", "вересня", "жовтня", "листопада", "грудня"]
REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]


def http(url, email):
    req = urllib.request.Request(url, headers={"User-Agent": f"stock-slides {email}"})
    return urllib.request.urlopen(req, timeout=40).read()


def d(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def ua_date(x):
    return f"{x.day} {MONTHS[x.month - 1]}"


# ---------- SEC XBRL ----------

def entries(facts, concepts, unit="USD", ns="us-gaap"):
    """Усі записи першого концепту зі списку, який має найсвіжіші дані."""
    best, best_end = [], ""
    for c in concepts if isinstance(concepts, list) else [concepts]:
        rows = facts.get("facts", {}).get(ns, {}).get(c, {}).get("units", {}).get(unit, [])
        if rows:
            last = max(r["end"] for r in rows)
            if last > best_end:
                best, best_end = rows, last
    return best


def durations(rows):
    """{(start, end): val}; за дублікатів лишається найпізніше подане значення."""
    out = {}
    for r in sorted((r for r in rows if "start" in r), key=lambda r: r.get("filed", "")):
        out[(d(r["start"]), d(r["end"]))] = r["val"]
    return out


def quarterly(rows):
    """Дискретні квартальні значення {end: val}.

    Беремо прямі 3-місячні періоди; де їх немає (4-й квартал у 10-K,
    грошовий потік з початку року) - віднімаємо попередній період
    з тим самим початком.
    """
    dur = durations(rows)
    q = {e: v for (s, e), v in dur.items() if 80 <= (e - s).days <= 100}
    for (s, e), v in dur.items():
        if e in q or (e - s).days <= 100:
            continue
        prev = [(e2, v2) for (s2, e2), v2 in dur.items() if s2 == s and 75 <= (e - e2).days <= 125]
        if prev:
            q[e] = v - max(prev)[1]
    return q


def instants(rows):
    out = {}
    for r in sorted((r for r in rows if "start" not in r), key=lambda r: r.get("filed", "")):
        out[d(r["end"])] = r["val"]
    return out


def near(dct, target, tol=12):
    """Значення на дату, найближчу до target (у межах tol днів)."""
    if not dct:
        return None
    k = min(dct, key=lambda x: abs((x - target).days))
    return dct[k] if abs((k - target).days) <= tol else None


def fundamentals(facts):
    rev = quarterly(entries(facts, REVENUE))
    if len(rev) < 5:
        raise SystemExit("Замало квартальних даних про виручку в XBRL")
    end = max(rev)
    ago = end - timedelta(days=364)
    qdays = 91

    def q(concepts):
        return quarterly(entries(facts, concepts))

    gp = q("GrossProfit")
    if not near(gp, end):
        cost = q(["CostOfRevenue", "CostOfGoodsAndServicesSold"])
        if near(cost, end) is not None:
            gp = {end: rev[end] - near(cost, end)}
    op, ni = q("OperatingIncomeLoss"), q("NetIncomeLoss")
    ocf = q("NetCashProvidedByUsedInOperatingActivities")
    capex = q(["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"])
    ar = instants(entries(facts, "AccountsReceivableNetCurrent"))
    shares = instants(entries(facts, "EntityCommonStockSharesOutstanding", unit="shares", ns="dei"))

    last4 = sorted(rev)[-4:]
    r_now, r_ago = rev[end], near(rev, ago)
    res = {
        "quarter_end": end,
        "revenue": r_now,
        "revenue_year_ago": r_ago,
        "gross_margin": near(gp, end) / r_now if near(gp, end) else None,
        "op_margin": near(op, end) / r_now if near(op, end) is not None else None,
        "net_income": near(ni, end),
        "op_cash_flow": near(ocf, end),
        "capex": near(capex, end),
        "dso": near(ar, end) / r_now * qdays if near(ar, end) else None,
        "dso_year_ago": near(ar, ago) / r_ago * qdays if near(ar, ago) and r_ago else None,
        "ttm_revenue": sum(rev[k] for k in last4),
        "ttm_net_income": sum(near(ni, k) or 0 for k in last4) if all(near(ni, k) is not None for k in last4) else None,
        "shares": shares[max(shares)] if shares else None,
    }
    return res


# ---------- Ціни ----------

def prices_yahoo(ticker, email):
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=10y&interval=1d"
    r = json.loads(http(u, email))["chart"]["result"][0]
    closes = r["indicators"]["adjclose"][0]["adjclose"]
    return [(date.fromtimestamp(t), c) for t, c in zip(r["timestamp"], closes) if c]


def prices_csv(text):
    rows = csv.DictReader(io.StringIO(text))
    return [(d(r["Date"]), float(r["Close"])) for r in rows if r.get("Close") not in (None, "", "N/D")]


def prices_stooq(ticker, email):
    return prices_csv(http(f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d", email).decode())


def get_prices(ticker, email):
    errs = []
    for fn in (prices_yahoo, prices_stooq):
        try:
            p = fn(ticker, email)
            if len(p) > 250:
                return sorted(p), fn.__name__.split("_")[1]
        except Exception as e:  # пробуємо наступне джерело
            errs.append(f"{fn.__name__}: {e}")
    raise SystemExit("Не вдалося завантажити ціни:\n" + "\n".join(errs) + "\nПередайте CSV через --prices (колонки Date, Close).")


def drawdown_episodes(prices):
    """Завершені падіння від піку до дна та поточне падіння від останнього піку."""
    eps, peak, peak_i, trough, trough_i = [], prices[0][1], 0, prices[0][1], 0
    for i, (_, c) in enumerate(prices):
        if c >= peak:
            if trough < peak:
                eps.append((trough / peak - 1, prices[trough_i][0]))
            peak, peak_i, trough, trough_i = c, i, c, i
        elif c < trough:
            trough, trough_i = c, i
    current = prices[-1][1] / peak - 1
    return [e for e in sorted(eps)[:2] if e[0] <= -0.15], current, prices[peak_i]


def downsample(vals, n=40):
    if len(vals) <= n:
        return vals
    step = (len(vals) - 1) / (n - 1)
    return [vals[round(i * step)] for i in range(n)]


# ---------- Збірка JSON ----------

def bn(x):
    return round(x / 1e9, 1)


def pct(x):
    return f"{x * 100:+.0f}%".replace("-", "−")


def usd(v):
    """(число, одиниця) для сум у доларах."""
    return (round(v / 1e9, 1), "млрд $") if v >= 1e9 else (round(v / 1e6, 1), "млн $")


def build(ticker, company, f, prices, price_src, brand, eps_this=None, eps_next=None, extra=None):
    extra = extra or {}
    est = extra.get("estimates", {})
    eps_src = "введено вручну" if (eps_this or eps_next) else "Yahoo Finance"
    eps_this = eps_this or est.get("eps_this_year")
    eps_next = eps_next or est.get("eps_next_year")
    last_date, last = prices[-1]
    past, current_dd, (peak_date, peak) = drawdown_episodes(prices)
    # вікно графіка: від останнього піку, якщо він у межах року, інакше 90 днів
    start = peak_date if (last_date - peak_date).days <= 365 and current_dd <= -0.05 else last_date - timedelta(days=90)
    window = [(dt, c) for dt, c in prices if dt >= start]
    chg = window[-1][1] / window[0][1] - 1
    yoy = f["revenue"] / f["revenue_year_ago"] - 1 if f["revenue_year_ago"] else None
    mcap = last * f["shares"] if f["shares"] else None

    tiles_b = []
    if f["gross_margin"] is not None:
        tiles_b.append({"value": f"{f['gross_margin']*100:.0f}%", "label": "валова маржа"})
    if f["op_margin"] is not None:
        m = f["op_margin"] * 100
        tiles_b.append({"value": f"{m:.0f}%", "label": f"операційна маржа: з $100 виручки ${m:.0f} — прибуток"})

    out = {
        "brand": brand, "ticker": ticker, "company": company,
        "kicker": f"Розбір · дані на {ua_date(last_date)}",
        "headline": f"Акція {pct(chg)} з {ua_date(window[0][0])}" + (f", виручка {pct(yoy)} за рік" if yoy is not None else ""),
        "lede": (f"Капіталізація — ${mcap/1e12:.2f} трлн. ".replace(".", ",", 1) if mcap and mcap >= 1e12 else f"Капіталізація — ${mcap/1e9:.0f} млрд. " if mcap else "") + f"Останній звітний квартал закінчився {ua_date(f['quarter_end'])}.",
        "price": {"series": [round(c, 2) if last < 20 else round(c) for _, c in downsample(window)],
                  "start_label": ua_date(window[0][0]), "end_label": "зараз"},
        "business": {
            "title": f"Виручка {pct(yoy)} за рік" if yoy is not None else "Бізнес у цифрах",
            "revenue": {"value": bn(f["revenue"]), "unit": "млрд $", "label": "виручка за квартал",
                        "yoy": f"{pct(yoy)} за рік" if yoy is not None else "",
                        "year_ago": bn(f["revenue_year_ago"]) if f["revenue_year_ago"] else None},
            "tiles": tiles_b,
            "note": "Порівняння з тим самим кварталом рік тому. Прогнозів аналітиків тут немає.",
        },
        "disclaimer": "Не є інвестиційною рекомендацією. Джерела: звітність компанії в SEC EDGAR, біржові ціни.",
        "sources": {"fundamentals": "SEC EDGAR XBRL companyfacts", "prices": price_src,
                    "quarter_end": str(f["quarter_end"]), "price_date": str(last_date)},
    }

    if f["net_income"] is not None and f["op_cash_flow"] is not None:
        # вільний грошовий потік = операційний потік мінус капітальні витрати (якщо вони є у звітності)
        fcf = f["capex"] is not None
        money = f["op_cash_flow"] - (f["capex"] if fcf else 0)
        name = "Вільний грошовий потік" if fcf else "Операційний грошовий потік"
        note = name + (" не менший за" if money >= f["net_income"] else " менший за") + " чистий прибуток за квартал."
        cash = {"title": "Гроші проти прибутку", "profit": bn(f["net_income"]), "cash_flow": bn(money),
                "unit": "млрд $", "note": note}
        if f["dso"] and f["dso_year_ago"]:
            cash["dso_before"], cash["dso_now"] = round(f["dso_year_ago"]), round(f["dso"])
            cash["note"] += f" Клієнти платять у середньому за {round(f['dso'])} днів, рік тому — за {round(f['dso_year_ago'])}."
        out["cash"] = cash

    items = [{"label": str(dt.year), "value": round(v * 100)} for v, dt in sorted(past, key=lambda x: x[1])]
    items.append({"label": "зараз", "value": round(current_dd * 100), "current": True})
    out["drawdowns"] = {"title": "Падіння від піку: тоді і зараз", "items": items,
                        "note": f"Найглибші завершені падіння за період даних і поточне — від піку {ua_date(peak_date)} {peak_date.year} року."}

    tiles_v = []
    if mcap and f["ttm_net_income"] and f["ttm_net_income"] > 0:
        tiles_v.append({"value": f"{mcap / f['ttm_net_income']:.1f}".replace(".", ","), "label": "P/E на прибуток останніх 12 місяців"})
    # P/E на майбутній прибуток рахується лише з прогнозів EPS, введених вручну
    for eps, label in ((eps_this, "P/E на прогноз прибутку цього фінроку"), (eps_next, "P/E на прогноз прибутку наступного фінроку")):
        if eps and eps > 0:
            tiles_v.append({"value": f"{last / eps:.1f}".replace(".", ","), "label": label})
    if mcap and len(tiles_v) < 2:
        tiles_v.append({"value": f"{mcap / f['ttm_revenue']:.1f}".replace(".", ","), "label": "P/S: капіталізація до виручки за 12 місяців"})
    tiles_v = tiles_v[-2:] if eps_this and eps_next else tiles_v[:2]
    out["valuation"] = {"title": "Що закладено в ціну", "tiles": tiles_v,
                        "note": "Мультиплікатори пораховано з останньої ціни та звітності за чотири квартали. Це не прогноз і не рекомендація."}
    if eps_this or eps_next:
        out["valuation"]["note"] = (f"P/E на прогноз рахується з консенсус-прогнозу EPS ({eps_src}). "
                                    "Прогнози аналітиків регулярно переглядаються. Це не рекомендація.")

    # --- прогнози аналітиків (Yahoo Finance) ---
    tg, rv = extra.get("targets"), extra.get("revenue")
    im = extra.get("implied_move")
    if est.get("eps_this_year") or tg or im:
        an = {"title": "Що чекають аналітики"}
        if im:
            an["implied"] = {"pct": f"±{im['pct'] * 100:.0f}%", "earnings": ua_date(d(im["earnings_date"])),
                             "expiry": ua_date(d(im["expiry"]))}
        now, old = est.get("eps_this_year"), est.get("eps_this_year_90d_ago")
        if now and old:
            ch = now / old - 1
            an["title"] = f"Прогноз прибутку {pct(ch)} за 90 днів" if abs(ch) >= 0.005 else "Прогноз прибутку не змінився за 90 днів"
            an["eps"] = {"now": round(now, 2), "before": round(old, 2)}
        if tg:
            an["targets"] = {"low": round(tg["low"]), "now": round(last), "high": round(tg["high"]),
                             "low_label": "найнижча ціль", "high_label": "найвища ціль"}
            if tg.get("mean"):
                an["targets_mean"] = round(tg["mean"])
        parts = []
        if rv and rv.get("next_q"):
            g = f" ({pct(rv['next_q_growth'])} за рік)" if rv.get("next_q_growth") is not None else ""
            parts.append(f"Очікувана виручка поточного кварталу — ${bn(rv['next_q']):g} млрд{g}.".replace(".", ",", 1) if bn(rv['next_q']) % 1 else f"Очікувана виручка поточного кварталу — ${bn(rv['next_q']):g} млрд{g}.")
        n = est.get("analysts")
        parts.append(("Це консенсус " + (f"{int(n)} аналітиків" if n else "аналітиків") + " за даними Yahoo Finance, а не прогноз автора."))
        an["note"] = " ".join(parts)
        out["analysts"] = an

    # --- інсайдери та фонди (Yahoo Finance) ---
    ins, hold = extra.get("insiders"), extra.get("holders")
    if ins or hold:
        pl = {"title": "Що робили інсайдери й фонди"}
        if ins:
            sv, su = usd(ins["sell_value"])
            bv = round(ins["buy_value"] / (1e9 if su.startswith("млрд") else 1e6), 1)
            pl["insiders"] = {"days": ins["days"], "unit": su, "sell": sv, "buy": bv,
                              "sell_count": ins["sell_count"], "buy_count": ins["buy_count"]}
        if hold:
            pl["holders"] = [{"name": h["name"], "pct": round(h["pct"] * 100, 1) if h.get("pct") is not None else None,
                              "change": round(h["change"] * 100, 1) if h.get("change") is not None else None} for h in hold]
        pl["note"] = ("Угоди інсайдерів стають відомі за кілька днів, портфелі фондів — раз на квартал із затримкою. "
                      "Планові продажі керівників тут не відокремлено від позапланових.")
        out["players"] = pl
        out["sources"]["extras"] = "Yahoo Finance (yfinance)"
    if extra:
        out["disclaimer"] = "Не є інвестиційною рекомендацією. Джерела: SEC EDGAR, біржові ціни, Yahoo Finance."
    return out


SCEN_NAMES = {"bear": "песимістичний", "base": "базовий", "bull": "оптимістичний"}


def scenario_block(path, price, eps_base, eps_source):
    """Сценарії дохідності з файлу припущень; якщо файлу немає - створює чернетку.

    Припущення (ріст EPS і P/E на виході) - це судження автора, а не дані.
    Скрипт лише рахує арифметику: кінцева ціна = EPS через N років x P/E.
    """
    import scenarios as sc
    if path.exists():
        a = json.loads(path.read_text(encoding="utf-8"))
        # доки файл - чернетка, стартовий EPS оновлюється до найкращого доступного джерела
        if a.get("draft") and (abs(a.get("eps_base", 0) - eps_base) > 0.005 or a.get("eps_base_source") != eps_source):
            a["eps_base"], a["eps_base_source"] = round(eps_base, 2), eps_source
            path.write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        a = {"draft": True, "years": 5, "target_return": 0.15, "eps_base": round(eps_base, 2), "eps_base_source": eps_source,
             "scenarios": [{"name": "bear", "eps_growth": 0.0, "multiple": 15},
                           {"name": "base", "eps_growth": 0.10, "multiple": 20},
                           {"name": "bull", "eps_growth": 0.20, "multiple": 25}]}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Створено чернетку припущень {path}: відредагуйте ріст EPS і P/E та поставте \"draft\": false.")
    years = a["years"]
    res = sc.calculate({"price": price, "years": years, "target_return": a["target_return"],
                        "scenarios": [{"name": x["name"], "metric_per_share": a["eps_base"] * (1 + x["eps_growth"]) ** years,
                                       "multiple": x["multiple"]} for x in a["scenarios"]]})
    rows = []
    for x, r in zip(a["scenarios"], res["scenarios"]):
        rows.append({"name": SCEN_NAMES.get(x["name"], x["name"]),
                     "assumption": (f"EPS {pct(x['eps_growth'])} на рік" if x["eps_growth"] else "EPS без росту") + f", P/E {x['multiple']:g} на виході",
                     "terminal": round(r["terminal_price"]), "cagr": pct(r["price_cagr"]),
                     "entry": round(r["entry_price_for_target_return"])})
    base = next((r for x, r in zip(a["scenarios"], rows) if x["name"] == "base"), rows[len(rows) // 2])
    return {"title": f"Базовий сценарій: {base['cagr']} на рік", "years": years, "price": round(price),
            "target": round(a["target_return"] * 100), "draft": bool(a.get("draft")), "rows": rows,
            "note": (f"Стартовий EPS ${a['eps_base']:g}".replace(".", ",") + f" ({a.get('eps_base_source', 'задано вручну')}). "
                     "Це арифметика з припущень автора без дивідендів, податків і комісій — не прогноз і не рекомендація.")}


def money_ua(v):
    return f"{v:,.0f}".replace(",", " ")


def whatif_block(ticker, prices, amount, days, bench=None):
    """«Якби вклали»: скільки було б зараз із суми, вкладеної N днів тому.

    Погляд назад, а не прогноз. Показує також найнижчу точку на шляху
    і те саме для індексу, щоб результат не виглядав кращим, ніж був.
    """
    def run(series):
        last_date = series[-1][0]
        target = last_date - timedelta(days=days)
        past = [i for i, (dt, _) in enumerate(series) if dt <= target]
        if not past:
            return None
        window = series[past[-1]:]
        p0 = window[0][1]
        low_dt, low_p = min(window, key=lambda x: x[1])
        return {"start": window[0][0], "value": amount * window[-1][1] / p0, "low": amount * low_p / p0, "low_date": low_dt}

    r = run(prices)
    if r is None:
        return None
    period = "рік тому" if days == 365 else f"{days} днів тому"
    out = {"title": f"${money_ua(amount)} {period} — це ${money_ua(r['value'])} зараз", "ticker": ticker,
           "amount": round(amount), "value": round(r["value"]), "change": pct(r["value"] / amount - 1),
           "start_date": ua_date(r["start"]) + f" {r['start'].year}",
           "low": {"value": round(r["low"]), "date": ua_date(r["low_date"]), "change": pct(r["low"] / amount - 1)},
           "note": "Це погляд назад: минула дохідність не обіцяє майбутньої. Без податків, комісій і зміни курсу валют."}
    b = run(bench) if bench else None
    if b:
        out["bench"] = {"name": "S&P 500", "value": round(b["value"]), "change": pct(b["value"] / amount - 1)}
    return out


ENTRY = {"drawdown": -0.20, "peg": 1.5, "fcf_yield": 0.03, "max_flags": 1, "quality_slack": 1}


def entry_block(data, price, mcap, eps_this, eps_next):
    """Особистий чекліст умов входу. НЕ потрапляє на слайди, у підпис і в публікацію.

    Це перевірка правил власної методики на поточних цифрах, а не прогноз ціни:
    виконані умови не означають, що акція не впаде далі.
    """
    q, fl, sn = data.get("quality"), data.get("flags"), data.get("scenarios")
    rows = []

    def add(label, ok, value, why=""):
        rows.append({"label": label, "status": "nodata" if ok is None else ("met" if ok else "unmet"),
                     "value": value if ok is not None else (why or "немає даних")})

    if q and fl:
        ok = q["passed"] >= q["known"] - ENTRY["quality_slack"] and fl["raised"] <= ENTRY["max_flags"] and q["known"] >= 4
        add("Бізнес у порядку", ok, f"якість {q['passed']}/{q['known']}, прапорців {fl['raised']}")
    else:
        add("Бізнес у порядку", None, "")

    dd = next((i["value"] / 100 for i in data.get("drawdowns", {}).get("items", []) if i.get("current")), None)
    raw = (q or {}).get("raw", {})
    rg, fg = raw.get("revenue_growth"), raw.get("fcf_growth")
    if dd is None or rg is None or fg is None:
        add("Ціна впала, а показники ростуть", None, "")
    else:
        add("Ціна впала, а показники ростуть", dd <= ENTRY["drawdown"] and rg > 0 and fg > 0,
            f"ціна {pct(dd)} від піку, виручка {pct(rg)}, грошовий потік {pct(fg)}")

    base = next((r for r in (sn or {}).get("rows", []) if r["name"] == "базовий"), None)
    if not sn or not base:
        add("Ціна не вища за ціну входу базового сценарію", None, "")
    elif sn.get("draft"):
        add("Ціна не вища за ціну входу базового сценарію", None, "", "спершу підтвердьте припущення сценаріїв")
    else:
        add("Ціна не вища за ціну входу базового сценарію", price <= base["entry"],
            f"ціна ${price:.0f}, вхід під {sn['target']}% річних — до ${base['entry']}")

    g = (eps_next / eps_this - 1) if eps_this and eps_next and eps_this > 0 else None
    if g is None or g <= 0:
        add("P/E виправданий ростом (PEG)", None, "")
    else:
        peg = (price / eps_this) / (g * 100)
        add("P/E виправданий ростом (PEG)", peg <= ENTRY["peg"], f"PEG {peg:.1f}".replace(".", ",") + f" (поріг до {ENTRY['peg']:g})".replace(".", ","))

    fr = (fl or {}).get("raw", {})
    if mcap and fr.get("fcf_ttm") is not None and fr.get("sbc_ttm") is not None:
        y = (fr["fcf_ttm"] - fr["sbc_ttm"]) / mcap
        add("Грошовий потік після винагороди акціями", y >= ENTRY["fcf_yield"],
            f"{y * 100:.1f}% від капіталізації".replace(".", ",") + f" (поріг від {ENTRY['fcf_yield'] * 100:g}%)")
    else:
        add("Грошовий потік після винагороди акціями", None, "")

    met = sum(r["status"] == "met" for r in rows)
    known = sum(r["status"] != "nodata" for r in rows)
    return {"title": f"Умови входу: {met} із {known}", "rows": rows, "met": met, "known": known, "private": True,
            "note": "Чекліст власної методики на поточних цифрах. Не прогноз і не рекомендація; не публікується."}


def summary_block(data):
    """Підсумковий слайд і підпис до поста: лише те, що вже пораховано вище.

    Сценарії з чернетковими припущеннями сюди не потрапляють.
    """
    rows = []
    q, fl, v, sn, an = (data.get(k) for k in ("quality", "flags", "valuation", "scenarios", "analysts"))
    yoy = data.get("business", {}).get("revenue", {}).get("yoy")
    if yoy:
        rows.append(["Виручка за квартал", yoy])
    if q and q["known"]:
        rows.append(["Якість бізнесу", f"{q['passed']} із {q['known']} порогів"])
    if fl and fl["known"]:
        rows.append(["Червоні прапорці", f"{fl['raised']} із {fl['known']}"])
    if v and v.get("tiles"):
        t = v["tiles"][0]
        rows.append([t["label"].split(":")[0], t["value"]])
    if an and an.get("implied"):
        rows.append(["Очікуваний рух після звіту", an["implied"]["pct"]])
    if sn and not sn.get("draft"):
        base = next((r for r in sn["rows"] if r["name"] == "базовий"), None)
        if base:
            rows.append([f"Базовий сценарій на {sn['years']} років", f"{base['cagr']} на рік"])
    return {"title": "Коротко", "rows": rows,
            "note": "Зведення показників із попередніх слайдів. Це аналітика, а не порада купувати чи продавати."}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--email", default="", help="контактний email для SEC (обов'язково для завантаження)")
    ap.add_argument("--brand", default="your-brand")
    ap.add_argument("--facts", help="локальний companyfacts.json (офлайн)")
    ap.add_argument("--prices", help="локальний CSV із колонками Date, Close")
    ap.add_argument("--eps-this-year", type=float, help="прогноз EPS на поточний фінрік (вводиться вручну)")
    ap.add_argument("--eps-next-year", type=float, help="прогноз EPS на наступний фінрік (вводиться вручну)")
    ap.add_argument("--amount", type=float, help="сума для слайда «якби вклали», у доларах")
    ap.add_argument("--days", type=int, default=365, help="скільки днів тому вкладено (типово 365)")
    ap.add_argument("--benchmark-prices", help="CSV із цінами індексу для порівняння (офлайн)")
    ap.add_argument("--no-yahoo", action="store_true", help="не брати прогнози, інсайдерів і фонди з Yahoo")
    ap.add_argument("--out", default="data")
    a = ap.parse_args(argv)
    ticker = a.ticker.upper()

    if a.facts:
        facts = json.loads(Path(a.facts).read_text(encoding="utf-8"))
    else:
        if "@" not in a.email:
            raise SystemExit("Вкажіть --email: SEC вимагає контакт у запитах")
        tickers = json.loads(http("https://www.sec.gov/files/company_tickers.json", a.email))
        cik = next((v["cik_str"] for v in tickers.values() if v["ticker"] == ticker), None)
        if cik is None:
            raise SystemExit(f"Тикер {ticker} не знайдено в SEC")
        facts = json.loads(http(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json", a.email))

    if a.prices:
        prices, src = sorted(prices_csv(Path(a.prices).read_text(encoding="utf-8"))), "csv"
    else:
        prices, src = get_prices(ticker, a.email)

    extra = {}
    if not a.no_yahoo and not a.facts:
        try:
            import yahoo
            extra = yahoo.extras(ticker, price=prices[-1][1])
            for e in extra.pop("_errors", []):
                print("Yahoo, пропущено блок:", e)
        except ImportError:
            print("yfinance не встановлено (pip install yfinance) - слайди з прогнозами й інсайдерами пропущено.")
        except Exception as e:
            print("Yahoo недоступний:", e)

    fund = fundamentals(facts)
    data = build(ticker, facts.get("entityName", ticker), fund, prices, src, a.brand,
                 a.eps_this_year, a.eps_next_year, extra)

    try:
        import quality
        data["quality"] = quality.checklist(facts)
    except Exception as e:
        print("Чекліст якості пропущено:", e)
    try:
        import flags
        data["flags"] = flags.red_flags(facts)
    except Exception as e:
        print("Червоні прапорці пропущено:", e)

    est = extra.get("estimates", {})
    eps_base, eps_source = a.eps_this_year, "прогноз на цей фінрік, введено вручну"
    if not eps_base and est.get("eps_this_year"):
        eps_base, eps_source = est["eps_this_year"], "консенсус на цей фінрік, Yahoo Finance"
    if not eps_base and fund["ttm_net_income"] and fund["shares"] and fund["ttm_net_income"] > 0:
        eps_base, eps_source = fund["ttm_net_income"] / fund["shares"], "прибуток на акцію за останні 12 місяців"
    if eps_base:
        try:
            data["scenarios"] = scenario_block(Path(a.out) / f"{ticker.lower()}.assumptions.json", prices[-1][1], eps_base, eps_source)
        except Exception as e:
            print("Сценарії пропущено:", e)
    else:
        print("Сценарії пропущено: немає додатного EPS для старту (P/E-модель не підходить).")
    if a.amount and a.amount > 0:
        bench = None
        try:
            if a.benchmark_prices:
                bench = sorted(prices_csv(Path(a.benchmark_prices).read_text(encoding="utf-8")))
            elif not a.prices:
                bench = get_prices("SPY", a.email)[0]
        except (Exception, SystemExit) as e:
            print("Порівняння з S&P 500 пропущено:", str(e).splitlines()[0])
        wi = whatif_block(ticker, prices, a.amount, a.days, bench)
        if wi:
            data["whatif"] = wi
        else:
            print(f"Слайд «якби вклали» пропущено: історія цін коротша за {a.days} днів.")

    last_price = prices[-1][1]
    data["entry"] = entry_block(data, last_price, last_price * fund["shares"] if fund["shares"] else None,
                                a.eps_this_year or est.get("eps_this_year"), a.eps_next_year or est.get("eps_next_year"))
    print(f"\n{data['entry']['title']} (особистий чекліст, не публікується)")
    for r in data["entry"]["rows"]:
        print(f"  {'✓' if r['status'] == 'met' else '✗' if r['status'] == 'unmet' else '–'} {r['label']}: {r['value']}")

    data["summary"] = summary_block(data)
    path = Path(a.out) / f"{ticker.lower()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Збережено {path}. Перевірте цифри з останнім 10-Q перед публікацією.")


if __name__ == "__main__":
    main()
