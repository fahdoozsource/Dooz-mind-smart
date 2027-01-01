"""Record 32e — owner request: full audit cleanup (dead duplicate handler
removed) + periodic project digest reports every N days at a set hour,
owner-editable schedule, hide-after-review, discuss-with-ZiMiL flow."""

from __future__ import annotations

import sqlite3
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path


class TestDigestScheduleMath(unittest.TestCase):
    def test_next_due_snaps_to_hour_no_drift(self) -> None:
        from zimil.web.digest_reports import compute_next_due

        after = datetime(2026, 1, 1, 3, 30).timestamp()
        nxt = datetime.fromtimestamp(compute_next_due(after, 3, 2, 0))
        self.assertEqual((nxt.year, nxt.month, nxt.day, nxt.hour, nxt.minute), (2026, 1, 4, 2, 0))
        after2 = datetime(2026, 1, 1, 1, 0).timestamp()
        nxt2 = datetime.fromtimestamp(compute_next_due(after2, 1, 2, 0))
        self.assertEqual((nxt2.day, nxt2.hour), (2, 2))
        after3 = datetime(2026, 1, 4, 2, 0, 7).timestamp()
        nxt3 = datetime.fromtimestamp(compute_next_due(after3, 3, 2, 0))
        self.assertEqual((nxt3.day, nxt3.hour, nxt3.minute, nxt3.second), (7, 2, 0, 0))


class TestDigestStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        from zimil.web.digest_reports import DigestStore

        self.store = DigestStore(db_path=str(Path(self.tmp.name) / "mem.sqlite3"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_default_schedule_3days_2am(self) -> None:
        sch = self.store.get_schedule()
        self.assertEqual(sch["interval_days"], 3)
        self.assertEqual(sch["hour"], 2)
        self.assertGreater(sch["next_due"], time.time())

    def test_set_schedule_edits_time_and_explicit_date(self) -> None:
        sch = self.store.set_schedule(interval_days=5, hour=7, minute=30)
        self.assertEqual((sch["interval_days"], sch["hour"], sch["minute"]), (5, 7, 30))
        due = datetime.fromtimestamp(sch["next_due"])
        self.assertEqual((due.hour, due.minute), (7, 30))
        explicit = time.time() + 3600
        sch2 = self.store.set_schedule(next_due=explicit)
        self.assertEqual(sch2["next_due"], explicit)
        with self.assertRaises(ValueError):
            self.store.set_schedule(hour=25)
        with self.assertRaises(ValueError):
            self.store.set_schedule(interval_days=0)

    def test_save_list_hide_pending(self) -> None:
        row = self.store.save_report(title="تقرير تجريبي", body="نص التقرير", period_start=1.0, period_end=2.0, stats={"a": 1})
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["stats"]["a"], 1)
        self.assertEqual(len(row["audit"]["rounds"]), 5)
        self.assertEqual(row["audit"]["factual_reliability_status"], "unresolved")
        self.assertIn("نتيجة التدقيق الخماسي", row["body"])
        self.assertIn("ملاحظات التدقيق", row["body"])
        self.assertEqual(self.store.pending_count(), 1)
        self.assertEqual(self.store.last_period_end(), 2.0)
        hidden = self.store.hide_report(row["id"])
        self.assertEqual(hidden["status"], "hidden")
        self.assertEqual(self.store.pending_count(), 0)
        self.assertEqual(len(self.store.list_reports(status="hidden")), 1)


class TestDigestFactsAndGeneration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = str(self.root / "mem.sqlite3")
        from zimil.web.digest_reports import DigestStore
        from zimil.memory.router_memory import MemoryStore
        from zimil.web.rules_guard import OwnerNotifyStore, ReportsStore, RulesStore

        self.memory = MemoryStore(db_path=self.root / "mem.sqlite3", md_log_path=self.root / "d.md")
        self.rules = RulesStore(db_path=self.db)
        self.reports = ReportsStore(db_path=self.db, reports_dir=self.root / "user_reports")
        self.notify = OwnerNotifyStore(db_path=self.db)
        self.store = DigestStore(db_path=self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _seed(self) -> None:
        self.memory.save_lesson("bug", "درس جديد مهم", "سبب", "حل", tags="general")
        self.memory.save_lesson("bug", "تصحيح المالك الجديد", "سبب", "حل", tags="owner-correction")
        old = self.memory.save_lesson("bug", "درس قديم خارج الفترة", "سبب", "حل", tags="general")
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE memory SET created_at=? WHERE id=?", (time.time() - 40 * 86400, old["id"] if isinstance(old, dict) else 3))
            conn.commit()
        self.rules.create("قاعدة جديدة للتجربة", audience="all")
        self.reports.create(user_id="u1", username="مستخدم", note="فيه خطأ في الرد الفلاني")
        self.notify.create(title="تنبيه تجريبي", body="نص التنبيه")

    def test_collect_facts_period_filter(self) -> None:
        from zimil.web.digest_reports import collect_digest_facts

        self._seed()
        now = time.time()
        facts = collect_digest_facts(memory=self.memory, rules=self.rules, reports=self.reports, notify=self.notify, proposals=None, since=now - 86400, until=now)
        self.assertEqual(facts["lessons_new"]["count"], 2)
        self.assertIn("درس جديد مهم", facts["lessons_new"]["items"])
        self.assertNotIn("درس قديم خارج الفترة", facts["lessons_new"]["items"])
        self.assertEqual(facts["owner_corrections"]["count"], 1)
        self.assertEqual(facts["rules_new"]["count"], 1)
        self.assertEqual(facts["user_reports"]["count"], 1)
        self.assertEqual(facts["owner_notifications"]["count"], 1)
        self.assertEqual(facts["tools_activity"]["count"], 0)

    def test_generate_now_saves_and_advances_schedule(self) -> None:
        from zimil.web.digest_reports import ProjectDigestScheduler

        self._seed()
        captured = {}

        def fake_generate(messages, prompt, ctx):
            captured["prompt"] = prompt
            return {"reply": "تقرير مولّد بواسطة النموذج التجريبي"}

        sched = ProjectDigestScheduler(
            store=self.store,
            memory=self.memory,
            rules=self.rules,
            reports=self.reports,
            notify=self.notify,
            proposals=None,
            generate_fn=fake_generate,
            ctx_factory=lambda: object(),
        )
        row = sched.generate_now("test")
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "pending")
        self.assertIn("تقرير مولّد", row["body"])
        self.assertIn("درس جديد مهم", captured["prompt"])
        self.assertGreater(self.store.get_schedule()["next_due"], time.time())
        self.assertFalse(sched.due())

    def test_generate_fallback_when_model_fails(self) -> None:
        from zimil.web.digest_reports import ProjectDigestScheduler

        self._seed()

        def boom(messages, prompt, ctx):
            raise RuntimeError("provider down")

        sched = ProjectDigestScheduler(
            store=self.store,
            memory=self.memory,
            rules=self.rules,
            reports=self.reports,
            notify=self.notify,
            proposals=None,
            generate_fn=boom,
            ctx_factory=lambda: object(),
        )
        row = sched.generate_now("test")
        self.assertIsNotNone(row)
        self.assertIn("دروس جديدة اتحفظت", row["body"])
        self.assertIn("درس جديد مهم", row["body"])


class TestDigestWiring(unittest.TestCase):
    def test_server_and_ui_wired(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn('path == "/api/digest-reports"', src)
        self.assertIn("ProjectDigestScheduler(", src)
        js = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("tab === 'digest'", js)
        self.assertIn("data-zdhide", js)
        self.assertIn("data-zddiscuss", js)
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn('data-ztab="digest"', idx)

    def test_dead_duplicate_handler_gone(self) -> None:
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("def do_POST(self)"), 1)


if __name__ == "__main__":
    unittest.main()
