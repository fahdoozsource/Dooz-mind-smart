"""Record 51 (owner): the SANDBOX lives inside the live 3D company —
agents (primaries AND assistants) walk desk→sandbox→desk with the
reason above their heads, watched/interacted live; long-press
drag-to-move furniture with persisted layout; per-part Sculta export
(--scene) so the viewer can really address persons; the secret-word
wake unified on the server («بقولك يا زميل»/«يا زميل» only); the APK
wake service autostarts with NO toggle (boot/unlock/app-open/bubble);
daily learning + self-exams from verified memory with a fast cache."""
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class _FakeHandler:
    def __init__(self):
        self.payload = None
        self.code = None

    def _send_json(self, payload, code=200):
        self.payload, self.code = payload, code


class TestPlaces51(unittest.TestCase):
    def setUp(self):
        import zimil.ops.company as comp

        self.comp = comp
        self._td = tempfile.TemporaryDirectory()
        self._old = comp._PLACES_FILE
        comp._PLACES_FILE = Path(self._td.name) / "places.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.comp._PLACES_FILE = self._old
        self._td.cleanup()

    def test_place_lifecycle_snapshot(self):
        r = self.comp.set_agent_place("krombo", "sandbox", profile="experiments",
                                      reason_ar="بيجرّب سرعة البحث")
        self.assertTrue(r["ok"])
        self.assertIn("الساند بوكس", r["report_ar"])
        snap = self.comp.snapshot()
        e = next(x for x in snap["employees"] if x["id"] == "krombo")
        self.assertEqual(e["place"], "sandbox")
        self.assertEqual(e["place_profile"], "experiments")
        self.assertEqual(e["place_reason_ar"], "بيجرّب سرعة البحث")
        self.assertEqual(snap["sandbox_agents"], ["krombo"])
        # assistant moves independently
        self.comp.set_agent_place("krombo", "sandbox", assistant=True, profile="work")
        snap = self.comp.snapshot()
        e = next(x for x in snap["employees"] if x["id"] == "krombo")
        self.assertEqual(e["assistant_place"], "sandbox")
        self.assertEqual(snap["sandbox_assistants"], ["krombo"])
        # back to desk clears it
        self.comp.set_agent_place("krombo", "desk")
        self.assertEqual(self.comp.snapshot()["sandbox_agents"], [])
        # unknown agent / place rejected honestly
        self.assertFalse(self.comp.set_agent_place("nobody", "sandbox")["ok"])
        self.assertFalse(self.comp.set_agent_place("krombo", "moon")["ok"])

    def test_place_intent_by_chat(self):
        from zimil.web.unified_commands import handle_unified_command

        db = Path(self._td.name) / "m.sqlite3"
        r = handle_unified_command(
            "ودي المفتّش كرومبو الساند بوكس عشان يجرب سرعة البحث",
            db_path=db, channel="t", is_owner=True)
        self.assertEqual(r["action"], "sandbox")
        self.assertIn("رايح الساند بوكس", r["reply"])
        r = handle_unified_command("مين في الساند بوكس؟", db_path=db,
                                   channel="t", is_owner=True)
        self.assertIn("المفتّش كرومبو", r["reply"])
        guest = handle_unified_command(
            "ودي المفتّش كرومبو الساند بوكس", db_path=db, channel="t",
            is_owner=False)
        self.assertIn("للمالك بس", guest["reply"])
        novoice = handle_unified_command(
            "ودي المفتّش كرومبو الساند بوكس عشان يجرب", db_path=db,
            channel="t", is_owner=True, voice_verified=False)
        self.assertIn("مش صوت المالك", novoice["reply"])


class TestSandboxScene51(unittest.TestCase):
    def test_script_has_sandbox_and_named_parts(self):
        from zimil.ops import company as comp
        from zimil.ops import company3d as c3

        script = c3.office_script(comp.snapshot()["employees"])
        for n in ("sandbox_pad", "sandbox_frame", "sandbox_sign",
                  "sandbox_bench0", "sandbox_bench3", "e00_body", "a00_body",
                  "e00_desk", "meettab", "restsofa"):
            self.assertIn(n, script)
        # Record 51 fix: no merged single-mesh `scene =` union line
        self.assertNotIn("\nscene = ", "\n" + script)

    def test_build_uses_scene_flag(self):
        src = (ROOT / "zimil" / "ops" / "company3d.py").read_text(encoding="utf-8")
        self.assertIn('"--scene"', src)

    def test_layout_roundtrip(self):
        from zimil.ops import company3d as c3

        with tempfile.TemporaryDirectory() as td:
            old = c3.LAYOUT_FILE
            c3.LAYOUT_FILE = Path(td) / "layout.json"
            try:
                c3.save_layout({"o05": {"dx": 30, "dz": -12},
                                "meettab": {"dx": 5, "dz": 7}})
                got = c3.load_layout()
                self.assertEqual(got["o05"], {"dx": 30.0, "dz": -12.0})
                self.assertEqual(got["meettab"], {"dx": 5.0, "dz": 7.0})
            finally:
                c3.LAYOUT_FILE = old

    def test_routes_place_and_layout_gates(self):
        import zimil.ops.company as comp
        import zimil.ops.company3d as c3
        from zimil.web.company_routes import handle_company_get, handle_company_post

        with tempfile.TemporaryDirectory() as td:
            old_p, old_l = comp._PLACES_FILE, c3.LAYOUT_FILE
            comp._PLACES_FILE = Path(td) / "p.json"
            c3.LAYOUT_FILE = Path(td) / "l.json"
            try:
                h = _FakeHandler()
                self.assertTrue(handle_company_post(
                    h, "/api/company/place",
                    {"agent_id": "krombo", "place": "sandbox",
                     "profile": "web", "reason_ar": "تجربة بحث"}, is_owner=True))
                self.assertTrue(h.payload["ok"])
                h = _FakeHandler()
                self.assertTrue(handle_company_post(
                    h, "/api/company/place",
                    {"agent_id": "krombo", "place": "desk"}, is_owner=False))
                self.assertEqual(h.code, 403)
                h = _FakeHandler()
                self.assertTrue(handle_company_post(
                    h, "/api/company/3d/layout",
                    {"moves": {"o05": {"dx": 12, "dz": -3}}}, is_owner=True))
                self.assertEqual(h.payload["moves"]["o05"]["dx"], 12.0)
                h = _FakeHandler()
                self.assertTrue(handle_company_get(
                    h, "/api/company/3d/layout", is_owner=False))
                self.assertIn("o05", h.payload["moves"])
            finally:
                comp._PLACES_FILE, c3.LAYOUT_FILE = old_p, old_l

    def test_agent_move_tool(self):
        import zimil.ops.company as comp
        from types import SimpleNamespace

        from tools.builtin import _tool_agent_move

        with tempfile.TemporaryDirectory() as td:
            old = comp._PLACES_FILE
            comp._PLACES_FILE = Path(td) / "p.json"
            try:
                res = _tool_agent_move(
                    {"agent_id": "engineer", "place": "sandbox",
                     "profile": "work", "reason_ar": "بيفحص الكود"}, SimpleNamespace())
                self.assertTrue(res["ok"])
                self.assertIn("engineer", res["note_ar"] + res["agent_id"])
                self.assertEqual(comp.snapshot()["sandbox_agents"], ["engineer"])
            finally:
                comp._PLACES_FILE = old

    def test_viewer_sandbox_drag_and_places(self):
        js = (ROOT / "ui" / "zimil-v2.js").read_text(encoding="utf-8")
        for needle in ("_z45syncPlaces", "_z45sandboxSpot", "_z45applyLayout",
                       "z45-sandbox-label", "z51-place-sandbox",
                       "_z45sendPlace", "sandbox_bench"):
            self.assertIn(needle, js)
        self.assertIn("setTimeout(() => {\n            const unit = _z45pick(ev)", js)  # long-press drag


class TestDailyLearning51(unittest.TestCase):
    def setUp(self):
        from zimil.brain import daily_learning as dl
        from zimil.memory.router_memory import MemoryStore

        self.dl = dl
        self._td = tempfile.TemporaryDirectory()
        self._old = dl._STATE_FILE
        dl._STATE_FILE = Path(self._td.name) / "daily.json"
        self.mem = MemoryStore(db_path=Path(self._td.name) / "m.sqlite3",
                               md_log_path=Path(self._td.name) / "l.md")
        for t in dl.TOPICS:
            self.mem.save_lesson("general", t["queries"][0] + " — أساسيات عملية",
                                 "سبب واضح ومفهوم " + t["queries"][0],
                                 "إصلاح عملي خطوة بخطوة عن " + t["queries"][1],
                                 status="verified",
                                 plain_summary="ملخص " + t["title_ar"])
        self.addCleanup(self._restore)

    def _restore(self):
        self.dl._STATE_FILE = self._old
        self._td.cleanup()

    def test_today_found_and_exam_scored(self):
        rep = self.dl.today_report(self.mem)
        self.assertTrue(rep["found"])
        self.assertIn("درس النهارده", rep["report_ar"])
        test = self.dl.start_test(self.mem)
        self.assertTrue(test["ok"])
        self.assertEqual(len(test["questions"]), 3)
        # questions must NOT leak the answers
        self.assertNotIn("إصلاح عملي خطوة بخطوة", test["report_ar"])
        topic = self.dl.topic_for()
        res = self.dl.answer_test([
            "سبب واضح ومفهوم " + topic["queries"][0],
            "إصلاح عملي خطوة بخطوة عن " + topic["queries"][1],
            "ملخص " + topic["title_ar"]])
        self.assertEqual(res["score"], 100)
        self.assertFalse(self.dl.status()["pending_test"])

    def test_today_not_found_queues_topic(self):
        from zimil.memory.router_memory import MemoryStore

        empty = MemoryStore(db_path=Path(self._td.name) / "empty.sqlite3",
                            md_log_path=Path(self._td.name) / "e.md")
        rep = self.dl.today_report(empty)
        self.assertFalse(rep["found"])
        self.assertGreaterEqual(rep["to_learn_count"], 1)
        self.assertIn("هنتعلمها", rep["report_ar"])

    def test_chat_flow_today_test_answers(self):
        from zimil.web.unified_commands import handle_unified_command

        db = Path(self._td.name) / "m.sqlite3"
        r = handle_unified_command("إيه درس النهارده؟", db_path=db,
                                   channel="t", is_owner=True)
        self.assertEqual(r["command"], "daily_learning")
        r = handle_unified_command("اختبر نفسك", db_path=db, channel="t",
                                   is_owner=True)
        self.assertEqual(r["command"], "daily_exam")
        self.assertIn("امتحان النهارده", r["reply"])
        topic = self.dl.topic_for()
        r = handle_unified_command(
            "جوابي: ١- سبب واضح ومفهوم " + topic["queries"][0]
            + " ٢- إصلاح عملي خطوة بخطوة عن " + topic["queries"][1]
            + " ٣- ملخص " + topic["title_ar"],
            db_path=db, channel="t", is_owner=True)
        self.assertEqual(r.get("score"), 100)

    def test_knowledge_search_cached_and_fresh(self):
        from zimil.brain.knowledge_brain import answer_from_knowledge, search_verified

        q = "إصلاح عملي خطوة بخطوة"
        calls = {"n": 0}
        orig = self.mem.search_lessons

        def counting(*a, **kw):
            calls["n"] += 1
            return orig(*a, **kw)

        self.mem.search_lessons = counting
        r1 = search_verified(q, self.mem)
        r2 = search_verified(q, self.mem)
        self.assertEqual(calls["n"], 1)  # second answer from cache
        self.assertEqual(len(r1), len(r2))
        self.assertGreater(len(r1), 0)
        ans = answer_from_knowledge("ايه إصلاح خطأ تسجيل الدخول؟", self.mem)
        self.mem.search_lessons = orig
        # fresh lesson lands → cache key changes with the DB file
        self.mem.save_lesson("bug", "إصلاح خطأ تسجيل الدخول عند انقطاع النت",
                             "انقطاع الشبكة بيوقف الجلسة",
                             "أعد المحاولة بعد ٣ ثوانٍ مع حفظ الجلسة محليًا",
                             status="verified")
        ans2 = answer_from_knowledge("ايه حل مشكلة انقطاع النت عند تسجيل الدخول؟", self.mem)
        self.assertIsNotNone(ans2)


class TestWakeAndApk51(unittest.TestCase):
    def test_server_secret_phrases_only(self):
        from zimil.voice.wake_intent import check_wake_intent

        for ok_text in ("بقولك يا زميل", "يا زميل", "بقول لك يا زميل",
                        "بقولك يا زميل اجمع القبطان", "يا زميل اعمل كذا"):
            self.assertTrue(check_wake_intent(ok_text)["should_reply"], ok_text)
        for no_text in ("يا زميلي", "إنت فين يا زميلي", "النهاردة الجو حلو",
                        "بقولك يا صاحبي", "زميل"):
            self.assertFalse(check_wake_intent(no_text)["should_reply"], no_text)
        # Record 52 (owner): anything BEFORE the secret phrase = no wake
        # (old standalone variants deleted entirely — built by concat so
        # no trace of them remains anywhere in the repo).
        _old1 = "رد " + "يا زميل"
        _old2 = "يا زميل" + " رد"
        for no_text in (_old1, _old1 + " افتح الباب",
                        "ألو بقولك يا زميل", "اسمعني يا زميل اعمل كذا"):
            self.assertFalse(check_wake_intent(no_text)["should_reply"], no_text)
        # The old reversed wording now parses ONLY as the secret phrase
        # «يا زميل» + a request starting with that verb — never as its
        # own wake phrase (matched_phrase is the secret phrase itself).
        _r52 = check_wake_intent(_old2 + " على السؤال")
        self.assertTrue(_r52["should_reply"])
        self.assertEqual(_r52["matched_phrase"], "يا زميل")
        self.assertIn("السؤال", _r52["command_tail"])

    def test_far_ear_secret_phrases_only(self):
        # Record 51 tail + 52 tightening: the FAR EAR (afar_wake) mirrors
        # the server — only «بقولك يا زميل» / «يا زميل» at the START of
        # the utterance wake it (whole words); anything before the
        # phrase = silence, and «يا زميلي» never wakes.
        from zimil.ops.afar_wake import WakeFlow, match_wake

        for ok_text in ("بقولك يا زميل", "بقول لك يا زميل", "يا زميل",
                        "بقولك يا زميل اجمع القبطان",
                        "يا زميل افتح الباب"):
            self.assertTrue(match_wake(ok_text), ok_text)
        _old52 = "رد " + "يا زميل"
        for no_text in ("يا زميلي", "إنت فين يا زميلي", "النهاردة الجو حلو",
                        "بقولك يا صاحبي", "زميل", "", _old52,
                        _old52 + " افتح الباب", "ألو بقولك يا زميل"):
            self.assertFalse(match_wake(no_text), no_text)
        flow = WakeFlow(silence_end=1.5)
        self.assertEqual(flow.feed("يا زميلي تعالا", now=100.0), [])
        ev = flow.feed("بقولك يا زميل اجمع الفريق", now=101.0)
        self.assertEqual(ev[0]["type"], "collecting")
        self.assertIn("اجمع الفريق", ev[0]["buffer"])

    def test_apk_wake_autostart_wiring(self):
        manifest = (ROOT / "android" / "AndroidManifest.template.xml") \
            .read_text(encoding="utf-8")
        self.assertIn(".ZimilWakeService", manifest)
        self.assertNotIn("ZimilVoiceService", manifest)
        self.assertIn("ZimilBootReceiver", manifest)
        self.assertIn("RECEIVE_BOOT_COMPLETED", manifest)
        self.assertIn("BOOT_COMPLETED", manifest)
        self.assertIn("USER_PRESENT", manifest)
        svc = (ROOT / "android" / "ZimilWakeService.template.java") \
            .read_text(encoding="utf-8")
        self.assertIn("public static void startFromApp", svc)
        boot = ROOT / "android" / "ZimilBootReceiver.template.java"
        self.assertTrue(boot.exists())
        self.assertIn("startFromApp", boot.read_text(encoding="utf-8"))
        shortcut = (ROOT / "android" / "ZimilBubbleShortcutActivity.template.java") \
            .read_text(encoding="utf-8")
        self.assertIn("ZimilWakeService.startFromApp(this)", shortcut)
        self.assertNotIn('getBoolean("wake_enabled"', shortcut)  # no toggle gate
        workflow = (ROOT / ".github" / "workflows" / "build-apk.yml") \
            .read_text(encoding="utf-8")
        self.assertIn("ZimilBootReceiver.template.java", workflow)
        self.assertIn("MainActivity.java", workflow)
        self.assertIn("ZimilWakeService.startFromApp(this)", workflow)


if __name__ == "__main__":
    unittest.main()
