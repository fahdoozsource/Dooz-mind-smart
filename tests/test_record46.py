"""Record 46 (owner directives after Batch 45 review — PR still open):
3D company v2 (meeting room, rest corner, promotion decor, design
edits), live agent↔owner requests, 40-agent harmony + key rotation,
per-person name place locking, own-device locator, مطبلاتي medium-
level, shims deleted, file-split step 1 (company_routes)."""
import tempfile
import unittest
from pathlib import Path


class _FakeHandler:
    def __init__(self):
        self.sent = {}

    def _send_json(self, payload, status=200):
        self.sent = {"payload": payload, "status": status}


class TestShimsGone46(unittest.TestCase):
    def test_root_spotless_no_shims(self):
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(sorted(p.name for p in root.glob("*.py")), ["web_app.py"])
        self.assertFalse((root / "shims").exists())


class TestCompany3dV246(unittest.TestCase):
    def test_meeting_rest_and_promotion_decor(self):
        from zimil.ops import company3d

        emps = [{"id": f"a{i}", "level": "خبير" if i == 0 else ""}
                for i in range(20)]
        script = company3d.office_script(emps, design={
            "spacing": 1.0, "plants": True, "meeting_seats": 8, "rest": True})
        for needle in ("meettab", "meetseat0", "meetseat7", "restsofa",
                       "restseat0", "e00_body", "e00_head", "a00_body", "e00_trophy", "plant0"):
            self.assertIn(needle, script)
        # unpromoted employee has no trophy decor
        self.assertNotIn("e01_trophy", script)

    def test_design_instructions_plain_words(self):
        from zimil.ops import company3d

        with tempfile.TemporaryDirectory() as td:
            orig = company3d.DESIGN_FILE
            company3d.DESIGN_FILE = Path(td) / "design.json"
            try:
                company3d.save_design({"spacing": 1.0, "plants": True,
                                        "meeting_seats": 8, "rest": True})
                up = company3d.apply_design_instruction("كبّر المسافات بين المكاتب")
                self.assertTrue(up["changed"])
                self.assertGreater(company3d.load_design()["spacing"], 1.0)
                company3d.apply_design_instruction("شيل النباتات")
                self.assertFalse(company3d.load_design()["plants"])
                none = company3d.apply_design_instruction("اعمل حاجة مش مفهومة تمامًا")
                self.assertEqual(none["changed"], [])
            finally:
                company3d.DESIGN_FILE = orig


class TestHarmony46(unittest.TestCase):
    def setUp(self):
        from zimil.ops import harmony

        self.h = harmony
        self._orig_state = harmony._STATE_FILE
        self.td = tempfile.TemporaryDirectory()
        harmony._STATE_FILE = Path(self.td.name) / "harmony.json"
        self.addCleanup(self._restore)

    def _restore(self):
        self.h._STATE_FILE = self._orig_state
        self.td.cleanup()

    def test_forty_agents_paired(self):
        ps = self.h.pairs()
        self.assertEqual(len(ps), 25)  # 53  # 49: +krombo/designauditor  # Record 48: +المايسترو pair
        self.assertEqual(self.h.total_agents(), 50)  # 53: 25 offices x2  # 49: 23 offices x2
        for p in ps:
            self.assertTrue(p["assistant_id"], p)
            self.assertIn("مساعد", p["assistant_name"])

    def test_assign_plan_and_key_rotation(self):
        plan = self.h.assign_plan("اكتب كود صفحة الشركة وعدّل التصميم")
        self.assertTrue(plan["primary_id"])
        self.assertIn("مساعد", plan["assistant_name"])
        self.assertIn("officer", plan["reviewers"])  # zone captain reviews (captain or maestro)
        self.assertIn("إصلاح", " ".join(plan["steps_ar"]))
        s1 = self.h.suggest_key_slot("painter")
        s2 = self.h.suggest_key_slot("painter")
        self.assertIn(s1["slot"], self.h._provider_slots())  # slot must come from configured providers
        st = self.h.status()
        self.assertEqual(st["total_agents"], 50)  # 53  # 49: 23 offices x2
        self.assertTrue(st["key_slots"])


class TestAgentRequests46(unittest.TestCase):
    def setUp(self):
        from zimil.ops import company as _c

        self.c = _c
        self._orig_req = _c._REQ_FILE
        self.td = tempfile.TemporaryDirectory()
        _c._REQ_FILE = Path(self.td.name) / "req.json"
        self.comp = _c.Company(perf_path=Path(self.td.name) / "perf.json")
        self.addCleanup(self._restore)

    def _restore(self):
        self.c._REQ_FILE = self._orig_req
        self.td.cleanup()

    def test_raise_decide_cycle(self):
        req = self.comp.raise_request("painter", title_ar="أراجع الألوان؟",
                                      detail_ar="أكمل بنفس الدرجة؟")
        self.assertEqual(req["status"], "pending")
        self.assertEqual(len(self.comp.list_requests(only_pending=True)), 1)
        # the employee visibly waits for the owner on the live board
        snap = self.comp.snapshot()
        painter = next(e for e in snap["employees"] if e["id"] == "painter")
        self.assertIn("قرارك", painter["current_task"])
        decided = self.comp.decide_request(req["id"], approve=True)
        self.assertTrue(decided["ok"])
        self.assertEqual(len(self.comp.list_requests(only_pending=True)), 0)
        snap2 = self.comp.snapshot()
        painter2 = next(e for e in snap2["employees"] if e["id"] == "painter")
        self.assertIn("وافق", painter2["current_task"])

    def test_correction_decision(self):
        req = self.comp.raise_request("engineer", title_ar="أغيّر الهيكل؟")
        d = self.comp.decide_request(req["id"], approve=False, note_ar="سيب الهيكل وعدّل اللون بس")
        self.assertTrue(d["ok"])
        self.assertEqual(d["request"]["status"], "correction")
        self.assertIn("عدّل اللون", d["request"]["decision_ar"])

    def test_failed_result_auto_raises_owner_request(self):
        res = self.comp.record_result("tester", success=False,
                                      task_title="اختبار تسجيل الدخول")
        self.assertFalse(res["success"])
        self.assertIn("owner_request", res)
        self.assertEqual(len(self.comp.list_requests(only_pending=True)), 1)


class TestCompanyRoutes46(unittest.TestCase):
    def test_get_status_and_harmony_and_owner_gate(self):
        from zimil.web.company_routes import handle_company_get, handle_company_post

        h = _FakeHandler()
        self.assertTrue(handle_company_get(h, "/api/company/status", is_owner=True))
        self.assertEqual(h.sent["payload"]["company"]["total"], 25)  # 53  # 49  # Record 48
        h2 = _FakeHandler()
        self.assertTrue(handle_company_get(h2, "/api/company/harmony", is_owner=True))
        self.assertEqual(h2.sent["payload"]["harmony"]["total_agents"], 50)  # 53  # 49: 23 offices x2
        h3 = _FakeHandler()
        self.assertTrue(handle_company_post(
            h3, "/api/company/record", {"agent_id": "painter", "success": True},
            is_owner=False))
        self.assertEqual(h3.sent["status"], 403)  # للمالك فقط


class TestNamePlace46(unittest.TestCase):
    def test_owner_block_by_role_and_locked_storage(self):
        from zimil.memory.router_memory import MemoryStore

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mem = MemoryStore(db_path=root / "m.sqlite3", md_log_path=root / "l.md")
            # owner session uid may differ from literal "owner" — role wins
            block = mem.user_name_prompt_block("dooz-admin", is_owner=True)
            self.assertIn("المالك دووز", block)
            mem.set_user_name("u1", "كريم")
            self.assertEqual(mem.get_user_name("u1"), "كريم")
            stranger = mem.user_name_prompt_block("u2")
            self.assertIn("ما تنادِيهوش باسم", stranger)


class TestDeviceLocator46(unittest.TestCase):
    def test_catalog_and_locate_flow(self):
        import json as _json

        from zimil.ops import phone_actions as pa

        self.assertIn("device_locator", pa.PERMISSION_SCOPES)

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "pa.sqlite3"
            denied = pa.locate_my_device(db, "owner")
            self.assertFalse(denied["ok"])
            self.assertEqual(denied["stage"], "needs_permission")
            pa.set_phone_permission(db, "owner", "device_locator", "granted")

            class _Res:
                stdout = _json.dumps({"latitude": 30.05, "longitude": 31.24,
                                      "accuracy": 18})

            ok = pa.locate_my_device(db, "owner", runner=lambda: _Res())
            self.assertTrue(ok["ok"])
            self.assertIn("30.05", ok["maps_url"])


class TestMutablatiLevel46(unittest.TestCase):
    def test_medium_leaning_spontaneous(self):
        from zimil.ops.reply_styles import STYLES

        d = STYLES["efficient"]["directive_ar"]
        self.assertIn("متوسط مائل للجنون والعفوية", d)
        self.assertIn("الحقائق", d)  # الحقائق تفضل صح


class TestSeeds46(unittest.TestCase):
    def test_fortyfive_with_harmony_seed(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            self.assertEqual(store.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed
            titles = " ".join(r["title"] for r in store.list_rules())
            self.assertIn("تناغم الـ٤٦ وكيلًا", titles)


if __name__ == "__main__":
    unittest.main()
