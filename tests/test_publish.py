"""Офлайн-тести публікації: перевірки перед відправкою і формування запиту. Мережа не потрібна."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import publish  # noqa: E402

DISC = "Не є інвестиційною рекомендацією."


def good():
    return {"disclaimer": DISC, "sources": {"price_date": "2026-11-13"}}


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "data").mkdir(); (root / "out").mkdir()
        self.root = root
        self.slides = []
        for i in (1, 2, 3):
            p = root / "out" / f"nvda_{i:02d}.png"
            p.write_bytes(b"PNG" + bytes([i]))
            self.slides.append(p)
        self.caption = "NVIDIA: заголовок\n\n" + DISC
        self.today = date(2026, 11, 14)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ready_content_passes(self):
        publish.check(good(), self.slides, self.caption, today=self.today)

    def test_draft_scenarios_block_publishing(self):
        d = good(); d["scenarios"] = {"draft": True}
        with self.assertRaisesRegex(publish.NotReady, "nvda.assumptions.json"):
            publish.check(d, self.slides, self.caption, today=self.today, assumptions_path="data/nvda.assumptions.json")

    def test_stale_data_blocks_publishing(self):
        d = good(); d["sources"]["price_date"] = "2026-11-01"
        with self.assertRaisesRegex(publish.NotReady, "застаріли"):
            publish.check(d, self.slides, self.caption, max_age_days=7, today=self.today)

    def test_missing_disclaimer_blocks_publishing(self):
        with self.assertRaisesRegex(publish.NotReady, "дисклеймера"):
            publish.check(good(), self.slides, "NVIDIA: заголовок", today=self.today)

    def test_more_than_ten_slides_blocked(self):
        with self.assertRaisesRegex(publish.NotReady, "--skip"):
            publish.check(good(), self.slides * 4, self.caption, today=self.today)

    def test_request_has_album_with_caption_on_first_image(self):
        url, body, headers = publish.build_request("TOKEN", "@ch", self.slides, self.caption)
        self.assertTrue(url.endswith("/botTOKEN/sendMediaGroup"))
        self.assertIn("multipart/form-data", headers["Content-Type"])
        media = json.loads(body.split(b'name="media"\r\n\r\n')[1].split(b"\r\n--")[0])
        self.assertEqual([m["media"] for m in media], ["attach://f0", "attach://f1", "attach://f2"])
        self.assertEqual(media[0]["caption"], self.caption)
        self.assertNotIn("caption", media[1])
        self.assertEqual(body.count(b"Content-Type: image/png"), 3)

    def test_caption_trimmed_keeps_disclaimer(self):
        out = publish.trim_caption("x" * 3000 + "\n\n" + DISC, DISC)
        self.assertLessEqual(len(out), publish.MAX_CAPTION)
        self.assertTrue(out.endswith(DISC))

    def _write(self):
        (self.root / "data" / "nvda.json").write_text(json.dumps(good(), ensure_ascii=False), encoding="utf-8")
        (self.root / "out" / "nvda_caption.txt").write_text(self.caption, encoding="utf-8")
        return ["NVDA", "--data", str(self.root / "data"), "--out", str(self.root / "out"), "--max-age", "100000"]

    def test_dry_run_sends_nothing(self):
        args = self._write() + ["--dry-run", "--chat", "@ch"]
        buf = io.StringIO()
        with mock.patch("urllib.request.urlopen") as net, redirect_stdout(buf):
            publish.main(args)
        net.assert_not_called()
        self.assertIn("nvda_01.png", buf.getvalue())

    def test_missing_token_exits_with_instruction_and_no_request(self):
        args = self._write() + ["--chat", "@ch"]
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("urllib.request.urlopen") as net, \
                mock.patch.object(publish, "load_env"):
            with self.assertRaisesRegex(SystemExit, "TELEGRAM_BOT_TOKEN"):
                publish.main(args)
        net.assert_not_called()

    def test_env_file_is_loaded_without_overriding(self):
        env = self.root / ".env"
        env.write_text('# коментар\nTELEGRAM_BOT_TOKEN="from-file"\nexport TELEGRAM_CHAT_ID=@ch\n', encoding="utf-8")
        with mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "@already"}, clear=True):
            publish.load_env(env)
            self.assertEqual(os.environ["TELEGRAM_BOT_TOKEN"], "from-file")
            self.assertEqual(os.environ["TELEGRAM_CHAT_ID"], "@already")

    def test_token_never_printed(self):
        args = self._write() + ["--dry-run", "--chat", "@ch"]
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "SECRET123"}), redirect_stdout(buf):
            publish.main(args)
        self.assertNotIn("SECRET123", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
