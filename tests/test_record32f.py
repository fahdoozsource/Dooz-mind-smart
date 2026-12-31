"""Record 32f — owner batch: unified version 2.7.0 (carry-at-9 bump script),
4 new strict rules (duplicate-def check, triple review, version everywhere,
ZiMiL knows everything), master-knowledge seed lessons, digest Telegram ping
+ hide-to-lesson archiving, new English agent ids, floating bubble v1."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


def _load_bump():
    path = Path("scripts/bump_version.py")
    spec = importlib.util.spec_from_file_location("zimil_bump_version", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestVersionRule(unittest.TestCase):
    def test_carry_math(self) -> None:
        bump = _load_bump()
        self.assertEqual(bump.next_version("2.6.0"), "2.6.1")
        self.assertEqual(bump.next_version("2.6.11"), "2.7.0")  # 32f transition
        self.assertEqual(bump.next_version("2.7.0"), "2.7.1")
        self.assertEqual(bump.next_version("2.7.9"), "2.8.0")
        self.assertEqual(bump.next_version("2.9.9"), "3.0.0")

    def test_version_unified_everywhere(self) -> None:
        bump = _load_bump()
        spots = bump.collect_versions()
        self.assertEqual(spots["config"], "2.8.4")
        for name, val in spots.items():
            self.assertEqual(val, "2.8.4", f"version drift at {name}: {val}")
        sw = Path("ui/sw.js").read_text(encoding="utf-8")
        self.assertIn("zimil-v2.8.4", sw)
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("?v=2.8.4", idx)
        self.assertNotIn("?v=2.6.0", idx)
        self.assertNotIn("?v=2.6.11", idx)


class TestNewStrictRules(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.web.rules_guard import RulesStore

        self.rules = RulesStore(db_path=str(Path(self.tmp.name) / "mem.sqlite3"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_ten_seeds_with_new_rules(self) -> None:
        self.assertEqual(self.rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)  # 33: +ask-owner-first seed
        self.assertEqual(self.rules.ensure_defaults(), 0)  # idempotent
        titles = " || ".join(str(r.get("title") or "") for r in self.rules.list_rules())
        self.assertIn("فحص التعريفات المكررة", titles)
        self.assertIn("مراجعة ثلاثية", titles)
        self.assertIn("ترقيم التحديث في كل مكان", titles)
        self.assertIn("زميل يعرف كل شيء", titles)
        bodies = " ".join(str(r.get("body") or "") for r in self.rules.list_rules())
        self.assertIn("ثلاث مرات قبل", bodies)
        self.assertIn("صفر أخطاء", bodies)
        self.assertIn("ترحيلاً لليسار", bodies)


class TestMasterKnowledgeSeeds(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.memory.router_memory import MemoryStore

        self.memory = MemoryStore(db_path=Path(self.tmp.name) / "mem.sqlite3", md_log_path=Path(self.tmp.name) / "d.md")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_seeds_saved_once(self) -> None:
        import web_app

        first = web_app._seed_master_knowledge(self.memory)
        self.assertGreaterEqual(first, 3)
        second = web_app._seed_master_knowledge(self.memory)
        self.assertEqual(second, 0)
        lessons = self.memory.list_lessons(limit=50)
        master = [l for l in lessons if "master-knowledge" in str(l.get("tags") or "")]
        self.assertGreaterEqual(len(master), 3)
        titles = " || ".join(str(l.get("title") or "") for l in master)
        self.assertIn("خريطة المشروع الكاملة", titles)
        self.assertIn("أخطاء واجهتنا وحلولها", titles)
        self.assertIn("خطة تطوير زميل", titles)


class TestDigestLessonPayload(unittest.TestCase):
    def _row(self, ts: float, n: int, items: list | None = None, body: str = "نص التقرير التجريبي الكامل هنا.") -> dict:
        return {
            "id": 1,
            "title": "تقرير المشروع الدوري",
            "body": body,
            "created_at": ts,
            "period_start": ts - 3 * 86400,
            "stats": {
                "lessons_new": {"count": n, "items": items or []},
                "owner_corrections": {"count": 1},
                "rules_new": {"count": 2},
                "user_reports": {"count": 0},
                "owner_notifications": {"count": 1},
                "tools_activity": {"count": 4},
            },
        }

    def test_payload_dated_and_short_named(self) -> None:
        from zimil.web.digest_reports import digest_lesson_payload

        import datetime as _dt

        ts = _dt.datetime(2026, 12, 27, 2, 0).timestamp()
        pay = digest_lesson_payload(self._row(ts, 12))
        self.assertIn("تقرير المشروع 2026-12-27 02:00", pay["title"])
        self.assertIn("دروس 12", pay["title"])
        self.assertIn("دروس جديدة: 12", pay["fix"])
        self.assertIn("project-digest", pay["tags"])

    def test_distinct_periods_both_save(self) -> None:
        from zimil.web.digest_reports import digest_lesson_payload
        from zimil.memory.router_memory import MemoryStore

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        memory = MemoryStore(db_path=Path(tmp.name) / "m.sqlite3", md_log_path=Path(tmp.name) / "d.md")
        for day, n, items, body in ((27, 12, ["درس إصلاح الدالة الميتة", "تقرير الميعاد الأول"], "تقرير يوم السبت: تم إصلاح الدالة الميتة وحذف 2589 سطراً ميتاً وتوحيد الإصدار."),
                                  (30, 5, ["درس جديد كلياً مختلف اليوم", "ملحوظة تشغيل السيرفر"], "تقرير الثلاثاء: لا أعطال جديدة، تم تحديث الكرة العائمة وتجربتها على الموبايل بنجاح.")):
            import datetime as _dt

            pay = digest_lesson_payload(self._row(_dt.datetime(2026, 12, day, 2, 0).timestamp(), n, items, body))
            ok = memory.save_lesson(
                kind=pay["kind"], title=pay["title"], root_cause=pay["root_cause"],
                fix=pay["fix"], tags=pay["tags"], plain_summary=pay["plain_summary"],
            )
            self.assertTrue(ok)


class TestAgentRenames(unittest.TestCase):
    def test_new_english_ids(self) -> None:
        from zimil.brain.agents import AGENT_ROSTER

        ids = [a["id"] for a in AGENT_ROSTER]
        self.assertEqual(
            ids,
            ["captain", "officer", "watcher", "engineer", "seeker", "selfmind",
             "painter", "guardian", "bridge", "verifier", "mirror", "trainer",
             "maintainer", "tester", "judge", "builder", "arranger", "archivist",
             "gamedesigner", "hrevaluator", "maestro", "krombo", "designauditor",
             "humaneditor", "animalinguist"],  # 39 +48 maestro +53
        )
        self.assertNotIn("bashmodeer", ids)
        by_id = {a["id"]: a for a in AGENT_ROSTER}
        self.assertEqual(by_id["captain"]["name"], "القبطان")
        self.assertEqual(by_id["officer"]["name"], "الظابط")


class TestBubbleAndDigestWiring(unittest.TestCase):
    def test_server_endpoints_and_loopback_gate(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn('path == "/api/bubble/action"', src)
        self.assertIn('path == "/api/bubble/pending"', src)
        self.assertIn('"127.0.0.1", "::1"', src)
        self.assertIn("telegram_fn=lambda _txt: _zimil_owner_telegram_ping(_txt)", src)
        self.assertIn("digest_lesson_payload(_row)", src)
        self.assertIn("_seed_master_knowledge(self.memory)", src)

    def test_ui_and_android_wiring(self) -> None:
        js = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("window.zimilBubbleLive", js)
        self.assertIn("/api/bubble/pending", js)
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("الكرة العائمة لزميل", idx)
        self.assertTrue(Path("android/ZimilBubbleService.template.java").exists())
        self.assertTrue(Path("android/ZimilBubbleShortcutActivity.template.java").exists())
        wf = Path(".github/workflows/build-apk.yml").read_text(encoding="utf-8")
        self.assertIn("ZimilBubbleService", wf)
        self.assertIn("SYSTEM_ALERT_WINDOW", wf)
        self.assertIn("ZimilBubbleAlias", wf)
        dg = Path("zimil/web/digest_reports.py").read_text(encoding="utf-8")
        self.assertIn("telegram_fn", dg)
        self.assertIn("def digest_lesson_payload", dg)


if __name__ == "__main__":
    unittest.main()
