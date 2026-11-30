"""Офлайн-тести бота: розбір повідомлень, доступ, альбоми, чернетки. Мережа не потрібна."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot  # noqa: E402

DATA = {"disclaimer": "Не є рекомендацією.", "entry": {"title": "Умови входу: 1 із 1", "note": "Не публікується.",
                                                      "rows": [{"label": "Бізнес у порядку", "status": "met", "value": "6/6"}]}}


class Recorder:
    def __init__(self, result=None, error=None):
        self.said, self.albums, self.runs, self.result, self.error = [], [], [], result, error

    def say(self, chat, text):
        self.said.append((chat, text))

    def run(self, ticker, amount):
        self.runs.append((ticker, amount))
        if self.error:
            raise self.error
        return self.result

    def send_album(self, chat, slides, caption):
        self.albums.append((chat, list(slides), caption))


def upd(text, chat=7, kind="private"):
    return {"update_id": 1, "message": {"text": text, "chat": {"id": chat, "type": kind}}}


class BotTests(unittest.TestCase):
    def test_parse_message(self):
        self.assertEqual(bot.parse_message("nvda"), ("analyze", "NVDA", None))
        self.assertEqual(bot.parse_message(" NVDA 1000 "), ("analyze", "NVDA", 1000.0))
        self.assertEqual(bot.parse_message("/a brk.b $2,500"), ("analyze", "BRK-B", 2500.0))
        for bad in ("", "/start", "привіт", "NVDA; rm -rf /", "NVDA abc", "NVDA 1 2", "TOOLONGTICKER", "NVDA -5", "$(reboot)"):
            self.assertEqual(bot.parse_message(bad), ("help",), bad)

    def test_allowed_chats(self):
        self.assertEqual(bot.allowed_chats({"TELEGRAM_ALLOWED_CHATS": "12, -100345 x"}), {12, -100345})
        self.assertEqual(bot.allowed_chats({}), set())

    def test_albums_split(self):
        s = [f"s{i}" for i in range(12)]
        self.assertEqual([len(a) for a in bot.albums(s)], [10, 2])
        self.assertEqual([len(a) for a in bot.albums(s[:11])], [9, 2])   # альбом з одного зображення неможливий
        self.assertEqual([len(a) for a in bot.albums(s[:5])], [5])
        self.assertEqual(sum(bot.albums(s[:11]), []), s[:11])

    def test_unconfigured_bot_reports_chat_id_and_loads_nothing(self):
        r = Recorder()
        self.assertEqual(bot.handle(upd("NVDA", chat=42), set(), r.say, r.run, r.send_album), "setup")
        self.assertIn("42", r.said[0][1])
        self.assertEqual(r.runs, [])

    def test_unlisted_chat_denied_without_loading(self):
        r = Recorder()
        self.assertEqual(bot.handle(upd("NVDA", chat=99), {7}, r.say, r.run, r.send_album), "denied")
        self.assertEqual((r.runs, r.albums), ([], []))

    def test_malformed_message_gets_help_without_loading(self):
        r = Recorder()
        self.assertEqual(bot.handle(upd("NVDA; rm -rf /"), {7}, r.say, r.run, r.send_album), "help")
        self.assertEqual(r.runs, [])

    def test_valid_request_sends_albums_and_private_checklist(self):
        slides = [Path(f"x_{i:02d}.png") for i in range(1, 13)]
        r = Recorder(result=(DATA, slides, "Підпис\n\nНе є рекомендацією.\n" + bot.AUTO_NOTE))
        self.assertEqual(bot.handle(upd("nvda 1000"), {7}, r.say, r.run, r.send_album), "sent")
        self.assertEqual(r.runs, [("NVDA", 1000.0)])
        self.assertEqual([len(a[1]) for a in r.albums], [10, 2])
        self.assertIn(bot.AUTO_NOTE, r.albums[0][2])
        self.assertEqual(r.albums[1][2], "")
        self.assertIn("Умови входу", r.said[-1][1])

    def test_checklist_not_sent_to_group_chat(self):
        r = Recorder(result=(DATA, [Path("a_01.png"), Path("a_02.png")], "Підпис Не є рекомендацією."))
        bot.handle(upd("NVDA", chat=-5, kind="group"), {-5}, r.say, r.run, r.send_album)
        self.assertFalse(any("Умови входу" in t for _, t in r.said))

    def test_unknown_ticker_reported(self):
        r = Recorder(error=SystemExit("Тикер ZZZZ не знайдено в SEC"))
        self.assertEqual(bot.handle(upd("ZZZZ"), {7}, r.say, r.run, r.send_album), "failed")
        self.assertIn("не знайдено", r.said[-1][1])
        self.assertEqual(r.albums, [])

    def test_draft_scenarios_removed(self):
        self.assertNotIn("scenarios", bot.strip_drafts({"scenarios": {"draft": True}, "x": 1}))
        self.assertIn("scenarios", bot.strip_drafts({"scenarios": {"draft": False}}))


if __name__ == "__main__":
    unittest.main()
