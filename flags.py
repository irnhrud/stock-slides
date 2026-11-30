"""Червоні прапорці: вісім правил, що шукають ранні ознаки проблем у звітності.

Пороги нижче - робочі орієнтири, а не стандарт; змінюйте їх під себе.
Піднятий прапорець - привід розібратися, а не висновок. Зниження прогнозу
самою компанією тут не ловиться: його немає у структурованій звітності.
"""
from datetime import timedelta

from fetch import REVENUE, entries, instants, near, quarterly
from quality import _direct_quarters, _ttm

LIMITS = {"gross_margin_pp": -1.0, "op_margin_pp": -2.0, "cash_conversion": 0.8,
          "dso_days": 10, "sbc_to_fcf": 0.30, "share_growth": 0.01}


def _flag(label, raised, value, hint):
    status = "nodata" if raised is None else ("raised" if raised else "clear")
    return {"label": label, "status": status, "value": value if raised is not None else "немає даних", "hint": hint}


def red_flags(facts):
    rev = quarterly(entries(facts, REVENUE))
    ends = sorted(rev)
    end, now = ends[-1], ends[-4:]
    prev = ends[-8:-4] if len(ends) >= 8 else []
    ago = end - timedelta(days=364)

    def q(c):
        return quarterly(entries(facts, c))

    gp, op, ni = q("GrossProfit"), q("OperatingIncomeLoss"), q("NetIncomeLoss")
    ocf = q("NetCashProvidedByUsedInOperatingActivities")
    capex = q(["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"])
    sbc = q(["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"])
    buyback = q(["PaymentsForRepurchaseOfCommonStock", "PaymentsForRepurchaseOfEquity"])
    ar = instants(entries(facts, "AccountsReceivableNetCurrent"))
    fcf = {e: near(ocf, e) - (near(capex, e) or 0) for e in ends if near(ocf, e) is not None}

    def margin(series, when):
        a, r = near(series, when), near(rev, when)
        return a / r if a is not None and r else None

    def delta_pp(series):
        a, b = margin(series, end), margin(series, ago)
        return (a, b, (a - b) * 100) if a is not None and b is not None else None

    def growth(series):
        a, b = _ttm(series, now), _ttm(series, prev) if prev else None
        return a / b - 1 if a is not None and b and b > 0 else None

    L, out = LIMITS, []

    for series, label, lim in ((gp, "Валова маржа падає", L["gross_margin_pp"]), (op, "Операційна маржа падає", L["op_margin_pp"])):
        dm = delta_pp(series)
        out.append(_flag(label, None if dm is None else dm[2] <= lim,
                         f"{dm[1]*100:.0f}% → {dm[0]*100:.0f}%" if dm else "", "квартал проти того самого рік тому"))

    ni_t, ocf_t, fcf_t = _ttm(ni, now), _ttm(ocf, now), _ttm(fcf, now)
    conv = ocf_t / ni_t if ocf_t is not None and ni_t and ni_t > 0 else None
    out.append(_flag("Гроші відстають від прибутку", None if conv is None else conv < L["cash_conversion"],
                     f"потік = {conv*100:.0f}% прибутку" if conv is not None else "", "операційний грошовий потік до чистого прибутку за 12 місяців"))

    dso_n = near(ar, end) / rev[end] * 91 if near(ar, end) else None
    dso_a = near(ar, ago) / near(rev, ago) * 91 if near(ar, ago) and near(rev, ago) else None
    dd = dso_n - dso_a if dso_n is not None and dso_a is not None else None
    out.append(_flag("Клієнти платять повільніше", None if dd is None else dd >= L["dso_days"],
                     f"{dso_a:.0f} → {dso_n:.0f} днів" if dd is not None else "", "строк оплати рахунків, зараз проти року тому"))

    rev_g, fcf_g = growth(rev), growth(fcf)
    both = rev_g is not None and fcf_g is not None
    out.append(_flag("Грошовий потік падає при рості виручки", (fcf_g < 0 < rev_g) if both else None,
                     f"потік {fcf_g*100:+.0f}%, виручка {rev_g*100:+.0f}%".replace("-", "−") if both else "", "вільний грошовий потік за 12 місяців"))

    sbc_t = _ttm(sbc, now)
    if sbc_t is None or fcf_t is None:
        out.append(_flag("Винагорода акціями з'їдає грошовий потік", None, "", "винагорода акціями до вільного грошового потоку"))
    elif fcf_t <= 0:
        out.append(_flag("Винагорода акціями з'їдає грошовий потік", True, "потік від'ємний", "винагорода акціями до вільного грошового потоку"))
    else:
        out.append(_flag("Винагорода акціями з'їдає грошовий потік", sbc_t / fcf_t > L["sbc_to_fcf"],
                         f"{sbc_t / fcf_t * 100:.0f}% потоку", "винагорода акціями до вільного грошового потоку"))

    sh = _direct_quarters(entries(facts, "WeightedAverageNumberOfDilutedSharesOutstanding", unit="shares"))
    sh_end = max(sh) if sh else None
    sh_ago = near(sh, sh_end - timedelta(days=364)) if sh_end else None
    sg = sh[sh_end] / sh_ago - 1 if sh_ago else None
    if sg is not None and not -0.33 < sg < 0.5:
        sg = None  # схоже на спліт
    out.append(_flag("Кількість акцій росте", None if sg is None else sg > L["share_growth"],
                     f"{sg*100:+.1f}% за рік".replace("-", "−").replace(".", ",") if sg is not None else "", "розмиття частки акціонерів"))

    bb_t = _ttm(buyback, now)
    ok = bb_t is not None and fcf_t is not None
    out.append(_flag("Викуп акцій більший за грошовий потік", (bb_t > fcf_t) if ok else None,
                     f"викуп {bb_t/1e9:.1f} млрд $, потік {fcf_t/1e9:.1f} млрд $".replace(".", ",") if ok else "", "викуп понад зароблене фінансується запасами або боргом"))

    raised = sum(f["status"] == "raised" for f in out)
    known = sum(f["status"] != "nodata" for f in out)
    title = "Червоних прапорців немає" if raised == 0 and known else f"Червоні прапорці: {raised} із {known}"
    return {"title": title, "rows": out, "raised": raised, "known": known,
            "raw": {"fcf_ttm": fcf_t, "sbc_ttm": sbc_t},
            "note": "Піднятий прапорець — привід розібратися в причині, а не висновок про компанію. "
                    "Зниження прогнозу самою компанією тут не враховано."}
