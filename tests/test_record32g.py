"""Record 32g: refined triple-review seeds (self-edit owner-only + any-task),
reports-privacy rule, bot /digest+/notify owner commands, memory mirror
edit/delete, task-start git snapshot, post-edit verify hook, office +
lecture tools, and the Java wake/bubble native layer."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OLD_TRIPLE_BODY = (
    "قبل وبعد أي تعديل على المشروع نفسه يطلبه المالك (أي مهمة أو تعديل): "
    "مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً أمراً — ثلاث مرات قبل "
    "التعديل وثلاث مرات بعده. الهدف صريح: صفر أخطاء ومشاكل. أي خطأ يُكتشف في "
    "المراجعة يُبلَّغ ويُصلح فوراً قبل إكمال أي عمل فوقه. قاعدة صارمة جداً من المالك."
)
OLD_KNOWS_BODY = (
    "زميل يعرف كل شيء: كل المعلومات والقواعد والأوامر، وكل ما تحدثنا فيه، "
    "واقتراحات المساعد، والتعديلات، والمشاكل التي واجهتنا وحلولها — لا ينقصه "
    "شيء. أي معلومة أو قرار أو مشكلة وحل جديد يُحفظ فوراً في ذاكرة زميل "
    "وقواعده أثناء الحديث، وتُحدَّث المعرفة الشاملة مع كل دفعة. قاعدة صارمة من المالك."
)


class TestRefinedSeeds(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.web.rules_guard import RulesStore

        self.rules = RulesStore(db_path=str(Path(self.tmp.name) / "mem.sqlite3"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_ten_seeds_split_triple_and_privacy(self) -> None:
        self.assertEqual(self.rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)  # 33: +ask-owner-first seed
        self.assertEqual(self.rules.ensure_defaults(), 0)
        by_title = {str(r.get("title") or ""): r for r in self.rules.list_rules()}
        a1 = by_title["قاعدة صارمة: مراجعة ثلاثية عند تعديل زميل لنفسه (للمالك فقط)"]
        a2 = by_title["قاعدة صارمة: مراجعة ثلاثية لأي مهمة مطلوبة قبل وبعد تنفيذها"]
        self.assertEqual(a1["audience"], "owner")  # self-edit: owner-only strict
        self.assertEqual(a2["audience"], "all")  # any requested task: everyone
        self.assertIn("قاعدة صارمة: تقارير الشغل للمالك فقط — ممنوع النشر العام", by_title)
        users = self.rules.active_prompt_block(audience="all")
        self.assertIn("أي مهمة يطلبها المالك أو أي مستخدم", users)
        self.assertNotIn("هيعدّل في نفسه", users)
        self.assertNotIn("تقارير التطوير والتعديلات الداخلية", users)
        owner = self.rules.active_prompt_block(audience="owner", max_chars=30000)
        self.assertIn("هيعدّل في نفسه", owner)
        self.assertIn("تقارير التطوير والتعديلات الداخلية", owner)

    def test_seed_upgrade_old_db(self) -> None:
        # simulate a 32f-era phone DB with the shipped seed bodies
        self.rules.create(
            OLD_TRIPLE_BODY,
            title="قاعدة صارمة: مراجعة ثلاثية قبل وبعد أي تعديل على المشروع",
            category="جودة الكود", audience="all", source="owner-default",
        )
        self.rules.create(
            OLD_KNOWS_BODY,
            title="قاعدة صارمة: زميل يعرف كل شيء",
            category="الذاكرة والتعلم", audience="all", source="owner-default",
        )
        self.rules.create(
            "نسخة المالك الخاصة — لا تلمسها الترقية",
            title="قاعدة صارمة: زميل يعرف كل شيء",
            category="الذاكرة والتعلم", audience="all", source="owner-default",
        )
        self.rules.ensure_defaults()
        titles = {str(r.get("title") or "") for r in self.rules.list_rules()}
        self.assertNotIn("قاعدة صارمة: مراجعة ثلاثية قبل وبعد أي تعديل على المشروع", titles)
        self.assertIn("قاعدة صارمة: مراجعة ثلاثية عند تعديل زميل لنفسه (للمالك فقط)", titles)
        bodies = " ".join(str(r.get("body") or "") for r in self.rules.list_rules())
        self.assertIn("سببها وإصلاحها", bodies)  # knows-everything upgraded
        self.assertIn("نسخة المالك الخاصة — لا تلمسها الترقية", bodies)  # custom kept
        self.assertEqual(self.rules.ensure_defaults(), 0)


class TestOwnerBotCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.web.digest_reports import DigestStore
        from zimil.web.rules_guard import OwnerNotifyStore

        self.db = str(Path(self.tmp.name) / "mem.sqlite3")
        DigestStore(self.db).save_report(
            title="تقرير المشروع الدوري — 2026-12-24 02:00",
            body="ملخص الفترة التجريبي 32g", period_start=0, period_end=1, stats={},
        )
        OwnerNotifyStore(Path(self.db)).create(title="تنبيه 32g", body="x", kind="ask", chat_id="o")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_digest_and_notify_owner_only(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        own = handle_unified_command("/digest", db_path=self.db, channel="telegram", user_id="1", is_owner=True)
        self.assertIn("ملخص الفترة التجريبي 32g", own["reply"])
        own_n = handle_unified_command("/notify", db_path=self.db, channel="telegram", user_id="1", is_owner=True)
        self.assertIn("تنبيه 32g", own_n["reply"])
        for cmd in ("/digest", "/notify"):
            stranger = handle_unified_command(cmd, db_path=self.db, channel="telegram", user_id="2", is_owner=False)
            self.assertTrue(stranger["reply"].endswith("للمالك فقط."), cmd)


class TestMemoryMirrorStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.memory.router_memory import MemoryStore

        self.mem = MemoryStore(
            db_path=Path(self.tmp.name) / "m.sqlite3",
            md_log_path=Path(self.tmp.name) / "d.md",
        )
        self.mem.save_lesson(kind="knowledge", title="درس مرآة تجريبي فريد", root_cause="سبب", fix="حل أول", status="verified", tags="demo")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_update_and_delete_lesson(self) -> None:
        rows = self.mem.search_lessons("مرآة تجريبي فريد", limit=5)
        self.assertEqual(len(rows), 1)
        lid = int(rows[0]["id"])
        upd = self.mem.update_lesson(lid, fix="حل معدّل", tags="demo,mirror")
        self.assertEqual(upd["fix"], "حل معدّل")
        self.assertIn("mirror", upd.get("tags") or "")
        # untouched fields stay
        self.assertEqual(upd["title"], "درس مرآة تجريبي فريد")
        self.assertIsNone(self.mem.update_lesson(999999, fix="x"))
        self.assertTrue(self.mem.delete_lesson(lid))
        self.assertFalse(self.mem.delete_lesson(lid))


class TestTaskSnapshot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.ops.task_state import CheckpointStore

        self.store = CheckpointStore(db_path=Path(self.tmp.name) / "t.sqlite3")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_snapshot_on_insert_kept_on_update(self) -> None:
        self.store.save(chat_id="c1", user_id="owner", prompt="مهمة", steps=[{"step": "بحث"}])
        snap = json.loads(self.store.get_active("c1")["snapshot_json"])
        self.assertIn("git", snap)
        self.store.save(chat_id="c1", user_id="owner", prompt="مهمة", steps=[{"step": "تنفيذ"}])
        snap2 = json.loads(self.store.get_active("c1")["snapshot_json"])
        self.assertEqual(snap, snap2)
        self.store.save(chat_id="c2", user_id="owner", prompt="مهمة", snapshot={"git": True, "head": "abc1234"})
        self.assertEqual(json.loads(self.store.get_active("c2")["snapshot_json"])["head"], "abc1234")

    def test_old_schema_migration(self) -> None:
        import sqlite3

        from zimil.ops.task_state import CheckpointStore

        db = Path(self.tmp.name) / "old.sqlite3"
        conn = sqlite3.connect(str(db))
        conn.execute(
            "CREATE TABLE task_checkpoints (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "chat_id TEXT NOT NULL, user_id TEXT NOT NULL DEFAULT '', prompt TEXT NOT NULL DEFAULT '', "
            "steps_json TEXT NOT NULL DEFAULT '[]', note TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'paused', created_at REAL NOT NULL, updated_at REAL NOT NULL)"
        )
        conn.commit()
        conn.close()
        store = CheckpointStore(db_path=db)
        store.save(chat_id="cx", user_id="owner", prompt="قديمة")
        self.assertIn("ts", json.loads(store.get_active("cx")["snapshot_json"]))


class TestBuiltinTools32g(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from tools.registry import ToolContext, build_default_registry

        cls.reg = build_default_registry()
        cls.ctx = ToolContext(user_role="owner", allow_write=True)

    def test_registry_intact_with_new_tools(self) -> None:
        names = {t["name"] for t in self.reg.list_tools()}
        for expected in ("create_office_document", "lecture_to_questions",
                         "generate_image", "generate_video", "github_branch_write", "sandbox_verify"):
            self.assertIn(expected, names)
        self.assertEqual(len(names), 62)  # 52: +humanlike_check/browser_check/project_review  # 51: +agent_move  # 50: +project_preview  # 39: +sandbox_profiles/credential/knowledge/router  # 36: +firecrawl_scrape

    def test_lecture_to_questions(self) -> None:
        text = (
            "التمثيل الضوئي هو العملية التي تستخدم فيها النباتات ضوء الشمس لتحويل ثاني أكسيد الكربون والماء إلى أكسجين وجلوكوز. "
            "تحدث عملية التمثيل الضوئي داخل البلاستيدات الخضراء التي تحتوي على صبغة الكلوروفيل الخضراء. "
            "ينتج عن التمثيل الضوئي الأكسجين الذي ينطلق في الهواء وتستخدمه الكائنات الحية في التنفس. "
            "العوامل المؤثرة في التمثيل الضوئي هي شدة الضوء وتركيز ثاني أكسيد الكربون ودرجة الحرارة وتوفر الماء."
        )
        res = self.reg.execute("lecture_to_questions", {"text": text}, self.ctx)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["key_terms"])
        self.assertGreaterEqual(len(res["flashcards"]), 3)
        self.assertTrue(res["voice_text"].startswith("ملخص سريع"))
        bad = self.reg.execute("lecture_to_questions", {"text": "قصير"}, self.ctx)
        self.assertFalse(bad["ok"])

    def test_office_document_contract(self) -> None:
        res = self.reg.execute(
            "create_office_document",
            {"format": "docx", "title": "اختبار 32g", "content": "# عنوان\nفقرة"},
            self.ctx,
        )
        if importlib.util.find_spec("docx") is None:
            self.assertFalse(res["ok"])
            self.assertIn("pip install python-docx", res.get("install") or "")
        else:
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["path"]).is_file())
            self.assertGreater(Path(res["path"]).stat().st_size, 1000)

    def test_post_edit_verify_hook(self) -> None:
        from tools.builtin import _post_edit_verify

        self.assertTrue(_post_edit_verify(Path("x.py"), "def a():\n    return 1\n")["ok"])
        bad = _post_edit_verify(Path("x.py"), "def a(:\n")
        self.assertFalse(bad["ok"])
        dup = _post_edit_verify(Path("x.py"), "def a():\n    return 1\n\ndef a():\n    return 2\n")
        self.assertFalse(dup["ok"])
        self.assertIn("مكررة", dup["problems"][0])


class TestWakeNativeLayer(unittest.TestCase):
    def test_java_templates_and_workflow(self) -> None:
        self.assertTrue((ROOT / "android/ZimilWakeService.template.java").is_file())
        self.assertTrue((ROOT / "android/ZimilAccessibilityService.template.java").is_file())
        self.assertFalse((ROOT / "android/ZimilWakeService.template.kt").exists())
        self.assertFalse((ROOT / "android/ZimilAccessibilityService.template.kt").exists())
        wake = (ROOT / "android/ZimilWakeService.template.java").read_text(encoding="utf-8")
        self.assertIn("/api/wake/check", wake)
        self.assertIn("/api/bubble/action", wake)
        self.assertIn("FOREGROUND_SERVICE_TYPE_MICROPHONE", wake)
        bubble = (ROOT / "android/ZimilBubbleService.template.java").read_text(encoding="utf-8")
        self.assertIn("الاستماع لندائي", bubble)
        self.assertIn("ZimilWakeService", bubble)
        wf = (ROOT / ".github/workflows/build-apk.yml").read_text(encoding="utf-8")
        self.assertIn("ZimilWakeService.template.java", wf)
        self.assertNotIn("template.kt", wf)

    def test_wake_server_gate(self) -> None:
        from zimil.voice.wake_intent import check_wake_intent, evaluate_wake_intent

        hit = evaluate_wake_intent("بقولك يا زميل، عندي سؤال")
        self.assertTrue(hit["should_reply"])
        quiet = evaluate_wake_intent("إنت فين يا زميلي")
        self.assertFalse(quiet["should_reply"])
        res = check_wake_intent("بقولك يا زميل بسرعة")
        self.assertTrue(res["should_reply"])

    def test_ui_wiring(self) -> None:
        index = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        self.assertIn('id="zimil-wake-enable"', index)
        self.assertIn('data-ztab="memory"', index)
        js = (ROOT / "ui/zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("data-zruleedit", js)
        self.assertIn("/api/memory/edit", js)
        self.assertIn("/api/memory/delete", js)
        self.assertIn("zimil-wake-enable", js)


if __name__ == "__main__":
    unittest.main()
