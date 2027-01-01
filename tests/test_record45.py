"""Record 45 (owner corrections batch): repo organization, Sculta 3D
company, per-person names, adaptive personalities, audience semantics,
video knowledge lifecycle, training reports + all-topic daily 10."""
import tempfile
import unittest
from pathlib import Path


class TestRepoOrganization45(unittest.TestCase):
    def test_root_clean_shims_gathered(self):
        root = Path(__file__).resolve().parent.parent
        root_pys = sorted(p.name for p in root.glob("*.py"))
        self.assertEqual(root_pys, ["web_app.py"])
        self.assertFalse((root / "shims").exists())


class TestVideoKnowledge45(unittest.TestCase):
    def setUp(self):
        from zimil.ops import video_steps

        self.vs = video_steps
        self._orig = video_steps._KNOWLEDGE_DIR
        self.td = tempfile.TemporaryDirectory()
        video_steps._KNOWLEDGE_DIR = Path(self.td.name) / "vk"
        self.addCleanup(self._restore)

    def _restore(self):
        self.vs._KNOWLEDGE_DIR = self._orig
        self.td.cleanup()

    def test_segments_saved_named_and_purge_gated(self):
        steps = [
            {"n": 1, "at_s": 0, "until_s": 2, "text": "شاشة البداية اضغط ابدأ", "readable": True},
            {"n": 2, "at_s": 3, "until_s": 5, "text": "شاشة أخرى completely different screen", "readable": False},
        ]
        segs = self.vs.segment_steps(steps, video_stem="clip45")
        self.assertEqual([s["name"] for s in segs], ["clip45-seg1", "clip45-seg2"])
        saved = self.vs.save_video_knowledge("clip45", segs, steps=steps)
        self.assertEqual(len(saved), 2)
        loaded = self.vs.load_video_knowledge("clip45")
        self.assertEqual(len(loaded), 2)
        self.assertFalse(self.vs.knowledge_complete(loaded))
        src = Path(self.td.name) / "clip45.mp4"
        src.write_bytes(b"v" * 500)
        blocked = self.vs.purge_source(src)
        self.assertFalse(blocked["deleted"])
        self.assertTrue(src.exists())
        forced = self.vs.purge_source(src, force=True)
        self.assertTrue(forced["deleted"])
        self.assertFalse(src.exists())
        self.assertEqual(len(self.vs.load_video_knowledge("clip45")), 2)


class TestPerPersonNames45(unittest.TestCase):
    def setUp(self):
        from zimil.memory.router_memory import MemoryStore

        self.td = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(db_path=Path(self.td.name) / "m.sqlite3",
                               md_log_path=Path(self.td.name) / "l.md")
        self.addCleanup(self.td.cleanup)

    def test_each_person_his_own_name_never_confused(self):
        self.assertEqual(self.mem.get_user_name("owner"), "دووز (DooZ)")
        self.assertEqual(self.mem.infer_user_name("u_karim", "أهلًا، اسمي كريم من القاهرة"), "كريم")
        self.assertEqual(self.mem.get_user_name("u_karim"), "كريم")
        self.assertEqual(self.mem.get_user_name("u_other"), "")
        block_k = self.mem.user_name_prompt_block("u_karim")
        self.assertIn("«كريم»", block_k)
        self.assertIn("دووز", block_k)
        block_o = self.mem.user_name_prompt_block("owner")
        self.assertIn("دووز", block_o)
        block_unknown = self.mem.user_name_prompt_block("u_stranger")
        self.assertIn("ما تنادِيهوش باسم", block_unknown)


class TestPersonalities45(unittest.TestCase):
    def test_self_explanatory_names_and_aliases(self):
        from zimil.ops.reply_styles import STYLES, normalize_style

        labels = {v["label_ar"] for v in STYLES.values()}
        self.assertEqual(labels, {"الافتراضي", "الافتراضي المتكيّف",
                                  "صريح من غير مجاملة", "محلّل ذكي", "الودود", "مطبلاتي"})
        self.assertEqual(len(STYLES), 6)
        self.assertEqual(normalize_style("مطبلاتي"), "efficient")
        self.assertEqual(normalize_style("hype"), "efficient")
        self.assertEqual(normalize_style("محلل"), "professional")
        hype = STYLES["efficient"]["directive_ar"]
        self.assertIn("الحقائق", hype)

    def test_adaptive_sixth_learns_profile_over_base(self):
        from zimil.ops.reply_styles import ReplyPrefs

        with tempfile.TemporaryDirectory() as td:
            prefs = ReplyPrefs(Path(td) / "p.json")
            prefs.set("dual", style="adaptive")
            block = prefs.prompt_block("dual", "- [style] dialect: مصري مختصر")
            self.assertIn("الافتراضي المتكيّف", block)
            self.assertIn("مصري مختصر", block)
            self.assertIn("الشخصية العامة الأساسية", block)

    def test_owner_profile_is_not_injected_into_fixed_styles(self):
        from zimil.ops.reply_styles import ReplyPrefs

        with tempfile.TemporaryDirectory() as td:
            prefs = ReplyPrefs(Path(td) / "p.json")
            prefs.set("owner-id", style="default")
            block = prefs.prompt_block("owner-id", owner_profile="OWNER_ONLY_PROFILE", is_owner=True)
            self.assertNotIn("OWNER_ONLY_PROFILE", block)
            prefs.set("owner-id", style="adaptive")
            adaptive = prefs.prompt_block("owner-id", owner_profile="OWNER_ONLY_PROFILE", is_owner=True)
            self.assertIn("OWNER_ONLY_PROFILE", adaptive)


class TestAudienceSemantics45(unittest.TestCase):
    def test_user_means_owner_first(self):
        from zimil.studio import tools_radar

        gate = tools_radar.request_tool("ffmpeg")
        self.assertTrue(gate["needs_audience"])
        self.assertIn("الأول الأساسي", gate["question_ar"])
        chosen = tools_radar.request_tool("ffmpeg", audience="للمستخدم")
        self.assertEqual(chosen["audience"], "all")
        self.assertTrue(chosen["includes_owner"])


class TestTraining45(unittest.TestCase):
    def test_daily_ten_cover_all_topics(self):
        from zimil.ops import training_lab as tl

        topics = tl.all_topics()
        for t in ("programming", "security", "general", "math", "science", "languages", "arabic"):
            self.assertIn(t, topics)
        first10 = [s["skill"] for s in tl.mixed_topic_order(200)[:10]]
        self.assertEqual(set(topics) - set(first10), set())

    def test_self_evaluation_grades(self):
        from zimil.ops import training_lab as tl

        self.assertEqual(tl.self_evaluation(95, {"accuracy_pct": 90})["grade"], "strong")
        self.assertEqual(tl.self_evaluation(70, {})["grade"], "medium")
        self.assertEqual(tl.self_evaluation(30, {})["grade"], "weak")

    def test_detailed_report_after_training(self):
        from zimil.ops import training_lab as tl

        fake_fetch = lambda u, timeout=15: (  # noqa: E731
            "Q1. What is 2+2?\nA. 3\nB. 4\nAnswer: B\n"
            "Q2. Color of the sky?\nA. Blue\nB. Green\nAnswer: A")
        r = tl.run_training(skill="programming", url="https://x.test/p",
                            fetch_fn=fake_fetch, auto_search=False)
        self.assertTrue(r["ok"])
        self.assertIn("التقرير المفصّل", r["report_ar"])
        self.assertIn("المشاكل اللي قابلتها", r["report_ar"])
        self.assertIn("الحلول", r["report_ar"])
        self.assertIn("الطريقة اللي اشتغلت بيها", r["report_ar"])
        self.assertIn("تقييم زميل لنفسه", r["report_ar"])
        self.assertIn(r["self_evaluation"]["grade"], ("strong", "medium", "weak"))


class TestCompany3d45(unittest.TestCase):
    def test_office_script_and_build_cache(self):
        from zimil.ops import company3d

        emps = [{"id": f"a{i}"} for i in range(20)]
        script = company3d.office_script(emps)
        self.assertIn("e00_body", script)
        self.assertIn("e00_head", script)
        self.assertIn("e19_body", script)
        self.assertIn("a19_body", script)
        self.assertIn("sandbox_bench0", script)
        self.assertNotIn("\nscene = ", "\n" + script)
        self.assertEqual(script, company3d.office_script(emps))

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            orig = (company3d._DIR, company3d._SCRIPT, company3d._GLB,
                    company3d._PNG, company3d._META)
            company3d._DIR = base
            company3d._SCRIPT = base / "office.sculta"
            company3d._GLB = base / "office.glb"
            company3d._PNG = base / "office.png"
            company3d._META = base / "office.json"
            try:
                class FakeRes:
                    returncode = 0
                    stdout = "OK parts=1"
                    stderr = ""

                def fake_runner(args, timeout=None):
                    Path(args[args.index("--out") + 1]).write_bytes(b"glb")
                    Path(args[args.index("--render") + 1]).write_bytes(b"png")
                    return FakeRes()

                st = company3d.build_office(runner_fn=fake_runner)
                self.assertTrue(st["available"])
                st2 = company3d.build_office(runner_fn=fake_runner)
                self.assertTrue(st2.get("cached"))
            finally:
                (company3d._DIR, company3d._SCRIPT, company3d._GLB,
                 company3d._PNG, company3d._META) = orig


class TestWakeNames45(unittest.TestCase):
    def test_greeting_per_person(self):
        from zimil.ops.afar_wake import GREETING_AR, WakeFlow, greeting_for

        self.assertEqual(greeting_for(""), GREETING_AR)
        self.assertEqual(greeting_for("دووز"), GREETING_AR)
        karim = greeting_for("كريم")
        self.assertIn("كريم", karim)
        self.assertNotIn("يا دووز", karim)
        flow = WakeFlow(user_name_ar="كريم")
        flow.feed("بقولك يا زميل", 100.0)
        evs = flow.tick(200.0)
        self.assertEqual(evs[0]["type"], "greeting_needed")
        self.assertIn("كريم", evs[0]["text"])


class TestSeeds45(unittest.TestCase):
    def test_fortyfour_with_new_strict_rules(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            self.assertEqual(store.ensure_defaults(), 64)
            titles = " ".join(r["title"] for r in store.list_rules())
            for needle in ("روابط النسخة المحدّثة", "«للمستخدم» معناها المالك",
                           "خلط الأسماء", "يُحفظ مسمّيًا", "تقرير مفصّل", "كل الموضوعات"):
                self.assertIn(needle, titles)


if __name__ == "__main__":
    unittest.main()
