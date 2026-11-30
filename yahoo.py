"""Додаткові дані з Yahoo Finance через yfinance: прогнози аналітиків,
цільові ціни, угоди інсайдерів, найбільші інституційні власники.

yfinance - неофіційний доступ до Yahoo: він може зламатися або змінити формат.
Тому кожен блок загорнуто окремо: якщо щось не завантажилось, решта працює,
а відповідний слайд просто не з'являється.
"""
from datetime import datetime, timedelta


def _num(x):
    try:
        x = float(x)
        return None if x != x else x  # NaN -> None
    except (TypeError, ValueError):
        return None


def _cell(df, row, col):
    try:
        return _num(df.loc[row, col])
    except Exception:
        return None


def extras(ticker, today=None, _ticker_obj=None, price=None):
    """Повертає словник із доступними блоками; відсутні блоки пропускаються."""
    if _ticker_obj is None:
        import yfinance as yf
        t = yf.Ticker(ticker)
    else:
        t = _ticker_obj
    today = today or datetime.now()
    out, errors = {}, []

    def block(name, fn):
        try:
            val = fn()
            if val:
                out[name] = val
        except Exception as e:  # один зламаний блок не валить решту
            errors.append(f"{name}: {type(e).__name__}: {e}")

    def estimates():
        ee, tr = t.earnings_estimate, t.eps_trend
        res = {
            "eps_this_year": _cell(ee, "0y", "avg"),
            "eps_next_year": _cell(ee, "+1y", "avg"),
            "analysts": _cell(ee, "0y", "numberOfAnalysts"),
            "eps_this_year_90d_ago": _cell(tr, "0y", "90daysAgo"),
            "eps_next_year_90d_ago": _cell(tr, "+1y", "90daysAgo"),
        }
        return res if res["eps_this_year"] else None

    def revenue():
        re_ = t.revenue_estimate
        res = {"next_q": _cell(re_, "0q", "avg"), "next_q_growth": _cell(re_, "0q", "growth"),
               "next_q_low": _cell(re_, "0q", "low"), "next_q_high": _cell(re_, "0q", "high")}
        return res if res["next_q"] else None

    def targets():
        p = t.analyst_price_targets or {}
        res = {k: _num(p.get(k)) for k in ("low", "mean", "high", "current")}
        return res if res["low"] and res["high"] else None

    def insiders():
        df = t.insider_transactions
        if df is None or df.empty:
            return None
        since = today - timedelta(days=180)
        sells = buys = 0.0
        ns = nb = 0
        biggest = []
        for _, r in df.iterrows():
            when = r.get("Start Date")
            if when is None or when.to_pydatetime() < since:
                continue
            text, val = str(r.get("Text", "")), _num(r.get("Value")) or 0.0
            low = text.lower()
            if "sale" in low:
                sells, ns = sells + val, ns + 1
                kind = "продаж"
            elif "purchase" in low or "buy" in low:
                buys, nb = buys + val, nb + 1
                kind = "купівля"
            else:
                continue  # гранти, подарунки, опціони не рахуємо як ринкові угоди
            biggest.append({"name": str(r.get("Insider", "")).title(), "position": str(r.get("Position", "")),
                            "kind": kind, "value": val, "date": when.strftime("%Y-%m-%d")})
        if ns + nb == 0:
            return None
        biggest.sort(key=lambda x: -x["value"])
        return {"days": 180, "sell_value": sells, "buy_value": buys, "sell_count": ns, "buy_count": nb,
                "top": biggest[:3]}

    def holders():
        df = t.institutional_holders
        if df is None or df.empty:
            return None
        rows = []
        for _, r in df.head(5).iterrows():
            rows.append({"name": str(r.get("Holder", "")), "pct": _num(r.get("pctHeld")),
                         "change": _num(r.get("pctChange")),
                         "reported": r["Date Reported"].strftime("%Y-%m-%d") if r.get("Date Reported") is not None else None})
        return rows

    def implied_move():
        """Рух після звіту, закладений в ціни опціонів: вартість пари call+put біля поточної ціни."""
        if not price:
            return None
        dates = (t.calendar or {}).get("Earnings Date") or []
        ahead = sorted(x for x in dates if 0 <= (x - today.date()).days <= 45)
        if not ahead:
            return None
        ed = ahead[0]
        exps = [e for e in t.options if e >= ed.isoformat()]
        if not exps:
            return None
        chain = t.option_chain(exps[0])

        def atm(df):
            row = df.iloc[(df["strike"] - price).abs().argsort().iloc[0]]
            bid, ask, last = _num(row.get("bid")), _num(row.get("ask")), _num(row.get("lastPrice"))
            return (bid + ask) / 2 if bid and ask else last

        c, p = atm(chain.calls), atm(chain.puts)
        if not c or not p:
            return None
        return {"earnings_date": ed.isoformat(), "expiry": exps[0], "pct": (c + p) / price}

    block("estimates", estimates)
    block("implied_move", implied_move)
    block("revenue", revenue)
    block("targets", targets)
    block("insiders", insiders)
    block("holders", holders)
    if errors:
        out["_errors"] = errors
    return out
