"""Димовий тест на реальних даних: проганяє кілька різних компаній і пише звіт.

  python smoke.py --email you@example.com
  python smoke.py --email you@example.com AAPL KO        # свій набір тикерів

Типовий набір підібрано так, щоб зачепити різні випадки: банк, рітейл із нестандартними
кварталами, капіталомісткий виробник, компанія з великою винагородою акціями, іноземна компанія.
Звіт: data/smoke_report.txt. Нічого не публікує.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

DEFAULT = ["AAPL", "MSFT", "KO", "JPM", "TSLA", "PLTR", "COST", "ASML"]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="*", default=DEFAULT)
    ap.add_argument("--email", required=True)
    ap.add_argument("--amount", default="1000")
    a = ap.parse_args()
    lines = []
    for t in a.tickers:
        t = t.upper()
        lines.append(f"\n===== {t} =====")
        code, out = run([sys.executable, "fetch.py", t, "--email", a.email, "--amount", a.amount, "--out", "data/smoke"])
        lines.append(f"fetch: код {code}")
        lines.append("\n".join("  " + x for x in out.splitlines()[-25:]))
        path = Path("data/smoke") / f"{t.lower()}.json"
        if code != 0 or not path.exists():
            continue
        d = json.loads(path.read_text(encoding="utf-8"))
        lines.append("розділи: " + ", ".join(k for k in d if isinstance(d[k], dict) and k != "sources"))
        lines.append(f"заголовок: {d.get('headline')}")
        lines.append(f"вступ: {d.get('lede')}")
        b = d.get("business", {})
        lines.append(f"виручка: {b.get('revenue')}; плитки: {[x['value'] for x in b.get('tiles', [])]}")
        lines.append(f"гроші: {d.get('cash')}")
        for k in ("quality", "flags"):
            if k in d:
                lines.append(f"{k}: {d[k]['title']}")
                lines += [f"   {r['status']:<7} {r['label']}: {r['value']}" for r in d[k]["rows"]]
        for k in ("valuation", "drawdowns", "whatif", "analysts", "players", "scenarios"):
            if k in d:
                lines.append(f"{k}: {json.dumps(d[k], ensure_ascii=False)[:700]}")
        code, out = run([sys.executable, "render.py", str(path), "out/smoke"])
        lines.append(f"render: код {code}; {out.splitlines()[-1] if out else ''}")
        print(f"{t}: готово")
    Path("data").mkdir(exist_ok=True)
    Path("data/smoke_report.txt").write_text("\n".join(lines), encoding="utf-8")
    print("Звіт: data/smoke_report.txt")


if __name__ == "__main__":
    main()
