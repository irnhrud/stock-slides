"""Telegram-бот: пишете тикер у чат - отримуєте розбір слайдами.

Налаштування у файлі .env поруч зі скриптом:
  TELEGRAM_BOT_TOKEN=...           токен від @BotFather
  SEC_EMAIL=you@example.com        контакт для запитів до SEC
  TELEGRAM_ALLOWED_CHATS=123456    id чатів через кому, яким дозволено користуватися ботом

Запуск:  python bot.py     (працює, доки відкритий термінал; зупинка - Ctrl+C)

Якщо TELEGRAM_ALLOWED_CHATS ще не заданий, бот на будь-яке повідомлення відповідає
вашим chat id і нічого не завантажує: впишіть id у .env і перезапустіть.

Повідомлення боту:  NVDA   або   NVDA 1000   (сума для слайда «якби вклали»)
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

import publish

TICKER_RE = re.compile(r"^[A-Za-z][A-Za-z.\-]{0,5}$")
HELP = ("Надішліть тикер американської акції, наприклад NVDA.\n"
        "Із сумою для слайда «якби вклали»: NVDA 1000.")
AUTO_NOTE = "Автоматичний розбір: цифри не перевірені вручну."
CACHE_SECONDS = 3600
BOT_DATA, BOT_OUT = Path("data/bot"), Path("out/bot")


def parse_message(text):
    """('analyze', TICKER, amount|None) або ('help',). Текст із чату - недовірені дані."""
    parts = (text or "").strip().split()
    if parts and parts[0].lower() in ("/a", "/analyze"):
        parts = parts[1:]
    if not parts or len(parts) > 2 or not TICKER_RE.match(parts[0]):
        return ("help",)
    amount = None
    if len(parts) == 2:
        try:
            amount = float(parts[1].replace("$", "").replace(",", ""))
        except ValueError:
            return ("help",)
        if not 1 <= amount <= 1e9:
            return ("help",)
    return ("analyze", parts[0].upper().replace(".", "-"), amount)


def allowed_chats(env=None):
    raw = (env if env is not None else os.environ).get("TELEGRAM_ALLOWED_CHATS", "")
    return {int(x) for x in re.split(r"[,\s]+", raw.strip()) if x.lstrip("-").isdigit()}


def albums(slides):
    """Ділить слайди на альбоми по 2-10 зображень (обмеження Telegram)."""
    chunks = [slides[i:i + 10] for i in range(0, len(slides), 10)]
    if len(chunks) > 1 and len(chunks[-1]) == 1:
        chunks[-1].insert(0, chunks[-2].pop())
    return chunks


def entry_text(data):
    e = data.get("entry")
    if not e:
        return ""
    mark = {"met": "✓", "unmet": "✗", "nodata": "–"}
    lines = [f"{e['title']} — особистий чекліст"] + [f"{mark[r['status']]} {r['label']}: {r['value']}" for r in e["rows"]]
    return "\n".join(lines + ["", e["note"]])


def analyze(ticker, amount, email, now=None):
    """Збирає дані й рендерить слайди. Повертає (data, slides, caption). Кеш на годину."""
    import fetch
    import render
    now = now or time.time()
    key = ticker.lower()
    out = BOT_OUT / (key + (f"_{amount:g}" if amount else ""))
    path = BOT_DATA / f"{key}.json"
    fresh = out.exists() and path.exists() and now - path.stat().st_mtime < CACHE_SECONDS
    if not fresh:
        # підтверджені припущення сценаріїв беруться з основної теки data/
        own = Path("data") / f"{key}.assumptions.json"
        if own.exists() and not json.loads(own.read_text(encoding="utf-8")).get("draft"):
            BOT_DATA.mkdir(parents=True, exist_ok=True)
            (BOT_DATA / own.name).write_text(own.read_text(encoding="utf-8"), encoding="utf-8")
        args = [ticker, "--email", email, "--out", str(BOT_DATA)] + (["--amount", str(amount)] if amount else [])
        with redirect_stdout(io.StringIO()):
            fetch.main(args)
        data = strip_drafts(json.loads(path.read_text(encoding="utf-8")))
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for old in out.glob("*.png"):
            old.unlink()
        with redirect_stdout(io.StringIO()):
            render.main(str(path), str(out))
    data = json.loads(path.read_text(encoding="utf-8"))
    slides = sorted(out.glob(f"{key}_[0-9][0-9].png"))
    return data, slides, render.caption(data) + "\n" + AUTO_NOTE


def strip_drafts(data):
    """Сценарії з чернеткових припущень у відповідь бота не потрапляють."""
    if data.get("scenarios", {}).get("draft"):
        data = {k: v for k, v in data.items() if k != "scenarios"}
    return data


def api(token, method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=70) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:  # без URL у повідомленні: у ньому токен
        raise RuntimeError(f"Telegram {method}: помилка {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Telegram {method}: немає з'єднання ({e.reason})") from None


def handle(update, allowed, say, run, send_album):
    """Обробляє одне оновлення. say(chat, text), run(ticker, amount), send_album(chat, slides, caption)."""
    msg = update.get("message") or {}
    chat = (msg.get("chat") or {}).get("id")
    if chat is None:
        return "ignored"
    if not allowed:
        say(chat, f"Бот ще не налаштований. Ваш chat id: {chat}\nДодайте рядок TELEGRAM_ALLOWED_CHATS={chat} у файл .env і перезапустіть бота.")
        return "setup"
    if chat not in allowed:
        say(chat, "Доступ до цього бота обмежено.")
        return "denied"
    cmd = parse_message(msg.get("text"))
    if cmd[0] == "help":
        say(chat, HELP)
        return "help"
    _, ticker, amount = cmd
    say(chat, f"Працюю над {ticker}: збираю звітність і ціни, це до хвилини…")
    try:
        data, slides, caption = run(ticker, amount)
    except SystemExit as e:
        say(chat, f"Не вдалося зробити розбір {ticker}: {str(e) or 'немає даних'}")
        return "failed"
    except Exception as e:
        say(chat, f"Помилка під час розбору {ticker}: {type(e).__name__}")
        return "failed"
    if not slides:
        say(chat, f"Для {ticker} не вийшло жодного слайда.")
        return "failed"
    caption = publish.trim_caption(caption, data.get("disclaimer", ""))
    for i, group in enumerate(albums(slides)):
        send_album(chat, group, caption if i == 0 else "")
    if (msg.get("chat") or {}).get("type") == "private" and entry_text(data):
        say(chat, entry_text(data))   # особистий чекліст - лише в приватний чат
    return "sent"


def main():
    publish.load_env(Path(__file__).resolve().parent / ".env")
    token, email = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("SEC_EMAIL", "")
    if not token:
        raise SystemExit("Не задано TELEGRAM_BOT_TOKEN у файлі .env.")
    if "@" not in email:
        raise SystemExit("Не задано SEC_EMAIL у файлі .env: SEC вимагає контактний email.")
    allowed = allowed_chats()
    print("Бот запущено." + ("" if allowed else " TELEGRAM_ALLOWED_CHATS порожній: бот лише повідомлятиме chat id."))

    def say(chat, text):
        api(token, "sendMessage", chat_id=chat, text=text[:4000])

    def send_album(chat, slides, caption):
        if len(slides) == 1:
            slides = slides * 2   # альбом Telegram приймає від двох зображень
        publish.send(token, chat, slides, caption)

    offset = None
    while True:
        try:
            res = api(token, "getUpdates", timeout=50, **({"offset": offset} if offset else {}))
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    print(time.strftime("%H:%M"), handle(upd, allowed, say, lambda t, a: analyze(t, a, email), send_album))
                except (Exception, SystemExit) as e:
                    print("Помилка обробки:", type(e).__name__, str(e)[:200])
        except RuntimeError as e:
            print(e)
            time.sleep(5)
        except KeyboardInterrupt:
            print("\nБот зупинено.")
            return


if __name__ == "__main__":
    main()
