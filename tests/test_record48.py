"""Record 48: CI git-status robustness, Telegram owner write, rules
Q&A/edit from chat, phone voice intents, rare findings, weekly review,
penalty expiry + reduction, second captain (المايسترو) + zones, devices
v2 (serial, command queue, one-way control), voice palette, design seed."""
import tempfile
import unittest
from pathlib import Path


class TestCiGitStatus48(unittest.TestCase):
    def test_status_reports_not_crashes_without_git(self):
        from zimil.core import config as _cfg
        from tools.builtin import _tool_github_status
        from zimil.memory.router_memory import ToolContext

        old = _cfg.BASE_DIR
        with tempfile.TemporaryDirectory() as td:
            _cfg.BASE_DIR = Path(td)
            try:
                res = _tool_github_status({}, ToolContext(source="web", user_id="owner"))
            finally:
                _cfg.BASE_DIR = old
        self.assertTrue(res["ok"])
        self.assertFalse(res["git_available"])


class TestTelegramWrite48(unittest.TestCase):
    def test_owner_telegram_can_write(self):
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn("allow_write=bool(tg_is_owner)", src)


class TestRulesChat48(unittest.TestCase):
    def setUp(self):
        from zimil.web.rules_guard import RulesStore

        self._td = tempfile.TemporaryDirectory()
        self.db = Path(self._td.name) / "m.sqlite3"
        self.store = RulesStore(self.db)
        self.store.create("الوكيل يروح مكتب زميله يطلب مساعدة",
                          title="زيارات الوكلاء", audience="owner")

    def tearDown(self):
        self._td.cleanup()

    def test_query_edit_delete_from_chat(self):
        from zimil.web.unified_commands import handle_unified_command as huc

        q = huc("فيه قاعدة عن زيارات الوكلاء؟", db_path=self.db, is_owner=True)
        self.assertEqual(q["command"], "rules_chat")
        self.assertGreaterEqual(q["hits"], 1)
        e = huc("عدّل القاعدة زيارات الوكلاء وخليها: الزيارة مسجلة دايمًا",
                db_path=self.db, is_owner=True)
        self.assertEqual(e["action"], "updated")
        a = huc("ضيف قاعدة جديدة: التعديل بعد موافقة المالك",
                db_path=self.db, is_owner=True, channel="telegram")
        self.assertEqual(a["action"], "created")
        d = huc("احذف القاعدة التعديل بعد موافقة المالك",
                db_path=self.db, is_owner=True, channel="telegram")
        self.assertEqual(d["action"], "deleted")

    def test_guest_blocked_and_bad_voice_blocked(self):
        from zimil.web.unified_commands import handle_unified_command as huc

        g = huc("احذف القاعدة زيارات الوكلاء", db_path=self.db, is_owner=False)
        self.assertIn("للمالك بس", g["reply"])
        v = huc("احذف القاعدة زيارات الوكلاء", db_path=self.db,
                is_owner=True, voice_verified=False)
        self.assertIn("مش صوت المالك", v["reply"])
        # rule survived
        self.assertTrue(self.store.list_rules())


class TestPhoneIntents48(unittest.TestCase):
    def setUp(self):
        from zimil.ops import phone_actions as pa

        self.pa = pa
        self._td = tempfile.TemporaryDirectory()
        self.db = Path(self._td.name) / "p.sqlite3"

    def tearDown(self):
        self._td.cleanup()

    def test_platform_searches_and_gates(self):
        r = self.pa.execute_phone_intent(self.db, "owner", "دور في يوتيوب عن الحرب العالمية الثانية", dry_run=True)
        self.assertTrue(r["needs_permission"])
        self.pa.set_phone_permission(self.db, "owner", "apps_browser", "granted")
        r = self.pa.execute_phone_intent(self.db, "owner", "دور في يوتيوب عن الحرب العالمية الثانية", dry_run=True)
        self.assertEqual(r["action"], "platform_search")
        self.assertIn("youtube.com/results", r["url"])
        r = self.pa.execute_phone_intent(self.db, "owner", "ابحث في الفيسبوك عن جروبات السيارات", dry_run=True)
        self.assertIn("facebook.com/search/groups", r["url"])
        r = self.pa.execute_phone_intent(self.db, "owner", "دور في تيك توك عن الاخبار", dry_run=True)
        self.assertIn("tiktok.com/search", r["url"])

    def test_sound_camera_torch_gates(self):
        r = self.pa.execute_phone_intent(self.db, "owner", "خلي التليفون صامت", dry_run=True)
        self.assertEqual(r["scope"], "device_control")
        self.pa.set_phone_permission(self.db, "owner", "device_control", "granted")
        r = self.pa.execute_phone_intent(self.db, "owner", "خلي التليفون صامت", dry_run=True)
        self.assertEqual(r["action"], "sound_settings")
        r = self.pa.execute_phone_intent(self.db, "owner", "افتح الكاميرا", dry_run=True)
        self.assertEqual(r["action"], "open_camera")
        r = self.pa.execute_phone_intent(self.db, "owner", "شغل الكشاف", dry_run=True)
        self.assertEqual(r["action"], "torch")


class TestRareAndWeekly48(unittest.TestCase):
    def test_rare_finding_flagged(self):
        from zimil.ops import training_lab as tl

        with tempfile.TemporaryDirectory() as td:
            old = tl._RARE_FILE
            tl._RARE_FILE = Path(td) / "rare.json"
            try:
                item = tl.flag_rare_finding("مصدر محدود", why_rare_ar="محتاج حساب",
                                            source_url="https://example.com")
                self.assertTrue(item["explained_to_owner"])
                self.assertEqual(len(tl.list_rare_findings()), 1)
            finally:
                tl._RARE_FILE = old

    def test_weekly_review_saves_only_previously_approved_perfect(self):
        from zimil.ops.weekly_review import run_weekly_review

        class FakeMem:
            def __init__(self):
                self.lessons = [
                    {"id": 1, "title": "درس قديم موافق عليه", "root_cause": "سبب أ",
                     "fix": "حل أ", "source_url": "https://ok.example/a",
                     "previously_approved": True},
                    {"id": 2, "title": "درس جديد أول مرة", "root_cause": "سبب ب",
                     "fix": "حل ب", "source_url": "https://ok.example/b"},
                    {"id": 3, "title": "درس متعارض", "root_cause": "سبب أ",
                     "fix": "حل مختلف تماما", "source_url": "https://ok.example/c"},
                ]
                self.verified_ids = []

            def list_lessons(self, limit=200, status=None, **kw):
                if status == "candidate":
                    return list(self.lessons)
                return [{"title": "درس قديم موافق عليه", "root_cause": "سبب أ", "fix": "حل أ"}]

            def verify_lesson(self, lid):
                self.verified_ids.append(lid)
                return {"id": lid, "status": "verified"}

        mem = FakeMem()
        res = run_weekly_review(Path("/tmp/x.db"), fetch=lambda url: True, mem=mem)
        self.assertEqual(res["reviewed"], 3)
        self.assertEqual([s["title"] for s in res["saved"]], ["درس قديم موافق عليه"])
        self.assertEqual(mem.verified_ids, [1])
        awaiting_titles = [a["title"] for a in res["awaiting"]]
        self.assertIn("درس جديد أول مرة", awaiting_titles)  # first time waits
        self.assertIn("درس متعارض", awaiting_titles)          # conflict waits
        self.assertTrue(res["problems"])
        self.assertIn("المفتّش كرومبو", res["report_ar"])  # 49: named reviewer


class TestPenaltyExpiry48(unittest.TestCase):
    def test_penalty_expires_and_achievement_reduces(self):
        from zimil.ops import company as _c

        comp = _c.Company(perf_path=Path(tempfile.mkdtemp()) / "perf.json")
        r = comp.record_result("engineer", success=False, task_title="غلطة")
        self.assertTrue(r["penalty_state"]["penalized"])
        self.assertGreater(r["penalty_state"]["remaining_sec"], 0)
        big = r["penalty_state"]["remaining_sec"]
        r2 = comp.record_result("engineer", success=True, task_title="إنجاز")
        self.assertIn("قصّر", r2["reduction_note_ar"])
        self.assertLess(r2["penalty_state"]["remaining_sec"], big)
        # backdate expiry → no longer penalized
        import json as _j
        data = _j.loads(comp._path.read_text(encoding="utf-8"))
        for pen in data["engineer"]["penalties"]:
            pen["expires_at"] = 1
        comp._path.write_text(_j.dumps(data, ensure_ascii=False), encoding="utf-8")
        snap = comp.snapshot()
        eng = next(e for e in snap["employees"] if e["id"] == "engineer")
        self.assertFalse(eng["penalty_state"]["penalized"])


class TestSecondCaptain48(unittest.TestCase):
    def test_maestro_pair_and_zones(self):
        from zimil.ops import harmony as h

        self.assertEqual(h.total_agents(), 50)  # 53: 25 offices x2
        ps = h.pairs()
        self.assertEqual(len(ps), 25)  # 53: +humaneditor/animalinguist
        cap = next(p for p in ps if p["primary_id"] == "captain")
        mae = next(p for p in ps if p["primary_id"] == "maestro")
        self.assertIn("مساعد", mae["assistant_name"])
        self.assertEqual(mae["captain_id"], "maestro")
        self.assertEqual(cap["zone_ar"], "المجموعة أ")
        self.assertEqual(mae["zone_ar"], "المجموعة د")
        plan = h.assign_plan("مهمة عامة", primary_id="maestro")
        self.assertIn("maestro", plan["reviewers"])
        self.assertTrue(any("تأكيد" in st for st in plan["steps_ar"]))


class TestDevicesV248(unittest.TestCase):
    def setUp(self):
        from zimil.ops import device_link as dl

        self._td = tempfile.TemporaryDirectory()
        self._old = dl._FILE
        dl._FILE = Path(self._td.name) / "d.json"
        self.dl = dl

    def tearDown(self):
        self.dl._FILE = self._old
        self._td.cleanup()

    def test_serial_command_queue_oneway(self):
        r = self.dl.request_link_code("owner", "192.168.1.4",
                                      label_ar="موبايل أخوي", serial="SN123")
        self.assertIn("IPv4", r["ip_guide_ar"])
        ok = self.dl.confirm_link(r["code"], device_name="موبايل أخوي")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["device"]["serial"], "SN123")
        self.assertEqual(ok["device"]["direction"], "added_by_controller")
        self.assertTrue(ok["permissions_checklist_ar"])
        dev_id = ok["device"]["id"]
        # one-way: another account cannot queue commands on this device
        bad = self.dl.queue_command("brother", dev_id, "locate")
        self.assertFalse(bad["ok"])
        q = self.dl.queue_command("owner", dev_id, "platform_search",
                                  payload={"platform": "يوتيوب", "query": "أخبار"})
        self.assertTrue(q["ok"])
        polled = self.dl.poll_commands(dev_id)
        self.assertEqual(len(polled), 1)
        self.assertEqual(polled[0]["kind"], "platform_search")
        self.assertIn("يوتيوب", self.dl.command_to_intent_text(polled[0]))
        done = self.dl.report_command_result(polled[0]["id"], ok=True, detail="اتنفذ")
        self.assertTrue(done["ok"])
        self.assertEqual(self.dl.poll_commands(dev_id), [])
        self.assertTrue(any(c["key"] == "live_screen" for c in self.dl.DEVICE_CAPABILITIES))


class TestVoicesAndSeeds48(unittest.TestCase):
    def test_voice_palette(self):
        from zimil.core.config import DEFAULT_TTS_STYLES, DEFAULT_TTS_VOICES

        labels = " ".join(v["label"] for v in DEFAULT_TTS_VOICES)
        self.assertIn("الأساسي", labels)
        self.assertIn("أنثوي", labels)
        self.assertIn("zimil_voice_f", DEFAULT_TTS_STYLES)
        self.assertIn("MASCULINE", DEFAULT_TTS_STYLES["zimil_voice"])

    def test_design_seed_and_harmony_42(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            st = RulesStore(Path(td) / "x.db")
            st.ensure_defaults()
            titles = [r["title"] for r in st.list_rules()]
            self.assertEqual(len(titles), 57)  # 56  # 55  # 54: +no-notes/five-rounds/secrets seeds  # 52: +ask-first seed  # 50: +orthography seed  # 49: +learning seed
            self.assertTrue(any("الحفاظ بدقة على تصميم زميل" in t for t in titles))
            self.assertTrue(any("تناغم الـ٤٦ وكيلًا" in t for t in titles))


if __name__ == "__main__":
    unittest.main()
