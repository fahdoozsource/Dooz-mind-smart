"""Record 49 (owner): المفتّش كرومبو (weekly inspector — 10 deep rounds,
unread-until-seen reports, 20-day memory review), مراجع التصميم
(five-round design audit), device bridge modes (same Wi-Fi / any
network / offline queue), rules audience by voice («تبقى
للمستخدمين بس»), company gathering by voice from afar, hands-free
«يا زميل» wake toggle, continuous-learning seed (47 rules), harmony
seed upgraded in place 42→46."""
import tempfile
import unittest
from pathlib import Path


class TestKromboAndDesignReviewer49(unittest.TestCase):
    def test_roster_pairs_and_preferences(self):
        from zimil.brain.agents import (AGENT_PARTNERS, AGENT_ROSTER,
                                        PARTNER_ROSTER, get_agent)
        from zimil.core.config import AGENT_MODEL_PREFERENCES

        self.assertEqual(len(AGENT_ROSTER), 25)  # 53
        self.assertEqual(len(PARTNER_ROSTER), 25)  # 53
        self.assertEqual(get_agent("krombo")["name"], "المفتّش كرومبو")
        self.assertEqual(get_agent("krombo2")["name"], "مساعد المفتّش كرومبو")
        self.assertEqual(get_agent("designauditor")["name"], "مراجع التصميم")
        self.assertEqual(get_agent("designauditor2")["name"], "مساعد مراجع التصميم")
        self.assertEqual(AGENT_PARTNERS.get("krombo"), "krombo2")
        self.assertEqual(AGENT_PARTNERS.get("designauditor"), "designauditor2")
        self.assertIn("krombo", AGENT_MODEL_PREFERENCES)
        self.assertIn("designauditor", AGENT_MODEL_PREFERENCES)

    def test_new_offices_in_zone_da(self):
        from zimil.ops import harmony as h

        ps = h.pairs()
        self.assertEqual(h.total_agents(), 50)  # 53
        for pid in ("krombo", "designauditor"):
            pair = next(p for p in ps if p["primary_id"] == pid)
            self.assertEqual(pair["zone_ar"], "المجموعة د", pid)
            self.assertEqual(pair["captain_id"], "maestro", pid)


class TestKromboWeeklyDeep49(unittest.TestCase):
    def _mem(self):
        class FakeMem:
            def __init__(self):
                self.lessons = [
                    {"id": 1, "title": "درس قديم موافق عليه", "root_cause": "سبب أ",
                     "fix": "حل أ", "source_url": "https://ok.example/a",
                     "previously_approved": True},
                    {"id": 2, "title": "درس جديد أول مرة", "root_cause": "سبب ب",
                     "fix": "حل ب", "source_url": "https://ok.example/b"},
                ]
                self.verified_ids = []

            def list_lessons(self, limit=200, status=None, **kw):
                if status == "candidate":
                    return list(self.lessons)
                return [{"title": "درس قديم موافق عليه", "root_cause": "سبب أ", "fix": "حل أ"}]

            def verify_lesson(self, lid):
                self.verified_ids.append(lid)
                return {"id": lid, "status": "verified"}

        return FakeMem()

    def test_ten_rounds_and_unread_report_lifecycle(self):
        from zimil.ops.weekly_review import (DEEP_PASSES, list_reports,
                                             mark_report_seen, run_weekly_review,
                                             unread_reports_count)

        self.assertEqual(DEEP_PASSES, 10)
        mem = self._mem()
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "reports.json"
            res = run_weekly_review(Path("/tmp/x.db"), fetch=lambda url: True,
                                    mem=mem, persist=True, reports_path=rp)
            self.assertEqual(res["reviewer"], "المفتّش كرومبو")
            saved_row = res["saved"][0]
            self.assertEqual(saved_row["rounds_passed"], 10)
            self.assertEqual(saved_row["rounds_required"], 10)
            self.assertEqual(mem.verified_ids, [1])  # only previously-approved auto-saves
            self.assertIn("report_file_id", res)
            # report stays UNREAD until the owner marks it seen
            self.assertEqual(unread_reports_count(rp), 1)
            self.assertEqual(len(list_reports(rp, unread_only=True)), 1)
            self.assertTrue(mark_report_seen(res["report_file_id"], rp))
            self.assertEqual(unread_reports_count(rp), 0)
            self.assertEqual(list_reports(rp, unread_only=True), [])

    def test_memory_review_twenty_day_cycle_and_lenses(self):
        from zimil.ops.weekly_review import run_memory_review

        mem = self._mem()

        class _Rules:
            def list_rules(self):
                return [{"title": "قاعدة أ"}, {"title": "قاعدة ب"}, {"title": "قاعدة ب"}]

        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "reports.json"
            first = run_memory_review(Path("/tmp/x.db"), mem=mem,
                                      rules_store=_Rules(), reports_path=rp)
            self.assertTrue(first["due"])
            self.assertEqual(first["reviewer"], "المفتّش كرومبو")
            for lens in ("سلامة البيانات", "التكرار", "التعارض", "الحداثة", "الاكتمال"):
                self.assertIn(lens, first["lenses_ar"])
            self.assertEqual(first["rules_count"], 3)
            # second run right away: not due for 20 days
            second = run_memory_review(Path("/tmp/x.db"), mem=mem,
                                       rules_store=_Rules(), reports_path=rp)
            self.assertFalse(second["due"])
            self.assertGreater(second["next_due_at"], 0)
            # forced run works anytime
            forced = run_memory_review(Path("/tmp/x.db"), mem=mem,
                                       rules_store=_Rules(), reports_path=rp, force=True)
            self.assertTrue(forced["due"])
            self.assertTrue(forced["forced"])


class TestDesignAudit49(unittest.TestCase):
    def test_five_rounds_find_real_problems(self):
        from zimil.ops.design_audit import audit_design

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "index.html").write_text(
                "<!DOCTYPE html><html><head></head><body>"
                '<button id="b1">تمام</button><button id="b1">مكرر</button>'
                '<script src="zimil-v2.js"></script></body></html>',
                encoding="utf-8")
            (base / "zimil-v2.js").write_text(
                "const b = document.getElementById('b1');", encoding="utf-8")
            res = audit_design(base)
        self.assertEqual(len(res["rounds"]), 5)
        self.assertLess(res["overall_score"], 100)
        joined = " ".join(i for r in res["rounds"] for i in r["issues"])
        self.assertIn("مكررة", joined)          # duplicate ids caught
        self.assertIn("<title>", joined)        # missing title caught
        self.assertIn("مراجع التصميم", res["report_ar"])

    def test_real_ui_smoke(self):
        from zimil.ops.design_audit import audit_design

        res = audit_design()
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["rounds"]), 5)
        self.assertGreater(res["overall_score"], 0)
        self.assertIn("zimil-v2.js", res["js_files"])


class TestBridgeModes49(unittest.TestCase):
    def test_three_honest_modes(self):
        from zimil.ops.device_link import BRIDGE_MODES_AR

        self.assertTrue({"same_wifi", "any_network", "nearby_offline",
                        "bluetooth", "wifi_direct"} <= set(BRIDGE_MODES_AR))  # 50: +bluetooth/wifi_direct
        for txt in BRIDGE_MODES_AR.values():
            self.assertGreater(len(txt), 40)


class TestAudienceByChat49(unittest.TestCase):
    def test_users_only_by_saying_it(self):
        from zimil.web.rules_guard import RulesStore
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "r.sqlite3"
            store = RulesStore(db_path=db)
            row = store.create("نص قاعدة تجريبية للاختبار", title="قاعدة تجربة النماذج الذكية",
                               category="اختبار", audience="all", source="test")
            # owner says it in plain words -> users only
            r = handle_unified_command(
                "خلي القاعدة قاعدة تجربة النماذج الذكية تبقى للمستخدمين بس",
                db_path=db, channel="test", is_owner=True)
            self.assertEqual(r.get("audience"), "users")
            self.assertEqual(r.get("action"), "audience_updated")
            # regular users now receive it; the owner prompt also sees all rules
            self.assertIn("قاعدة تجريبية للاختبار",
                          store.active_prompt_block(audience="all"))
            # voice from a non-owner voiceprint cannot write
            r2 = handle_unified_command(
                "خلي القاعدة قاعدة تجربة النماذج الذكية تبقى للكل",
                db_path=db, channel="voice", is_owner=True, voice_verified=False)
            self.assertIn("مش صوت المالك", r2.get("reply", ""))
            # guests are locked out entirely
            r3 = handle_unified_command(
                "خلي القاعدة قاعدة تجربة النماذج الذكية تبقى للكل",
                db_path=db, channel="test", is_owner=False)
            self.assertIn("للمالك بس", r3.get("reply", ""))


class TestCompanyGatherByVoice49(unittest.TestCase):
    def test_gather_return_and_gates(self):
        from zimil.web.unified_commands import _company_gather_intent

        g = _company_gather_intent("اجمعلي القبطان والمفتّش كرومبو بقاعة الاجتماعات",
                                   channel="afar", is_owner=True, voice_verified=None)
        self.assertIsNotNone(g)
        self.assertIn("captain", g["agent_ids"])
        self.assertIn("krombo", g["agent_ids"])
        r = _company_gather_intent("رجّعهم مكاتبهم", channel="afar",
                                   is_owner=True, voice_verified=None)
        self.assertEqual(r["action"], "return_all")
        guest = _company_gather_intent("اجمعلي القبطان بقاعة الاجتماعات",
                                        channel="afar", is_owner=False, voice_verified=None)
        self.assertIn("للمالك بس", guest["reply"])
        # ordinary sentences are left for normal chat
        self.assertIsNone(_company_gather_intent("ايه أخبار الطقس النهاردة؟",
                                                 channel="afar", is_owner=True,
                                                 voice_verified=None))

    def test_far_ear_routes_company_command(self):
        from types import SimpleNamespace

        from zimil.ops.afar_wake import _reply_for

        with tempfile.TemporaryDirectory() as td:
            fake = SimpleNamespace(
                memory=SimpleNamespace(db_path=Path(td) / "m.db"))
            # Record 53 gate: far-ear commands need the verified owner
            # voice + a completed 120-minute voiceprint.
            from unittest.mock import patch as _patch53

            with _patch53("zimil.voice.selfedit_gate.voiceprint_fully_ready",
                          return_value=(True, {})):
                reply = _reply_for(fake, "اجمعلي القبطان والمفتّش كرومبو بقاعة الاجتماعات",
                                   voice_verified=True)
        self.assertIn("القبطان", reply)
        self.assertIn("اجتماعات", reply)


class TestWakeWordUi49(unittest.TestCase):
    def test_handsfree_wake_toggle_exists(self):
        js = (Path(__file__).resolve().parent.parent / "ui" / "zimil-v2.js") \
            .read_text(encoding="utf-8")
        self.assertIn("z47-wake-btn", js)
        self.assertIn("_z47wakeToggle", js)
        self.assertIn("يا\\s*زميل", js)
        # the ask button sends to the colleague the OWNER picked (z47-to)
        self.assertIn("z47-to", js)


class TestLearningSeedAndHarmonyUpgrade49(unittest.TestCase):
    def test_seed_47_and_inplace_42_to_46(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            store.create(
                "الوكلاء اتنين وأربعين (٢١ أساسي + ٢١ مساعد) يشتغلوا بتناغم...",
                title="قاعدة صارمة جدًا: تناغم الـ٤٢ وكيلًا — قبطانان متناغمان وقيادة ومساعدة ومراجعة وإصلاح متبادل وتناوب مفاتيح",
                category="تناغم الوكلاء", audience="all", source="owner-default")
            store.ensure_defaults()
            titles = [r["title"] for r in store.list_rules()]
            harmony = [t for t in titles if "تناغم الـ" in t]
            self.assertEqual(len(harmony), 1)  # upgraded in place, never duplicated
            self.assertIn("تناغم الـ٤٦ وكيلًا", harmony[0])
            self.assertEqual(len(titles), 57)  # 56  # 55  # 54: +no-notes/five-rounds/secrets seeds  # 52: +ask-first seed  # 50: +orthography seed
            self.assertTrue(any("كل مشكلة وحلّها" in t for t in titles))


if __name__ == "__main__":
    unittest.main()
