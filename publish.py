"""Публікація розбору в Telegram: слайди альбомом + підпис.

Запуск:
  # токен від @BotFather: рядок TELEGRAM_BOT_TOKEN=... у файлі .env поруч зі скриптом
  # (або export TELEGRAM_BOT_TOKEN=...); туди ж можна додати TELEGRAM_CHAT_ID=@my_channel
  python publish.py NVDA --chat @my_channel --dry-run
  python publish.py NVDA --chat @my_channel

Перед відправкою скрипт відмовляється публікувати чернетку сценаріїв,
застарілі дані або підпис без дисклеймера. Токен ніде не друкується й не зберігається.
"""
import argparse
import json
import os
import sys
import urllib.request
import uuid
from datetime import date, datetime
from pathlib import Path

MAX_ALBUM, MAX_CAPTION = 10, 1024  # обмеження Telegram


def load_env(path):
    """Підхоплює змінні з файлу .env, не перезаписуючи вже задані в середовищі. Значення ніде не друкуються."""
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


class NotReady(Exception):
    """Вміст не готовий до публікації."""


def collect(ticker, data_dir="data", out_dir="out", skip=()):
    t = ticker.lower()
    data = json.loads((Path(data_dir) / f"{t}.json").read_text(encoding="utf-8"))
    slides = sorted(Path(out_dir).glob(f"{t}_[0-9][0-9].png"))
    slides = [s for s in slides if int(s.stem.split("_")[-1]) not in set(skip)]
    cap = Path(out_dir) / f"{t}_caption.txt"
    caption = cap.read_text(encoding="utf-8") if cap.exists() else ""
    return data, slides, caption


def check(data, slides, caption, max_age_days=7, today=None, assumptions_path=""):
    """Піднімає NotReady з поясненням, якщо публікувати не можна."""
    today = today or date.today()
    if not slides:
        raise NotReady("Немає слайдів: спершу запустіть render.py.")
    if len(slides) > MAX_ALBUM:
        raise NotReady(f"Слайдів {len(slides)}, а в альбом Telegram вміщується {MAX_ALBUM}. "
                       "Приберіть зайві через --skip (номери слайдів).")
    sc = data.get("scenarios")
    if sc and sc.get("draft"):
        raise NotReady(f"Сценарії ще чернетка. Відредагуйте {assumptions_path or 'файл припущень'}, "
                       'поставте "draft": false і перезапустіть fetch.py та render.py.')
    price_date = data.get("sources", {}).get("price_date")
    if not price_date:
        raise NotReady("У даних немає дати цін (sources.price_date).")
    age = (today - datetime.strptime(price_date, "%Y-%m-%d").date()).days
    if age > max_age_days:
        raise NotReady(f"Дані застаріли: ціни на {price_date}, це {age} днів тому (ліміт {max_age_days}). Оновіть fetch.py.")
    if not data.get("disclaimer") or data["disclaimer"] not in caption:
        raise NotReady("У підписі немає дисклеймера. Перезапустіть render.py.")


def trim_caption(caption, disclaimer):
    """Обрізає підпис до ліміту Telegram, зберігаючи дисклеймер наприкінці."""
    if len(caption) <= MAX_CAPTION:
        return caption
    head = caption.replace(disclaimer, "").rstrip()
    room = MAX_CAPTION - len(disclaimer) - 3
    return head[:room].rstrip() + "…\n\n" + disclaimer


def build_request(token, chat, slides, caption):
    """Формує multipart-запит sendMediaGroup; підпис - на першому зображенні."""
    boundary = uuid.uuid4().hex
    media = [{"type": "photo", "media": f"attach://f{i}"} for i in range(len(slides))]
    media[0]["caption"] = caption
    parts = []
    for name, value in (("chat_id", str(chat)), ("media", json.dumps(media, ensure_ascii=False))):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for i, path in enumerate(slides):
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="f{i}"; filename="{path.name}"\r\n'
                      "Content-Type: image/png\r\n\r\n").encode() + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    url = f"https://api.telegram.org/bot{token}/sendMediaGroup"
    return url, b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def send(token, chat, slides, caption):
    url, body, headers = build_request(token, chat, slides, caption)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=120) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:  # показуємо відповідь Telegram, але не URL із токеном
        detail = e.read().decode(errors="replace")
        raise SystemExit(f"Telegram відхилив запит ({e.code}): {detail}")
    except urllib.error.URLError as e:
        raise SystemExit(f"Не вдалося з'єднатися з Telegram: {e.reason}")
    if not res.get("ok"):
        raise SystemExit(f"Telegram повернув помилку: {res.get('description')}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--chat", default=os.environ.get("TELEGRAM_CHAT_ID"), help="@канал або числовий id чату")
    ap.add_argument("--dry-run", action="store_true", help="показати, що буде надіслано, і нічого не надсилати")
    ap.add_argument("--max-age", type=int, default=7, help="скільки днів дані вважаються свіжими")
    ap.add_argument("--skip", type=int, nargs="*", default=[], help="номери слайдів, які не публікувати")
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="out")
    a = ap.parse_args(argv)
    load_env(Path(__file__).resolve().parent / ".env")
    if not a.chat:
        a.chat = os.environ.get("TELEGRAM_CHAT_ID")

    data, slides, caption = collect(a.ticker, a.data, a.out, a.skip)
    try:
        check(data, slides, caption, a.max_age, assumptions_path=f"{a.data}/{a.ticker.lower()}.assumptions.json")
    except NotReady as e:
        raise SystemExit(f"Публікацію зупинено. {e}")
    caption = trim_caption(caption, data["disclaimer"])

    if a.dry_run:
        print(f"Пробний запуск: нічого не надіслано. Чат: {a.chat or 'не задано'}")
        print("Слайди:", ", ".join(s.name for s in slides))
        print("Підпис:\n" + caption)
        return
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Не задано TELEGRAM_BOT_TOKEN. Додайте рядок TELEGRAM_BOT_TOKEN=... у файл .env поруч зі скриптом або виконайте export.")
    if not a.chat:
        raise SystemExit("Не задано чат: --chat @канал або змінна TELEGRAM_CHAT_ID.")
    send(token, a.chat, slides, caption)
    print(f"Надіслано {len(slides)} слайдів у {a.chat}.")


if __name__ == "__main__":
    main()
