"""Чекліст якості бізнесу: шість порогів, пораховані зі звітності SEC.

Пороги - евристики для першого скринінгу, а не вирок: один невиконаний
поріг не робить бізнес поганим, а «немає даних» не дорівнює «не пройдено».
Усі показники - за останні 12 місяців (TTM) проти попередніх 12 місяців.
"""
from fetch import REVENUE, d, durations, entries, instants, near, quarterly

THRESHOLDS = {"revenue": 0.10, "eps": 0.15, "fcf": 0.15, "roic": 0.15, "debt_ebitda": 1.5}


def _ttm(q, ends):
    vals = [near(q, e) for e in ends]
    return None if any(v is None for v in vals) else sum(vals)


def _direct_quarters(rows):
    """Лише прямі 3-місячні значення (для середньозважених акцій віднімання періодів не працює)."""
    return {e: v for (s, e), v in durations(rows).items() if 80 <= (e - s).days <= 100}


def _pct(x):
    return f"{x * 100:+.0f}%".replace("-", "−")


def _row(label, value, text, rule, ok):
    status = "nodata" if value is None else ("pass" if ok else "fail")
    return {"label": label, "value": text if value is not None else "немає даних", "rule": rule, "status": status}


def checklist(facts):
    rev = quarterly(entries(facts, REVENUE))
    ends = sorted(rev)
    now, prev = ends[-4:], ends[-8:-4] if len(ends) >= 8 else []
    end = ends[-1]

    def q(c):
        return quarterly(entries(facts, c))

    def inst(c):
        return near(instants(entries(facts, c)), end)

    def growth(series):
        a, b = _ttm(series, now), _ttm(series, prev) if prev else None
        return (a / b - 1) if a is not None and b and b > 0 else None

    ni, op, ocf = q("NetIncomeLoss"), q("OperatingIncomeLoss"), q("NetCashProvidedByUsedInOperatingActivities")
    capex = q(["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"])
    da = q(["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"])
    fcf = {e: near(ocf, e) - (near(capex, e) or 0) for e in ends if near(ocf, e) is not None}

    # кількість акцій: останній квартал проти того самого рік тому
    sh = _direct_quarters(entries(facts, "WeightedAverageNumberOfDilutedSharesOutstanding", unit="shares"))
    # 4-й фінквартал окремо не звітується, тому беремо останній квартал, для якого значення є
    from datetime import timedelta
    sh_end = max(sh) if sh else None
    sh_now = sh[sh_end] if sh_end else None
    sh_ago = near(sh, sh_end - timedelta(days=364)) if sh_end else None
    sh_g = (sh_now / sh_ago - 1) if sh_now and sh_ago else None
    if sh_g is not None and not -0.33 < sh_g < 0.5:
        sh_g = None  # схоже на спліт акцій - порівняння некоректне

    rev_g, ni_g, fcf_g = growth(rev), growth(ni), growth(fcf)
    eps_g = ((1 + ni_g) / (1 + sh_g) - 1) if ni_g is not None and sh_g is not None else ni_g
    eps_label = "Ріст прибутку на акцію" if sh_g is not None else "Ріст чистого прибутку"

    # борг: загальний показник або сума довгострокової та поточної частин
    debt = inst(["LongTermDebt", "DebtLongtermAndShorttermCombinedAmount"])
    if debt is None:
        parts = [inst("LongTermDebtNoncurrent"), inst(["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"])]
        debt = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
    cash = inst("CashCashEquivalentsAndShortTermInvestments")
    if cash is None:
        c1, c2 = inst("CashAndCashEquivalentsAtCarryingValue"), inst(["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"])
        cash = (c1 + (c2 or 0)) if c1 is not None else None
    equity = inst(["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"])

    op_ttm, da_ttm = _ttm(op, now), _ttm(da, now)
    tax, pretax = _ttm(q("IncomeTaxExpenseBenefit"), now), _ttm(q([
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]), now)
    rate = tax / pretax if tax is not None and pretax and pretax > 0 and 0 <= tax / pretax < 0.5 else 0.21

    roic = None
    if op_ttm is not None and equity is not None and debt is not None and cash is not None:
        invested = equity + debt - cash
        if invested > 0:
            roic = op_ttm * (1 - rate) / invested
    de = None
    if debt is not None and op_ttm is not None and da_ttm is not None and op_ttm + da_ttm > 0:
        de = debt / (op_ttm + da_ttm)

    t = THRESHOLDS
    rows = [
        _row("Ріст виручки", rev_g, _pct(rev_g) if rev_g is not None else "", "понад 10%", rev_g is not None and rev_g > t["revenue"]),
        _row(eps_label, eps_g, _pct(eps_g) if eps_g is not None else "", "понад 15%", eps_g is not None and eps_g > t["eps"]),
        _row("Ріст вільного грошового потоку", fcf_g, _pct(fcf_g) if fcf_g is not None else "", "понад 15%", fcf_g is not None and fcf_g > t["fcf"]),
        _row("ROIC", roic, f"{roic * 100:.0f}%" if roic is not None else "", "понад 15%", roic is not None and roic > t["roic"]),
        _row("Борг / EBITDA", de, f"{de:.1f}".replace(".", ",") if de is not None else "", "до 1,5", de is not None and de <= t["debt_ebitda"]),
        _row("Кількість акцій за рік", sh_g, _pct(sh_g) if sh_g is not None else "", "не росте", sh_g is not None and sh_g <= 0.001),
    ]
    passed = sum(r["status"] == "pass" for r in rows)
    known = sum(r["status"] != "nodata" for r in rows)
    return {"title": f"Якість бізнесу: {passed} із {known} порогів", "rows": rows, "passed": passed, "known": known,
            "raw": {"revenue_growth": rev_g, "eps_growth": eps_g, "fcf_growth": fcf_g, "roic": roic},
            "note": "Показники за останні 12 місяців проти попередніх 12. Пороги — орієнтири для скринінгу, а не оцінка компанії; "
                    "ROIC рахується як операційний прибуток після податку до капіталу з боргом за вирахуванням грошей."}
