"""Record 54 (owner): five-rounds verification on every report;
6h+6h study cycle for every researching agent; owner-only secret
handover («خد المفتاح ده بتاع كذا» -> .env silently, never echoed);
browser-eye self-proposal + owner-ordered install; YouTube studio
(drafts only, owner-gated); video production line with character
bible + scene ledger; Live phase-2 server helpers (loopback frames
+ attachments); giant-file splits step 2 (ChatStore) and step 3
(voice-verify helpers) with identical behavior."""
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class TestFiveRounds54(unittest.TestCase):
    def test_scoring_and_verdicts(self):
        from zimil.ops.five_rounds import footer_ar, score_rounds

        env = score_rounds([{"score": 100}, {"score": 90}, {"score": 80},
                            {"score": 70}, {"score": 60}])
        self.assertEqual(env["percent"], 80)
        self.assertIn("موافق", env["verdict_ar"])
        low = score_rounds([{"score": 40}, {"score": 30}])
        self.assertIn("مش جاهز", low["verdict_ar"])
        foot = footer_ar([{"score": 90, "note_ar": "مصدرين"}] * 5)
        self.assertIn("النتيجة النهائية: 90/100", foot)
        self.assertIn("الحكم", foot)

    def test_domain_builders_honest(self):
        from zimil.ops.five_rounds import animal_rounds, design_rounds, finding_rounds

        weak = animal_rounds(meanings=3, high_conf=0, sources=0)
        strong = animal_rounds(meanings=3, high_conf=2, sources=3, spectrogram=True, frames=2, context=True)
        sp = lambda rs: sum(r["score"] for r in rs[:4]) / 4
        self.assertGreater(sp(strong), sp(weak))
        self.assertLess(design_rounds(score=100, library_errors=0, screenshots=0)[3]["score"], 80)
        self.assertLess(finding_rounds(sources=0, conflict=True)[4]["score"], 60)


class TestSecretIntake54(unittest.TestCase):
    def test_parse_and_save_masked(self):
        from zimil.ops.secret_intake import handle_owner_handover, parse_secret_command, scrub_text

        p = parse_secret_command("خد المفتاح ده بتاع nvidia: nvapi-1234567890")
        self.assertEqual(p["env_key"], "NVIDIA_API_KEY")
        with tempfile.TemporaryDirectory() as td:
            envp = Path(td) / ".env"
            r = handle_owner_handover("خد المفتاح ده بتاع nvidia: nvapi-1234567890",
                                      is_owner=True, channel="web", env_path=envp)
            self.assertEqual(r["command"], "secret_intake")
            self.assertNotIn("nvapi-1234567890", r["reply"])
            self.assertIn("NVIDIA_API_KEY=nvapi-1234567890", envp.read_text(encoding="utf-8"))
            self.assertEqual(oct(envp.stat().st_mode)[-3:], "600")
        self.assertIn("••••••••", scrub_text("خد المفتاح ده بتاع nvidia: nvapi-1234567890"))

    def test_refusals(self):
        from zimil.ops.secret_intake import handle_owner_handover

        msg = "خد المفتاح ده بتاع groq: gsk_1234567890xyz"
        r = handle_owner_handover(msg, is_owner=False, channel="web")
        self.assertIn("⛔", r["reply"])
        r2 = handle_owner_handover(msg, is_owner=True, channel="live")
        self.assertIn("⛔", r2["reply"])
        self.assertIsNone(handle_owner_handover("ايه اخبار الطقس", is_owner=True, channel="web"))

    def test_unified_intent_owner_only(self):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.db"
            envp = Path(td) / ".env"
            with patch("zimil.ops.secret_intake.ENV_FILE", envp):
                r = handle_unified_command("خد المفتاح ده بتاع groq: gsk_1234567890xyz",
                                           db_path=db, channel="web",
                                           user_id="owner", is_owner=True)
            self.assertIsNotNone(r)
            self.assertEqual(r["command"], "secret_intake")
            self.assertNotIn("gsk_1234567890xyz", r["reply"])
            # voice channel: refused before anything is written
            r2 = handle_unified_command("خد المفتاح ده بتاع groq: gsk_1234567890xyz",
                                        db_path=db, channel="live",
                                        user_id="owner", is_owner=True, voice_verified=True)
            self.assertIsNotNone(r2)
            self.assertEqual(r2["command"], "secret_intake")
            self.assertIn("بالصوت", r2["reply"])


class TestStudyCycle54(unittest.TestCase):
    def test_plan_six_plus_six_every_track(self):
        from zimil.brain.study_cycle import TRACKS, today_plan

        self.assertEqual(len(TRACKS), 7)
        plan = today_plan()
        self.assertEqual(len(plan["tracks"]), 7)
        for t in plan["tracks"]:
            self.assertIn("٦ ساعات بحث", t["block_a_ar"])
            self.assertIn("٦ ساعات اختبار", t["block_b_ar"])

    def test_run_and_cache(self):
        from zimil.brain.study_cycle import run_daily_cycle

        fake = lambda topic, term: {}
        r = run_daily_cycle(None, fetcher=fake)
        self.assertTrue(r["ok"])
        self.assertIn("بلوك البحث", r["report_ar"])
        self.assertIn("بلوك الامتحان", r["report_ar"])
        r2 = run_daily_cycle(None, fetcher=fake)
        self.assertTrue(r2.get("cached"))


class TestBrowserInstall54(unittest.TestCase):
    def test_install_then_verify_screenshot(self):
        from zimil.ops import browser_install as bi

        calls = {"n": 0}

        def fake_find():
            calls["n"] += 1
            return "/usr/bin/chromium" if calls["n"] > 2 else ""

        def fake_runner(cmd):
            return {"ok": True, "output_ar": ""}

        with patch.object(bi, "find_browser", side_effect=fake_find), \
                patch.object(bi, "capture_screenshots", return_value={"shots": [1, 2]}):
            r = bi.install_browser(runner=fake_runner)
        self.assertTrue(r["ok"])
        self.assertEqual(r["shots"], 2)

    def test_status_proposes_when_missing(self):
        from zimil.ops import browser_install as bi

        with patch.object(bi, "find_browser", return_value=""):
            st = bi.browser_status()
        self.assertFalse(st["found"])
        self.assertIn("نزّل متصفح الفحص", st["proposal_ar"])


class TestYoutubeStudio54(unittest.TestCase):
    def test_hooks_titles_plan(self):
        from zimil.ops.youtube_studio import hook_ideas, title_variants, weekly_plan

        h = hook_ideas("تعلم المونتاج", 3)
        self.assertTrue(h["ok"])
        self.assertIn("تعلم المونتاج", h["ideas"][0]["hook_ar"])
        strengths = [i["strength"] for i in h["ideas"]]
        self.assertEqual(strengths, sorted(strengths, reverse=True))
        t = title_variants("تعلم المونتاج")
        self.assertEqual(len(t["titles"]), 5)
        w = weekly_plan(["موضوع أ"])
        self.assertEqual(len(w["plan"]), 7)

    def test_draft_shorts_retention_channel(self):
        from zimil.ops.youtube_studio import (
            reply_draft,
            retention_notes,
            set_channel,
            shorts_plan,
            status,
        )

        r = set_channel("قناتي", "صوت مصري بسيط وواضح")
        self.assertTrue(r["ok"])
        d = reply_draft("فيديو جامد شكرا ليك")
        self.assertTrue(d["ok"])
        self.assertIn("مسودة رد", d["report_ar"])
        long_text = ("ليه المونتاج السريع بيبوظ الفيديو؟ " * 3
                     + "جرب القاعدة دي في مونتاج الفيديو الجاي بتاعك وهتلاحظ الفرق في أول دقيقة. "
                     + "السر التاني إنك تقص الصمت بين الجمل. " * 3)
        s = shorts_plan(long_text)
        self.assertTrue(s["ok"])
        n = retention_notes("الفيديو ممل أوي والصوت مش واضح خالص")
        self.assertGreaterEqual(len(n["hints"]), 2)
        self.assertGreaterEqual(status()["drafts"], 1)


class TestVideoPipeline54(unittest.TestCase):
    def test_bible_ledger_and_drift_guard(self):
        from zimil.ops.video_pipeline import add_character, add_scene, plan_video, scene_ledger_ar

        self.assertTrue(add_character("سعيد", "شنب ولابس جلابية", "صوت مصري ضخم", "هادي وحكيم")["ok"])
        bad = add_scene("الوصول", ["سعيد", "شخصية وهمية"], "المحطة")
        self.assertFalse(bad["ok"])
        self.assertIn("شخصية وهمية", bad["missing_characters"])
        good = add_scene("الوصول", ["سعيد"], "المحطة", "سعيد نازل من القطر", ["أهلا بيكم"])
        self.assertTrue(good["ok"])
        ledger = scene_ledger_ar()
        self.assertIn("الوصول", ledger)
        self.assertIn("سعيد", ledger)
        plan = plan_video("رحلة سعيد", 4)
        self.assertTrue(plan["ok"])
        self.assertIn("مونتاج", plan["report_ar"])


class TestScreenShare54(unittest.TestCase):
    def test_frame_and_attachment_validation(self):
        from zimil.ops.screen_share import save_attachment, save_frame

        good = base64.b64encode(b"\xff\xd8\xff\xe0" + b"x" * 50).decode()
        self.assertTrue(save_frame(good)["ok"])
        self.assertFalse(save_frame(base64.b64encode(b"not jpeg").decode())["ok"])
        a = save_attachment("../../evil.sh", base64.b64encode(b"hi").decode())
        self.assertTrue(a["ok"])
        self.assertNotIn("/", a["file"])
        self.assertNotIn("..", a["file"])


class TestSplits54(unittest.TestCase):
    def test_chatstore_moved_identical(self):
        from zimil.memory.chat_store import ChatStore as B
        from zimil.memory.router_memory import ChatStore as A

        self.assertIs(A, B)

    def test_voice_helpers_moved(self):
        import web_app
        from zimil.web.voice_verify import _guest_scope_for_path, _verify_owner_voice_b64

        self.assertIs(web_app._verify_owner_voice_b64, _verify_owner_voice_b64)
        self.assertIs(web_app._guest_scope_for_path, _guest_scope_for_path)


class TestBatch54Intents54(unittest.TestCase):
    def _call(self, text, **kw):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.db"
            args = dict(db_path=db, channel="web", user_id="owner", is_owner=True)
            args.update(kw)
            return handle_unified_command(text, **args)

    def test_study_intent_owner_only(self):
        r = self._call("خطة المذاكرة اليوم", user_id="x", is_owner=False)
        self.assertIn("للمالك فقط", r["reply"])
        r2 = self._call("خطة المذاكرة اليوم")
        self.assertIn("دورة المذاكرة", r2["reply"])

    def test_youtube_hooks_intent(self):
        r = self._call("هوكات لفيديو عن: تعلم العود")
        self.assertIsNotNone(r)
        self.assertIn("تعلم العود", r["reply"])

    def test_video_ledger_intent(self):
        r = self._call("دفتر المشاهد")
        self.assertIsNotNone(r)
        self.assertIn("مشاهد", r["reply"])


if __name__ == "__main__":
    unittest.main()
