# AGENTS.md — stock-slides

Вхід для AI-агентів і розробників. Повний користувацький опис усіх скриптів — у [README.md](README.md).

## Суть

Набір Python-скриптів для фундаментального розбору акцій США і публікації його в Telegram:
дані з **SEC EDGAR** (звітність, форма 4 інсайдерів) + ціни з **Yahoo/Stooq** + опційно консенсус-прогнози
через `yfinance` → JSON з цифрами → HTML-шаблон (Jinja2) → PNG-слайди 1080×1350 через Playwright (Chromium).
Плюс: чекліст якості, червоні прапорці, сценарії (bear/base/bull), «якби вклали», радар купівель інсайдерів,
баланс портфеля і Telegram-бот, що відповідає слайдами на тикер.

## Конвеєр

```
fetch.py TICKER --email ...    SEC EDGAR + Yahoo/Stooq (+ yahoo.py: прогнози, інсайдери, фонди, опціони)
   ├─ quality.py   — 6 порогів якості (TTM)
   ├─ flags.py     — 8 червоних прапорців (пороги в LIMITS)
   ├─ scenarios.py — ціна через N років = EPS × P/E; припущення в data/<T>.assumptions.json ("draft": false!)
   └─ ENTRY-чекліст (у fetch.py) — друкується лише в термінал / приватний чат
          ▼
data/<ticker>.json ── render.py (Jinja2 → HTML → Playwright PNG) ──▶ out/*.png
          ▼
publish.py — публікація в канал із захистами;  bot.py — тикер у чаті → слайди (кеш 1 год)
whales.py — радар купівель інсайдерів (форма 4, код P) → data/whales.json, кеш data/cache/
balance.py — частки секторів, концентрація, кандидати з S&P 500
```

## Ключові принципи (не порушувати)

1. **`render.py` нічого не рахує й не вигадує** — лише відображає числа з JSON. Уся арифметика — у
   `fetch.py`/`quality.py`/`flags.py`/`scenarios.py`.
2. **Ніяких порад «купуй».** Тексти на слайдах нейтральні; чекліст умов входу ніколи не потрапляє на слайди,
   у підпис чи публікацію. Підпис публікації обов'язково з дисклеймером.
3. `publish.py` відмовляє, якщо сценарії — чернетка, ціни старші за `--max-age` (7 днів), немає дисклеймера
   або понад 10 слайдів. Не послаблюй ці перевірки.
4. `data/demo.json` — вигадана компанія DEMO; поле `_note` вмикає позначку «ДЕМО».
5. SEC вимагає контактний email (`--email` або `SEC_EMAIL`) і обмежує частоту запитів — поважай кеш.
6. `yfinance` — неофіційний доступ: кожен блок Yahoo має деградувати м'яко (пропуск слайду, а не падіння).

## Запуск і тести

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && python -m playwright install chromium
python render.py data/demo.json out/        # перевірка шаблону без мережі
python -m pytest tests/                     # + smoke.py для швидкої наскрізної перевірки
```

`.env`: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SEC_EMAIL`, `TELEGRAM_ALLOWED_CHATS` (не комітити).

## Процес змін

OpenSpec: специфікація `openspec/specs/stock-analysis`, зміни в `openspec/changes/` (entry-checklist,
insider-buy-radar, portfolio-balance, telegram-delivery, ticker-bot, what-if-return).
Нову фічу починай з proposal; після реалізації онови README.
