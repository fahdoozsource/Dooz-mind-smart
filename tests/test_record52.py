"""Record 52 (owner): wake phrases purged to the two secret ones at the
START of the utterance (no trace anywhere); the humanlike AI-tell
analyst; ask-first intake + sandbox-first pipeline; 10 daily
researches into verified memory + GitHub watch with owner-gated
reserve add-ons; ad-block toggle; live pronunciation corrections;
live-users watch inside «المقرّ»; design reference library; browser
eye; whole-project review; HQ (المقرّ) panel wiring."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
_OLD_A = "رد " + "يا زميل"
_OLD_B = "يا زميل" + " رد"


class _FakeMem:
    def __init__(self):
        self.lessons = []

    def search_lessons(self, q, limit=5):
        head = str(q).split()[0] if str(q).split() else ""
        return [l for l in self.lessons if head and head in str(l.get("title") or "")][:limit]

    def save_lesson(self, **kw):
        self.lessons.append(kw)
        return True


class TestWakePurge52(unittest.TestCase):
    def test_start_anchor_both_surfaces(self):
        from zimil.ops.afar_wake import match_wake
        from zimil.voice.wake_intent import check_wake_intent

        for ok in ("بقولك يازميل", "بقولك يا زميل افتح الباب", "بقولك يازميل اعمل كذا"):
            self.assertTrue(check_wake_intent(ok)["should_reply"], ok)
            self.assertTrue(match_wake(ok), ok)
        for no in (_OLD_A, _OLD_A + " افتح الباب", "ألو بقولك يا زميل",
                   "اسمعني يا زميل", "يا زميلي", "إنت فين يا زميلي تعالا",
                   "يا زميل", "يا زميل افتح الباب"):
            self.assertFalse(check_wake_intent(no)["should_reply"], no)
            self.assertFalse(match_wake(no), no)

    def test_no_old_phrase_trace_in_production(self):
        hits = []
        for base in ("zimil", "tools", "ui", "android", "scripts"):
            for p in (ROOT / base).rglob("*"):
                if p.is_file() and p.suffix in (".py", ".js", ".java", ".md", ".html"):
                    text = p.read_text(encoding="utf-8", errors="ignore")
                    if _OLD_A in text or _OLD_B in text:
                        hits.append(str(p.relative_to(ROOT)))
        for name in ("web_app.py", "HANDOFF_PROMPT.md", "CONTINUITY.md"):
            p = ROOT / name
            if p.exists():
                text = p.read_text(encoding="utf-8", errors="ignore")
                if _OLD_A in text or _OLD_B in text:
                    hits.append(name)
        self.assertEqual(hits, [])


class TestHumanlike52(unittest.TestCase):
    AI_TEXT = ("بالإضافة إلى ذلك، يُعدّ هذا المنتج مذهلًا وخارقًا ولا يُصدق. "
               "علاوة على ذلك، من المهم ملاحظة أنه رائع. في الختام، إنه ثوري — حقًا — بلا شك أن.")
    HUMAN_TEXT = ("جربناه النهارده في الشغل وطلع سريع فعلًا. المشكلة كانت في الإعدادات القديمة، "
                  "غيرناها واشتغل على طول. لو احتجت نسخة تانية قولي وأنا أبعتها.")

    def test_ai_text_scores_low_human_high(self):
        from zimil.brain.humanlike import analyze_humanlike

        ai = analyze_humanlike(self.AI_TEXT)
        hu = analyze_humanlike(self.HUMAN_TEXT)
        self.assertLess(ai["human_score"], 70)
        self.assertGreaterEqual(hu["human_score"], 85)
        self.assertTrue(ai["tells"])

    def test_humanize_improves_and_rewrites(self):
        from zimil.brain.humanlike import humanize

        h = humanize(self.AI_TEXT)
        self.assertGreater(h["score_after"], h["score_before"])
        self.assertNotIn("بالإضافة إلى ذلك", h["revised_text"])
        self.assertNotIn("علاوة على ذلك", h["revised_text"])

    def test_code_and_design_tells(self):
        from zimil.brain.humanlike import analyze_humanlike

        code = "\n".join([f"# شرح رقم {i}" for i in range(12)] + ["data = temp", "result = data"])
        r = analyze_humanlike(code, kind="code")
        self.assertTrue(r["tells"])
        d = analyze_humanlike("أي نص", kind="design")
        self.assertTrue(d["design_checklist_ar"])


class TestIntakePipeline52(unittest.TestCase):
    def test_vague_video_asks_first(self):
        from zimil.brain.task_intake import intake_card

        c = intake_card("عايز اعمل فيديو")
        self.assertEqual(c["task_kind"], "video")
        self.assertFalse(c["ready_to_execute"])
        self.assertGreaterEqual(len(c["questions"]), 4)

    def test_detailed_task_ready_and_confirmed_points(self):
        from zimil.brain.task_intake import extract_confirmed_points, intake_card

        long_task = ("عايز اعمل فيديو عن العطور مدته ٣٠ ثانية للإعلانات بصوت بشري وألوان دافئة "
                     "فاخرة وهيتعرض ريلز انستجرام للبنات من ٢٠ ل٣٥ سنة يركز على الفخامة والهدوء "
                     "وبس من غير كلام كتير في النص المكتوب على الشاشة دلوقتي حالا")
        self.assertTrue(intake_card(long_task)["ready_to_execute"])
        pts = extract_confirmed_points("إجاباتي: مدته دقيقة؛ صوت بشري؛ ألوان دافئة")
        self.assertEqual(len(pts), 3)

    def test_pipeline_gates_then_verifies(self):
        from zimil.ops.task_pipeline import run_pipeline

        vague = run_pipeline("عايز اعمل فيديو")
        self.assertEqual(vague["verdict"], "needs_answers")
        self.assertFalse(vague["ready_to_deliver"])
        self.assertIn("أسئلتي", vague["report_ar"])

        ok_runner = lambda cmd: {"ok": True, "ran": True, "sandboxed": True,
                                 "verification_id": "test-sandbox-run-1", "output_ar": "تمام"}
        done = run_pipeline(
            "عايز اعمل فيديو عن العطور مدته دقيقة للإعلانات بصوت بشري وألوان دافئة فاخرة "
            "وهيتعرض ريلز انستجرام ويركز على الفخامة والهدوء من غير كلام كتير على الشاشة",
            verify_cmd="true", output_text=self._clean_text(), runner=ok_runner)
        self.assertTrue(done["ready_to_deliver"], done["report_ar"])

        bad_runner = lambda cmd: {"ok": False, "ran": True, "sandboxed": True,
                                  "verification_id": "test-sandbox-run-2", "output_ar": "خطأ"}
        fix = run_pipeline(
            "عايز اعمل فيديو عن العطور مدته دقيقة للإعلانات بصوت بشري وألوان دافئة فاخرة "
            "وهيتعرض ريلز انستجرام ويركز على الفخامة والهدوء من غير كلام كتير على الشاشة",
            verify_cmd="true", runner=bad_runner)
        self.assertFalse(fix["ready_to_deliver"])
        self.assertEqual(fix["verdict"], "fix_needed")

    def test_pipeline_never_executes_command_without_isolated_runner(self):
        from zimil.ops.task_pipeline import run_pipeline

        detailed = (
            "عايز اعمل فيديو عن العطور مدته دقيقة للإعلانات بصوت بشري وألوان دافئة فاخرة "
            "وهيتعرض ريلز انستجرام ويركز على الفخامة والهدوء من غير كلام كتير على الشاشة"
        )
        result = run_pipeline(detailed, verify_cmd=["touch", "SHOULD_NOT_EXIST"])
        self.assertFalse(result["ready_to_deliver"])
        self.assertFalse(result["verify"]["ran"])
        self.assertFalse(result["verify"]["sandboxed"])
        self.assertTrue(result["verify"]["blocked"])
        self.assertIn("مجلد المشروع", result["verify"]["output_ar"])

    @staticmethod
    def _clean_text():
        return "جربناه النهارده وطلع حلو فعلًا. المشكلة كانت صغيرة وصلحناها واشتغل على طول."


class TestResearch52(unittest.TestCase):
    def setUp(self):
        import zimil.brain.research_watch as rw

        self.rw = rw
        self._td = tempfile.TemporaryDirectory()
        self._old = rw._STATE_FILE
        rw._STATE_FILE = Path(self._td.name) / "research.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.rw._STATE_FILE = self._old
        self._td.cleanup()

    def test_ten_daily_slots_and_auto_fill(self):
        mem = _FakeMem()

        def fetch(topic, term):
            return {"summary_ar": ("شرح موثق كامل عن " + topic + " " + "تفاصيل مفيدة ومدروسة " * 12),
                    "sources": ["https://example.org/src"]}

        r = self.rw.auto_research_today(mem, fetcher=fetch)
        self.assertEqual(r["done_total"], 10)
        self.assertEqual(len(mem.lessons), 10)
        self.assertTrue(all(l["status"] == "verified" for l in mem.lessons))

    def test_conflict_and_nongeneral_wait_for_owner(self):
        mem = _FakeMem()
        topic = "التشفير وحماية الحسابات"
        r1 = self.rw.record_finding(topic, "شرح التشفير المتماثل وغير المتماثل والمفاتيح العامة والخاصة بالتفصيل " * 3,
                                    ["https://example.org/a"], mem=mem)
        self.assertTrue(r1["saved"])
        r2 = self.rw.record_finding(topic, "الطقس النهاردة ممطر وبارد والرياح شديدة من الشمال والغيوم كثيفة فوق البحر " * 3,
                                    ["https://example.org/b"], mem=mem)
        self.assertTrue(r2["needs_owner"])
        self.assertFalse(r2["saved"])
        r3 = self.rw.record_finding("سر المشروع الداخلي", "تفصيل سري طويل عن خطة داخلية لا يجب نشرها للعامة مطلقًا " * 3,
                                    [], mem=mem, general=False)
        self.assertTrue(r3["needs_owner"])
        self.assertEqual(len(mem.lessons), 1)


class TestGithubReserves52(unittest.TestCase):
    def setUp(self):
        import zimil.brain.research_watch as rw

        self.rw = rw
        self._td = tempfile.TemporaryDirectory()
        self._old = rw._STATE_FILE
        rw._STATE_FILE = Path(self._td.name) / "research.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.rw._STATE_FILE = self._old
        self._td.cleanup()

    def test_watch_approve_reserve_suggest(self):
        def gh(q):
            return {"items": [{"full_name": "acme/designkit", "html_url": "https://github.com/acme/designkit",
                               "description": "UI design system for apps", "stargazers_count": 9000,
                               "updated_at": "2026-12-01T00:00:00Z", "license": {"spdx_id": "MIT"}}]}

        w = self.rw.github_watch(gh)
        self.assertEqual(w["new_count"], 1)
        self.assertEqual(w["candidates"][0]["status"], "candidate")
        self.assertEqual(self.rw.status()["reserves"], 0)
        r = self.rw.review_recommendation("designkit", True)
        self.assertEqual(r["status"], "reserve")
        sugg = self.rw.suggest_reserve_for("عايز اظبط تصميم الواجهات")
        self.assertTrue(any(x["name"] == "acme/designkit" for x in sugg))
        act = self.rw.activate_reserve("designkit")
        self.assertTrue(act["ok"])
        rej = self.rw.review_recommendation("designkit", False)
        self.assertEqual(rej["status"], "rejected")


class TestAdblockCorrections52(unittest.TestCase):
    def setUp(self):
        from zimil.ops import adblock
        from zimil.voice import corrections

        self.adblock, self.corr = adblock, corrections
        self._td = tempfile.TemporaryDirectory()
        self._old_a, self._old_c = adblock._STATE_FILE, corrections._STATE_FILE
        adblock._STATE_FILE = Path(self._td.name) / "adblock.json"
        corrections._STATE_FILE = Path(self._td.name) / "corr.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.adblock._STATE_FILE = self._old_a
        self.corr._STATE_FILE = self._old_c
        self._td.cleanup()

    def test_toggle_blocks_only_when_on(self):
        self.assertFalse(self.adblock.should_block("https://doubleclick.net/x")[0])
        self.adblock.set_enabled(True)
        blocked, why = self.adblock.should_block("https://page.doubleclick.net/banner")
        self.assertTrue(blocked, why)
        self.assertFalse(self.adblock.should_block("https://example.com/article")[0])

    def test_browser_check_respects_toggle(self):
        from zimil.ops.browser_check import browser_check

        self.adblock.set_enabled(True)
        called = []
        r = browser_check("https://ads.example.com/vast.xml",
                          fetcher=lambda u: called.append(u) or "<html></html>")
        self.assertTrue(r.get("blocked"))
        self.assertEqual(called, [])

    def test_corrections_learn_and_apply(self):
        mem = _FakeMem()
        parsed = self.corr.parse_correction_request("قول كرسي مش كنبه")
        self.assertEqual(parsed, {"correct": "كرسي", "wrong": "كنبه"})
        r = self.corr.learn_correction(parsed["wrong"], parsed["correct"], mem=mem)
        self.assertTrue(r["ok"])
        self.assertEqual(len(mem.lessons), 1)
        self.assertEqual(self.corr.apply_lexicon("هات الكنبه من هناك"), "هات الكرسي من هناك")
        parsed2 = self.corr.parse_correction_request("كنبه غلط، الصح كرسي")
        self.assertEqual(parsed2["correct"], "كرسي")


class TestUsageHqDesign52(unittest.TestCase):
    def setUp(self):
        from zimil.ops import usage_watch

        self.uw = usage_watch
        self._td = tempfile.TemporaryDirectory()
        self._old = usage_watch._STATE_FILE
        usage_watch._STATE_FILE = Path(self._td.name) / "usage.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.uw._STATE_FILE = self._old
        self._td.cleanup()

    def test_live_summary_places_and_counts(self):
        self.uw.record_event("u1", "كريم", kind="chat", detail_ar="سأل عن الطقس", ip="192.168.1.15", ts=1000.0)
        self.uw.record_event("u1", "كريم", kind="task", detail_ar="طلب ملخص", ip="192.168.1.15", ts=1600.0)
        self.uw.record_event("owner", "المالك", kind="wake", detail_ar="نداء", ip="8.8.8.8", ts=1700.0)
        s = self.uw.live_summary(now=1800.0)
        self.assertEqual(s["active_now_count"], 2)
        karim = next(u for u in s["users"] if u["user_id"] == "u1")
        self.assertEqual(karim["tasks_total"], 2)
        self.assertIn("شبكة محلية", karim["places_ar"][0])
        owner = next(u for u in s["users"] if u["user_id"] == "owner")
        self.assertIn("خارجي", owner["places_ar"][0])

    def test_hq_name_is_almqar(self):
        from zimil.ops.company import snapshot

        self.assertEqual(snapshot()["hq_name_ar"], "المقرّ")
        index = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("🏢 المقرّ", index)
        self.assertLessEqual(index.count("\n"), 998)
        js = (ROOT / "ui" / "zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("_z52wireHq", js)
        self.assertIn("z52-usage-btn", index)

    def test_design_reference_library(self):
        from zimil.ops.design_reference import reference_card, validate_library

        self.assertEqual(validate_library(), [])
        shop = reference_card("عايز اعمل متجر لبيع العطور")
        self.assertEqual(shop["category"], "shop")
        self.assertTrue(shop["palettes"][0]["colors"])
        vid = reference_card("محتاج فيديو اعلاني قصير")
        self.assertEqual(vid["category"], "video")


class TestToolsAndIntents52(unittest.TestCase):
    def test_new_tools_registered(self):
        from tools.builtin import _tool_humanlike_check, register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        self.assertEqual(len(reg._tools), 62)
        for name in ("humanlike_check", "browser_check", "project_review"):
            self.assertIn(name, reg._tools)
        r = _tool_humanlike_check({"text": TestHumanlike52.AI_TEXT}, SimpleNamespace())
        self.assertLess(r["human_score"], 70)

    def test_intake_intent_and_correction_and_humanlike(self):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "mem.sqlite3"
            r = handle_unified_command("عايز اعمل فيديو", db_path=db, channel="web",
                                       user_id="owner", is_owner=True)
            self.assertIsNotNone(r)
            self.assertEqual(r["command"], "task_intake")
            self.assertIn("أسئلتي", r["reply"])

            r2 = handle_unified_command("حلّل الكلام ده: بالإضافة إلى ذلك، يُعدّ هذا رائعًا ومذهلًا بلا شك",
                                        db_path=db, channel="web", user_id="owner", is_owner=True)
            self.assertIsNotNone(r2)
            self.assertEqual(r2["command"], "humanlike")
            self.assertIn("درجة النص", r2["reply"])

            r3 = handle_unified_command("جرب في الساند بوكس: عايز اعمل فيديو", db_path=db, channel="web",
                                        user_id="owner", is_owner=True)
            self.assertIsNotNone(r3)
            self.assertEqual(r3["command"], "task_pipeline")

            r4 = handle_unified_command("فعّل منع الإعلانات", db_path=db, channel="web",
                                        user_id="someone", is_owner=False)
            self.assertIsNotNone(r4)
            self.assertIn("للمالك بس", r4["reply"])


class TestProjectReview52(unittest.TestCase):
    def test_review_clean_on_wake_traces_and_syntax(self):
        from zimil.ops.project_review import review_project

        rep = review_project()
        self.assertEqual(rep["details"]["old_wake_traces"], [])
        self.assertEqual(rep["details"]["syntax_errors"], [])
        self.assertEqual(rep["details"]["app_version_defs"], 1)
        self.assertTrue(rep["app_version"])
        self.assertIn("scope", rep["details"])
        self.assertIn("not_covered", rep["details"]["scope"])
        self.assertTrue(rep["ok"])
        self.assertIn("ليس مراجعة بشرية سطرًا بسطر", rep["report_ar"])


if __name__ == "__main__":
    unittest.main()
