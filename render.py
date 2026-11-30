"""Генератор слайдів-розбору акції: JSON -> HTML -> PNG (1080x1350).

Запуск:  python render.py data/demo.json out/
Залежності: jinja2, playwright (python -m playwright install chromium)

Усі числа беруться з JSON. Тексти (headline, note) у продакшені пише LLM
і перевіряє людина; скрипт нічого не вигадує сам.
"""
import json
import sys
from pathlib import Path

from jinja2 import Template
from playwright.sync_api import sync_playwright

W, H = 1080, 1350

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;background:#1a1a19;color:#f0efec;
 font-family:Inter,'Helvetica Neue',Arial,'DejaVu Sans',sans-serif;padding:72px 72px 60px;
 display:flex;flex-direction:column}
.kicker{font-size:26px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#c3c2b7}
h1{font-size:72px;line-height:1.08;font-weight:800;margin-top:20px;letter-spacing:-.01em}
h1 small{display:block;font-size:34px;font-weight:600;color:#c3c2b7;margin-bottom:10px;letter-spacing:0}
h2{font-size:58px;line-height:1.1;font-weight:800;margin-top:18px}
.lede{font-size:34px;line-height:1.4;color:#c3c2b7;margin-top:28px}
.body{flex:1;display:flex;flex-direction:column;gap:20px;margin-top:36px}
.card{background:#242423;border:1px solid #33322f;border-radius:24px;padding:36px}
.row{display:flex;gap:22px}.row .card{flex:1}
.big{font-size:76px;font-weight:800;line-height:1}
.big .u{font-size:44px;font-weight:700}
.lbl{font-size:28px;color:#c3c2b7;margin-top:12px;line-height:1.35}
.pill{display:inline-block;font-size:28px;font-weight:700;padding:10px 20px;border-radius:999px;
 background:#33322f;color:#f0efec}
.note{font-size:30px;line-height:1.45;color:#c3c2b7}
.bars{margin-top:26px;display:grid;grid-template-columns:auto 1fr;column-gap:24px;row-gap:14px;align-items:center}
.bars span{font-size:26px;color:#c3c2b7}
.bar{height:58px;border-radius:4px;display:flex;align-items:center;padding-left:20px;
 font-size:30px;font-weight:700;color:#1a1a19}
.bar.ref{background:#8f8e87}.bar.main{background:#3987e5;color:#fff}.bar.warn{background:#c98500}
.bars span{white-space:nowrap}
.bar{white-space:nowrap}
.barrow{display:flex;align-items:center;gap:18px}.barrow b{font-size:30px;font-weight:700;white-space:nowrap}
.tbl{display:grid;grid-template-columns:1fr auto auto;column-gap:36px;row-gap:14px;font-size:27px}
.tbl .th{font-size:22px;color:#c3c2b7;text-transform:uppercase;letter-spacing:.05em}
.tbl .r{text-align:right;font-variant-numeric:tabular-nums}
.qtbl{display:grid;grid-template-columns:auto 1fr auto;column-gap:26px;row-gap:22px;align-items:center;font-size:30px}
.qtbl small{display:block;font-size:22px;color:#c3c2b7;margin-top:2px}
.qm{width:52px;height:52px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:800;
 border:3px solid #8f8e87;color:#f0efec}
.qm.ok{background:#f0efec;color:#1a1a19;border-color:#f0efec}.qm.na{border-style:dashed;color:#8f8e87}
.qm.warn{background:#c98500;border-color:#c98500;color:#1a1a19}
.qtbl.fl{row-gap:16px;font-size:27px}.qtbl.fl small{font-size:20px}.fv{font-size:24px;color:#c3c2b7;max-width:300px}
.qv{font-weight:800;font-size:34px}.r{text-align:right}
.sc{display:flex;justify-content:space-between;align-items:center;gap:30px;padding:28px 36px}
.scn{font-size:34px;font-weight:800}.sc .big{font-size:64px;text-align:right;white-space:nowrap}
.sc .big small{display:block;font-size:24px;font-weight:500;color:#c3c2b7;margin-top:6px}
.stbl{display:grid;grid-template-columns:1fr auto;column-gap:30px;row-gap:26px;align-items:center;font-size:32px}
.foot{display:flex;justify-content:space-between;align-items:flex-end;font-size:22px;color:#8f8e87;
 margin-top:28px;gap:40px}
.foot .d{max-width:760px;line-height:1.35}
.demo{position:absolute;top:28px;right:72px;font-size:20px;color:#8f8e87;letter-spacing:.06em}
svg text{font-family:inherit}
"""

PAGE = Template("""<!doctype html><html lang="uk"><head><meta charset="utf-8">
<style>{{ css }}</style></head><body>
<div class="demo">{{ demo }}</div>
<div class="kicker">{{ kicker }}</div>
{{ content }}
<div class="foot"><div class="d">{{ disclaimer }}</div><div style="white-space:nowrap">{{ brand }} · {{ n }}/{{ total }}</div></div>
</body></html>""")


def fmt(x):
    return f"{x:g}".replace(".", ",") if isinstance(x, float) else str(x)


def price_chart(p):
    s = p["series"]
    w, h, pad = 936, 430, 60
    lo, hi = min(s), max(s)
    xs = [pad + i * (w - 2 * pad) / (len(s) - 1) for i in range(len(s))]
    ys = [70 + (hi - v) / (hi - lo) * (h - 150) for v in s]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    area = f"{xs[0]:.1f},{h-44} {line} {xs[-1]:.1f},{h-44}"
    m = p.get("marker")
    mk = ""
    if m:
        i = m["index"]
        mk = (f'<circle cx="{xs[i]:.1f}" cy="{ys[i]:.1f}" r="9" fill="#c98500" stroke="#1a1a19" stroke-width="3"/>'
              f'<text x="{xs[i]+18:.1f}" y="{ys[i]-22:.1f}" font-size="26" font-weight="700" fill="#f0efec">{m["text"]}</text>')
    return f"""<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}">
<line x1="{pad}" y1="{h-44}" x2="{w-pad}" y2="{h-44}" stroke="#33322f" stroke-width="2"/>
<polygon points="{area}" fill="#3987e5" opacity=".14"/>
<polyline points="{line}" fill="none" stroke="#3987e5" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>
<circle cx="{xs[0]:.1f}" cy="{ys[0]:.1f}" r="9" fill="#3987e5" stroke="#1a1a19" stroke-width="3"/>
<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="11" fill="#3987e5" stroke="#1a1a19" stroke-width="3"/>
<text x="{xs[0]:.1f}" y="{ys[0]-24:.1f}" font-size="38" font-weight="800" fill="#f0efec">${s[0]}</text>
<text x="{xs[0]:.1f}" y="{h-6}" font-size="24" fill="#c3c2b7">{p["start_label"]}</text>
<text x="{xs[-1]:.1f}" y="{ys[-1]-28:.1f}" font-size="46" font-weight="800" fill="#f0efec" text-anchor="end">${s[-1]}</text>
<text x="{xs[-1]:.1f}" y="{h-6}" font-size="24" fill="#c3c2b7" text-anchor="end">{p["end_label"]}</text>
{mk}</svg>"""


def drawdown_chart(items):
    w, h = 936, 520
    worst = min(i["value"] for i in items)
    bw, gap = 220, 90
    x0 = (w - (len(items) * bw + (len(items) - 1) * gap)) / 2
    out = [f'<line x1="0" y1="40" x2="{w}" y2="40" stroke="#33322f" stroke-width="2"/>']
    for k, it in enumerate(items):
        x = x0 + k * (bw + gap)
        bh = max(8, it["value"] / worst * (h - 180)) if worst < 0 else 8
        fill = "#3987e5" if it.get("current") else "#8f8e87"
        out.append(f'<path d="M{x},40 h{bw} v{bh-4} q0,4 -4,4 h-{bw-8} q-4,0 -4,-4 z" fill="{fill}"/>')
        out.append(f'<text x="{x+bw/2}" y="{40+bh+62}" font-size="56" font-weight="800" fill="#f0efec" text-anchor="middle">{it["value"]}%</text>')
        out.append(f'<text x="{x+bw/2}" y="{40+bh+100}" font-size="28" fill="#c3c2b7" text-anchor="middle">{it["label"]}</text>')
    return f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}">{"".join(out)}</svg>'


def scenario_chart(sc):
    """Діапазон low..high з позначкою поточної ціни. Крайні значення - над лінією, поточне - під нею."""
    w, h, pad = 860, 230, 40
    span = sc["high"] - sc["low"]
    xn = pad + min(1, max(0, (sc["now"] - sc["low"]) / span)) * (w - 2 * pad) if span else w / 2
    anchor = "start" if xn < 140 else ("end" if xn > w - 140 else "middle")
    return f"""<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}">
<text x="{pad}" y="26" font-size="24" fill="#c3c2b7">{sc["low_label"]}</text>
<text x="{w-pad}" y="26" font-size="24" fill="#c3c2b7" text-anchor="end">{sc["high_label"]}</text>
<text x="{pad}" y="76" font-size="44" font-weight="800" fill="#f0efec">${sc["low"]}</text>
<text x="{w-pad}" y="76" font-size="44" font-weight="800" fill="#f0efec" text-anchor="end">${sc["high"]}</text>
<line x1="{pad}" y1="112" x2="{w-pad}" y2="112" stroke="#8f8e87" stroke-width="6" stroke-linecap="round"/>
<circle cx="{pad}" cy="112" r="12" fill="#8f8e87"/><circle cx="{w-pad}" cy="112" r="12" fill="#8f8e87"/>
<circle cx="{xn:.1f}" cy="112" r="16" fill="#3987e5" stroke="#242423" stroke-width="4"/>
<text x="{xn:.1f}" y="178" font-size="44" font-weight="800" fill="#f0efec" text-anchor="{anchor}">${sc["now"]}</text>
<text x="{xn:.1f}" y="212" font-size="24" fill="#c3c2b7" text-anchor="{anchor}">зараз</text></svg>"""


def hbar(label, value, unit, vmax, cls, text=None):
    """Горизонтальний стовпчик; якщо він закороткий для підпису, підпис стоїть поруч."""
    pct = max(2, value / vmax * 100) if vmax > 0 else 2
    text = text or f"{fmt(value)} {unit}"
    if pct >= 45:
        return f'<span>{label}</span><div class="bar {cls}" style="width:{pct:.0f}%">{text}</div>'
    return (f'<span>{label}</span><div class="barrow"><div class="bar {cls}" style="width:{pct:.0f}%;padding:0"></div>'
            f'<b>{text}</b></div>')


def build_slides(d):
    """Слайд додається лише тоді, коли для нього є дані."""
    tiles = lambda ts: "".join(f'<div class="card"><div class="big">{t["value"]}</div><div class="lbl">{t["label"]}</div></div>' for t in ts)
    note = lambda t: f'<div class="card"><p class="note">{t}</p></div>' if t else ""
    slides = [
        f'<h1><small>{d["company"]} ({d["ticker"]})</small>{d["headline"]}</h1>'
        f'<div class="body">{price_chart(d["price"])}<p class="lede">{d["lede"]}</p></div>'
    ]

    wi = d.get("whatif")
    if wi:
        usd = lambda v: "$" + f"{v:,}".replace(",", " ")
        vals = [wi["amount"], wi["value"]] + ([wi["bench"]["value"]] if wi.get("bench") else [])
        vmax = max(vals)
        bars = hbar("вкладено", wi["amount"], "", vmax, "ref", usd(wi["amount"]))
        bars += hbar(wi["ticker"] + " зараз", wi["value"], "", vmax, "main", f'{usd(wi["value"])} · {wi["change"]}')
        if wi.get("bench"):
            bars += hbar(wi["bench"]["name"] + " зараз", wi["bench"]["value"], "", vmax, "ref", f'{usd(wi["bench"]["value"])} · {wi["bench"]["change"]}')
        low = wi["low"]
        slides.append(
            f'<h2>{wi["title"]}</h2><div class="body"><div class="card"><div class="lbl" style="margin-top:0">якби вклали {wi["start_date"]}</div>'
            f'<div class="bars">{bars}</div></div>'
            f'<div class="card sc"><div><div class="scn">Найнижча точка на шляху</div>'
            f'<div class="lbl" style="margin-top:6px">{low["date"]}: стільки коштувала б позиція в найгірший день</div></div>'
            f'<div class="big">{usd(low["value"])}<small>{low["change"]}</small></div></div>{note(wi.get("note"))}</div>')

    b = d.get("business")
    if b:
        r = b["revenue"]
        ref = ("прогноз", b["estimate"]) if b.get("estimate") else (("рік тому", r["year_ago"]) if r.get("year_ago") else None)
        bars = ""
        if ref:
            rmax = max(r["value"], ref[1])
            bars = (f'<div class="bars">{hbar(ref[0], ref[1], r["unit"], rmax, "ref")}'
                    f'{hbar("факт" if b.get("estimate") else "зараз", r["value"], r["unit"], rmax, "main")}</div>')
        pill = f'<span class="pill">{r["yoy"]}</span>' if r.get("yoy") else ""
        slides.append(
            f'<h2>{b["title"]}</h2><div class="body"><div class="card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<div><div class="big">{fmt(r["value"])} <span class="u">{r["unit"]}</span></div>'
            f'<div class="lbl">{r["label"]}</div></div>{pill}</div>{bars}</div>'
            f'<div class="row">{tiles(b.get("tiles", []))}</div>{note(b.get("note"))}</div>')

    c = d.get("cash")
    if c:
        cmax = max(c["profit"], c["cash_flow"])
        dso = ""
        if c.get("dso_now") and c.get("dso_before"):
            dmax = max(c["dso_now"], c["dso_before"])
            dso = (f'<div class="lbl" style="margin-top:36px">за скільки днів платять клієнти</div>'
                   f'<div class="bars">{hbar("рік тому", c["dso_before"], "днів", dmax, "ref")}'
                   f'{hbar("зараз", c["dso_now"], "днів", dmax, "warn")}</div>')
        slides.append(
            f'<h2>{c["title"]}</h2><div class="body"><div class="card"><div class="lbl" style="margin-top:0">прибуток за квартал і гроші, що реально прийшли</div>'
            f'<div class="bars">{hbar("прибуток", c["profit"], c["unit"], cmax, "ref")}'
            f'{hbar("гроші", c["cash_flow"], c["unit"], cmax, "warn")}</div>{dso}</div>{note(c.get("note"))}</div>')

    ql = d.get("quality")
    if ql:
        mark = {"pass": ("✓", "ok"), "fail": ("✗", "no"), "nodata": ("–", "na")}
        rows = ""
        for r in ql["rows"]:
            sym, cls = mark[r["status"]]
            rows += (f'<div class="qm {cls}">{sym}</div><div>{r["label"]}<small>поріг: {r["rule"]}</small></div>'
                     f'<div class="r qv">{r["value"]}</div>')
        slides.append(f'<h2>{ql["title"]}</h2><div class="body"><div class="card"><div class="qtbl">{rows}</div></div>{note(ql.get("note"))}</div>')

    fl = d.get("flags")
    if fl:
        mark = {"raised": ("!", "warn"), "clear": ("✓", ""), "nodata": ("–", "na")}
        rows = ""
        for r in fl["rows"]:
            sym, cls = mark[r["status"]]
            rows += (f'<div class="qm {cls}">{sym}</div><div>{r["label"]}<small>{r["hint"]}</small></div>'
                     f'<div class="r fv">{r["value"]}</div>')
        slides.append(f'<h2>{fl["title"]}</h2><div class="body"><div class="card"><div class="qtbl fl">{rows}</div></div>{note(fl.get("note"))}</div>')

    dd = d.get("drawdowns")
    if dd:
        slides.append(
            f'<h2>{dd["title"]}</h2><div class="body"><div class="lbl">падіння акції від піку</div>'
            f'{drawdown_chart(dd["items"])}<p class="note">{dd.get("note", "")}</p></div>')

    v = d.get("valuation")
    if v and v.get("tiles"):
        sc = ""
        if v.get("scenarios"):
            sc = (f'<div class="card"><div class="lbl" style="margin-top:0;margin-bottom:10px">два сценарії на наступний рік</div>'
                  f'{scenario_chart(v["scenarios"])}</div>')
        slides.append(f'<h2>{v["title"]}</h2><div class="body"><div class="row">{tiles(v["tiles"])}</div>{sc}{note(v.get("note"))}</div>')

    sn = d.get("scenarios")
    if sn:
        cards = ""
        for r in sn["rows"]:
            cards += (f'<div class="card sc"><div><div class="scn">{r["name"]}</div><div class="lbl" style="margin-top:6px">{r["assumption"]}</div>'
                      f'<div class="lbl" style="margin-top:6px">ціна через {sn["years"]} років: ${r["terminal"]}</div></div>'
                      f'<div class="big">{r["cagr"]}<small>на рік</small></div></div>')
        draft = '<div class="pill" style="align-self:flex-start">чернетка: припущення за замовчуванням</div>' if sn.get("draft") else ""
        slides.append(f'<h2>{sn["title"]}</h2><div class="body">{draft}<div class="lbl" style="margin-top:0">від поточної ціни ${sn["price"]}, горизонт {sn["years"]} років</div>'
                      f'{cards}{note(sn.get("note"))}</div>')

    an = d.get("analysts")
    if an:
        body = ""
        if an.get("eps"):
            e = an["eps"]
            emax = max(e["now"], e["before"])
            body += (f'<div class="card"><div class="lbl" style="margin-top:0">прогноз прибутку на акцію за цей фінрік</div>'
                     f'<div class="bars">{hbar("90 днів тому", e["before"], "$", emax, "ref")}'
                     f'{hbar("зараз", e["now"], "$", emax, "main")}</div></div>')
        if an.get("implied"):
            i = an["implied"]
            body += (f'<div class="card sc"><div><div class="scn">Очікуваний рух після звіту</div>'
                     f'<div class="lbl" style="margin-top:6px">закладено в ціни опціонів до {i["expiry"]}; звіт {i["earnings"]}</div></div>'
                     f'<div class="big">{i["pct"]}</div></div>')
        if an.get("targets"):
            mean = f', середня — ${an["targets_mean"]}' if an.get("targets_mean") else ""
            body += (f'<div class="card"><div class="lbl" style="margin-top:0;margin-bottom:10px">цільові ціни аналітиків на 12 місяців{mean}</div>'
                     f'{scenario_chart(an["targets"])}</div>')
        slides.append(f'<h2>{an["title"]}</h2><div class="body">{body}{note(an.get("note"))}</div>')

    pl = d.get("players")
    if pl:
        body = ""
        i = pl.get("insiders")
        if i:
            imax = max(i["sell"], i["buy"])
            body += (f'<div class="card"><div class="lbl" style="margin-top:0">ринкові угоди інсайдерів за {i["days"]} днів</div>'
                     f'<div class="bars">{hbar("продажі", i["sell"], i["unit"] + " · угод: " + str(i["sell_count"]), imax, "warn")}'
                     f'{hbar("купівлі", i["buy"], i["unit"] + " · угод: " + str(i["buy_count"]), imax, "main", None if i["buy_count"] else "не було")}</div></div>')
        if pl.get("holders"):
            rows = ""
            for h in pl["holders"]:
                ch = "" if h.get("change") is None else ("0,0%" if abs(h["change"]) < 0.05 else f'{h["change"]:+.1f}%'.replace("-", "−").replace(".", ","))
                share = "" if h.get("pct") is None else f'{h["pct"]:.1f}%'.replace(".", ",")
                rows += f'<div>{h["name"]}</div><div class="r">{share}</div><div class="r">{ch}</div>'
            body += (f'<div class="card"><div class="tbl"><div class="th">найбільші фонди</div><div class="th r">частка</div>'
                     f'<div class="th r">зміна позиції</div>{rows}</div></div>')
        slides.append(f'<h2>{pl["title"]}</h2><div class="body">{body}{note(pl.get("note"))}</div>')

    sm = d.get("summary")
    if sm and sm.get("rows"):
        rows = "".join(f'<div>{a}</div><div class="r qv">{b}</div>' for a, b in sm["rows"])
        slides.append(f'<h2>{sm["title"]}: {d["company"]} ({d["ticker"]})</h2><div class="body"><div class="card"><div class="stbl">{rows}</div></div>{note(sm.get("note"))}</div>')
    return slides


def caption(d):
    """Текст підпису до поста (Telegram, Instagram) з тих самих даних."""
    lines = [f'{d["company"]} ({d["ticker"]}): {d["headline"]}', ""]
    lines += [f"• {a}: {b}" for a, b in d.get("summary", {}).get("rows", [])]
    lines += ["", d["disclaimer"]]
    return "\n".join(lines)


def main(src, out_dir):
    d = json.loads(Path(src).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    slides = build_slides(d)
    demo = "ДЕМО · ВИГАДАНІ ДАНІ" if d.get("_note") else ""
    with sync_playwright() as p:
        br = p.chromium.launch()
        page = br.new_page(viewport={"width": W, "height": H})
        for i, content in enumerate(slides, 1):
            html = PAGE.render(css=CSS, kicker=d["kicker"], content=content, demo=demo,
                               disclaimer=d["disclaimer"], brand=d["brand"], n=i, total=len(slides))
            page.set_content(html)
            # щільний слайд не має виштовхувати підвал за край: зменшуємо вміст, доки не вміститься
            page.evaluate("""() => { const b = document.querySelector('.body'); let z = 1;
                while (document.documentElement.scrollHeight > 1350 && z > 0.6) { z -= 0.03; b.style.zoom = z; } }""")
            page.screenshot(path=str(out / f"{d['ticker'].lower()}_{i:02d}.png"))
        br.close()
    (out / f"{d['ticker'].lower()}_caption.txt").write_text(caption(d), encoding="utf-8")
    print(f"{len(slides)} слайдів -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "out")
