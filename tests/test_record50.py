"""Record 50 (owner): strict wake word («بقولك يا زميل»/«يا زميل» only,
collect-until-silence), ي/ى orthography seed (48 rules), bluetooth +
Wi-Fi-Direct bridge modes, local Qwen (Ollama) catalog, ZiMiL's own
knowledge-first answering, runtime company seat hide/show, project
previews (see/interact/revise BEFORE final approval) + tool, real
design screenshots for the design reviewer."""
import struct
import tempfile
import unittest
from pathlib import Path


def _png_bytes(w: int, h: int) -> bytes:
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
            + struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00"
            + b"\x00" * 32)


class TestWakeStrict50(unittest.TestCase):
    def test_far_flow_wake_collect_silence(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow(wake_timeout=4.0, silence_end=1.5)
        # random speech WITHOUT the secret words: total silence
        self.assertEqual(flow.feed("النهاردة الجو حلو اوي", 100.0), [])
        # secret word alone: woke, waiting
        ev = flow.feed("بقولك يا زميل", 101.0)
        self.assertEqual(ev[0]["type"], "woke")
        # owner keeps talking: collecting
        ev = flow.feed("اجمعلي القبطان والمفتّش بقاعة الاجتماعات", 102.0)
        self.assertEqual(ev[0]["type"], "collecting")
        # still talking soon after: no premature answer
        self.assertEqual(flow.tick(102.5), [])
        # silence 1.5s: command ready with the full buffer
        ev = flow.tick(103.6)
        self.assertEqual(ev[0]["type"], "command_ready")
        self.assertIn("القبطان", ev[0]["text"])

    def test_wake_only_then_silence_greets(self):
        from zimil.ops.afar_wake import WakeFlow

        flow = WakeFlow(wake_timeout=4.0, silence_end=1.5)
        flow.feed("بقولك يا زميل", 200.0)  # 53: the ONE call
        self.assertEqual(flow.tick(202.0), [])
        ev = flow.tick(204.5)
        self.assertEqual(ev[0]["type"], "greeting_needed")
        self.assertIn("تحت أمرك", ev[0]["text"])

    def test_ui_wake_strict_and_silence_collection(self):
        js = (Path(__file__).resolve().parent.parent / "ui" / "zimil-v2.js") \
            .read_text(encoding="utf-8")
        self.assertIn("_z47wakeFlush", js)
        self.assertIn("setTimeout(_z47wakeFlush, 1500)", js)
        self.assertIn("_z47wakeArmed", js)
        self.assertIn("z50-pv-refresh", js)     # preview panel
        self.assertIn("zgh-shortcuts", js)      # GitHub shortcuts
        self.assertIn("_z50checkKrombo", js)    # Krombo report surfacing


class TestOrthographyAndBridges50(unittest.TestCase):
    def test_seed_48_teaches_yaa_and_alf_maqsura(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            store.ensure_defaults()
            rules = store.list_rules()
            self.assertEqual(len(rules), 57)  # 56  # 55  # 54  # 52: +ask-first seed
            seed = [r for r in rules if "الألف المقصورة" in str(r.get("title") or "")]
            self.assertEqual(len(seed), 1)
            self.assertIn("المعنى مش على الرسم", seed[0]["body"] + seed[0]["title"])

    def test_bluetooth_and_wifi_direct_modes(self):
        from zimil.ops.device_link import BRIDGE_MODES_AR

        self.assertIn("bluetooth", BRIDGE_MODES_AR)
        self.assertIn("wifi_direct", BRIDGE_MODES_AR)
        self.assertIn("بلوتوث", BRIDGE_MODES_AR["bluetooth"])
        self.assertIn("واي فاي دايركت", BRIDGE_MODES_AR["wifi_direct"])

    def test_local_qwen_ollama_catalog(self):
        from zimil.core.config import DEFAULT_MODEL_CATALOG, infer_provider

        self.assertEqual(infer_provider("ollama/qwen2.5:7b"), "ollama")
        ids = [m["id"] for m in DEFAULT_MODEL_CATALOG]
        self.assertIn("ollama/qwen2.5:7b", ids)
        self.assertIn("ollama/qwen2.5:3b", ids)


class TestKnowledgeBrain50(unittest.TestCase):
    def test_answers_only_from_verified_memory(self):
        from zimil.brain.knowledge_brain import answer_from_knowledge
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            mem = MemoryStore(db_path=Path(td) / "m.sqlite3",
                              md_log_path=Path(td) / "l.md")
            mem.save_lesson("bug", "إصلاح خطأ تسجيل الدخول عند انقطاع النت",
                            "انقطاع الشبكة بيوقف الجلسة",
                            "أعد المحاولة بعد ٣ ثوانٍ مع حفظ الجلسة محليًا",
                            status="verified")
            mem.save_lesson("bug", "درس لسه معلّق عن الطقس",
                            "سبب", "حل", status="candidate")
            ans = answer_from_knowledge(
                "ايه حل مشكلة انقطاع النت عند تسجيل الدخول؟", mem)
            self.assertIsNotNone(ans)
            self.assertTrue(ans["from_memory_only"])
            self.assertIn("تسجيل الدخول", ans["answer_ar"])
            # unrelated question: no invention
            self.assertIsNone(answer_from_knowledge("ايه اخبار الطقس بكره؟", mem))

    def test_chat_trigger_from_memory_only(self):
        from zimil.memory.router_memory import MemoryStore
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "m.sqlite3"
            mem = MemoryStore(db_path=db, md_log_path=Path(td) / "l.md")
            mem.save_lesson("bug", "إصلاح خطأ تسجيل الدخول عند انقطاع النت",
                            "انقطاع الشبكة بيوقف الجلسة",
                            "أعد المحاولة بعد ٣ ثوانٍ مع حفظ الجلسة محليًا",
                            status="verified")
            r = handle_unified_command(
                "من ذاكرتك، ايه حل مشكلة انقطاع النت عند تسجيل الدخول؟",
                db_path=db, channel="test", is_owner=True)
            self.assertIsNotNone(r)
            self.assertTrue(r.get("from_memory_only"))
            self.assertIn("ذاكرتي الموثّقة", r["reply"])


class TestCompanySeats50(unittest.TestCase):
    def setUp(self):
        import zimil.ops.company as comp

        self.comp = comp
        self._td = tempfile.TemporaryDirectory()
        self._old_hidden = comp._HIDDEN_FILE
        self._old_path = comp._DEFAULT._path
        comp._HIDDEN_FILE = Path(self._td.name) / "hidden.json"
        comp._DEFAULT._path = Path(self._td.name) / "perf.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.comp._HIDDEN_FILE = self._old_hidden
        self.comp._DEFAULT._path = self._old_path
        self._td.cleanup()

    def test_hide_show_seat_keeps_everything_else(self):
        snap0 = self.comp.snapshot()
        self.assertEqual(snap0["total"], 25)  # 53: +humaneditor/animalinguist
        r = self.comp.set_agent_hidden("krombo", True)
        self.assertTrue(r["ok"])
        snap1 = self.comp.snapshot()
        self.assertEqual(snap1["total"], 24)  # 53: 25-1 hidden
        self.assertEqual(snap1["hidden_offices"], ["krombo"])
        self.assertNotIn("krombo", {e["id"] for e in snap1["employees"]})
        # unknown agent cannot be hidden
        self.assertFalse(self.comp.set_agent_hidden("nobody", True)["ok"])
        self.comp.set_agent_hidden("krombo", False)
        self.assertEqual(self.comp.snapshot()["total"], 25)  # 53

    def test_seat_by_chat_gates(self):
        from zimil.web.unified_commands import _company_seat_intent

        ok = _company_seat_intent("شيل مكتب المفتّش كرومبو من الشركة",
                                  channel="t", is_owner=True, voice_verified=None)
        self.assertEqual(ok["action"], "hidden")
        back = _company_seat_intent("رجّع مكتب المفتّش كرومبو لمكانه",
                                    channel="t", is_owner=True, voice_verified=None)
        self.assertEqual(back["action"], "shown")
        guest = _company_seat_intent("شيل مكتب المفتّش كرومبو من الشركة",
                                     channel="t", is_owner=False, voice_verified=None)
        self.assertIn("للمالك بس", guest["reply"])
        novoice = _company_seat_intent("شيل مكتب المفتّش كرومبو من الشركة",
                                       channel="t", is_owner=True, voice_verified=False)
        self.assertIn("مش صوت المالك", novoice["reply"])


class TestProjectsPreview50(unittest.TestCase):
    def setUp(self):
        from zimil.ops import projects as pr

        self.pr = pr
        self._td = tempfile.TemporaryDirectory()
        self._old_index = pr._INDEX_FILE
        self._old_dir = pr._DIR
        pr._INDEX_FILE = Path(self._td.name) / "projects.json"
        pr._DIR = Path(self._td.name) / "previews"
        self.addCleanup(self._restore)

    def _restore(self):
        self.pr._INDEX_FILE = self._old_index
        self.pr._DIR = self._old_dir
        self._td.cleanup()

    def test_lifecycle_preview_revise_approve(self):
        r = self.pr.create_preview("موقع دكتور", "site",
                                   "<html><body>نسخة أولى</body></html>", "owner")
        self.assertTrue(r["ok"])
        pid = r["project"]["id"]
        self.assertEqual(r["project"]["status"], "preview")
        got = self.pr.get_project(pid)
        self.assertIn("نسخة أولى", got["html"])
        rev = self.pr.revise_project(pid, "<html><body>نسخة تانية</body></html>")
        self.assertEqual(rev["project"]["version"], 2)
        self.assertEqual(rev["project"]["status"], "preview")
        app = self.pr.approve_project(pid)
        self.assertEqual(app["project"]["status"], "approved")
        # access rules: owner sees all, creator own, strangers nothing
        self.assertTrue(self.pr.can_access(got["project"], "anyone", True))
        self.assertTrue(self.pr.can_access(got["project"], "owner", False))
        self.assertFalse(self.pr.can_access(got["project"], "stranger", False))
        self.assertEqual(len(self.pr.list_projects("owner")), 1)
        self.assertEqual(self.pr.list_projects("stranger"), [])
        # empty preview is rejected honestly
        self.assertFalse(self.pr.create_preview("فاضي", "site", "   ", "owner")["ok"])

    def test_tool_creates_preview(self):
        from types import SimpleNamespace

        from tools.builtin import _tool_project_preview

        ctx = SimpleNamespace(user_id="someuser")
        res = _tool_project_preview(
            {"title_ar": "لعبة طيران", "kind": "game",
             "html": "<html><body>طيارة</body></html>"}, ctx)
        self.assertTrue(res["ok"])
        self.assertIn("معاينة المشاريع", res["note_ar"])
        mine = self.pr.list_projects("someuser")
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["kind"], "game")


class TestDesignShots50(unittest.TestCase):
    def test_capture_and_inventory_with_fake_browser(self):
        from zimil.ops.design_shots import capture_screenshots, png_size

        def fake_runner(browser, url, path, w, h):
            Path(path).write_bytes(_png_bytes(w, h))
            return True

        with tempfile.TemporaryDirectory() as td:
            out = capture_screenshots("http://127.0.0.1:8765/", td,
                                      runner_fn=fake_runner)
            self.assertTrue(out["ok"])
            self.assertEqual(len(out["shots"]), 3)
            mobile = next(s for s in out["shots"] if s["name"] == "mobile")
            self.assertEqual((mobile["width"], mobile["height"]), (414, 896))
            self.assertEqual(png_size(Path(mobile["path"])), (414, 896))
            # audit picks the shots up and mentions them
            from zimil.ops.design_audit import audit_design

            res = audit_design(shots_dir=Path(td))
            self.assertIsNotNone(res["screenshots"])
            self.assertEqual(res["screenshots"]["count"], 3)
            self.assertIn("لقطات حقيقية", res["report_ar"])

    def test_no_browser_is_honest(self):
        import zimil.ops.design_shots as ds

        old = ds.find_browser
        ds.find_browser = lambda: ""
        try:
            with tempfile.TemporaryDirectory() as td:
                out = ds.capture_screenshots("http://127.0.0.1:8765/", td)
            self.assertFalse(out["available"])
            self.assertIn("كروم", out["note_ar"])
        finally:
            ds.find_browser = old


if __name__ == "__main__":
    unittest.main()
