"""Record 32c (the owner strict directives): stop/resume checkpoints, ZiMiL's
autonomous thinking loop with owner bell pings, and the strict
immediate-documentation seed lessons. Fast sqlite/unit level only."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zimil.memory.router_memory import GenerationStopped, MemoryStore, ModelRouter, RuntimeConfigStore
from zimil.web.rules_guard import OwnerNotifyStore, ReportsStore, RulesStore
from zimil.ops.task_state import CheckpointStore
from zimil.brain.think_loop import ProactiveThinker
from tools.registry import ToolContext, build_default_registry
from web_app import build_continuation_prompt, seed_owner_lessons


class TestCheckpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cps = CheckpointStore(db_path=self.root / "mem.sqlite3")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_save_get_replace_clear(self) -> None:
        self.cps.save(
            chat_id="c1", user_id="u1", prompt="اعمل المهمة الفلانية",
            steps=[{"phase": "route", "status": "done", "title": "توجيه الطلب", "detail": "x", "id": "s1", "tool": "t"}],
            note="أوقفها المستخدم",
        )
        got = self.cps.get_active("c1")
        self.assertIsNotNone(got)
        assert got is not None
        self.assertEqual(got["prompt"], "اعمل المهمة الفلانية")
        self.assertEqual(got["steps"][0]["title"], "توجيه الطلب")
        self.assertEqual(got["status"], "paused")
        # second save replaces the same chat slot (still one active)
        self.cps.save(chat_id="c1", user_id="u1", prompt="اعمل المهمة الفلانية", steps=[{"title": "خطوة تانية"}], note="تاني")
        self.assertEqual(len(self.cps.list_active()), 1)
        self.assertEqual(self.cps.get_active("c1")["steps"][0]["title"], "خطوة تانية")
        self.assertTrue(self.cps.clear("c1"))
        self.assertIsNone(self.cps.get_active("c1"))
        # other chats untouched
        self.assertIsNone(self.cps.get_active("c2"))


class TestContinuationPrompt(unittest.TestCase):
    def test_brief_carries_original_steps_and_new_instruction(self) -> None:
        cp = {
            "prompt": "اكتب مقال عن كذا",
            "steps": [{"title": "بحث"}, {"title": "صياغة"}],
            "note": "انقطع الاتصال",
        }
        brief = build_continuation_prompt(cp, "وخلّي الأسلوب عامي")
        self.assertIn("اكتب مقال عن كذا", brief)
        self.assertIn("بحث", brief)
        self.assertIn("صياغة", brief)
        self.assertIn("وخلّي الأسلوب عامي", brief)
        self.assertIn("انقطع الاتصال", brief)


class TestGenerationCancel(unittest.TestCase):
    def test_preset_cancel_raises_immediately(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        memory = MemoryStore(db_path=root / "mem.sqlite3", md_log_path=root / "d.md")
        router = ModelRouter(memory, RuntimeConfigStore(path=root / "cfg.json"), build_default_registry())
        ctx = ToolContext(source="web", user_role="owner")
        ev = threading.Event()
        ev.set()
        ctx.cancel_event = ev
        with self.assertRaises(GenerationStopped):
            router.generate([], "أهلا زميل", ctx)


class TestSeedLessons(unittest.TestCase):
    def test_seeded_once_and_searchable(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        memory = MemoryStore(db_path=root / "mem.sqlite3", md_log_path=root / "d.md")
        self.assertEqual(seed_owner_lessons(memory), 5)  # 37: +egyptian lexicon +cyber lessons
        self.assertEqual(seed_owner_lessons(memory), 0)
        hits = memory.search_lessons("التوثيق الفوري", limit=3)
        self.assertGreaterEqual(len(hits), 1)
        hits2 = memory.search_lessons("الإيقاف والاستئناف", limit=3)
        self.assertGreaterEqual(len(hits2), 1)


class TestProactiveThinker(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        db = self.root / "mem.sqlite3"
        self.memory = MemoryStore(db_path=self.root / "mem2.sqlite3", md_log_path=self.root / "d.md")
        seed_owner_lessons(self.memory)
        self.notify = OwnerNotifyStore(db_path=db)
        self.rules = RulesStore(db_path=db)
        self.reports = ReportsStore(db_path=db, reports_dir=self.root / "reports")
        self.ctx = ToolContext(source="web", user_role="owner")
        self.prompts: list[str] = []

        def fake_gen(_msgs, prm, _c):
            self.prompts.append(prm)
            self.notify.create(title="فكرة من التفكير", body="لقيت حاجة عايز أناقشك فيها", kind="think")
            return {"reply": "فكرت في كذا"}

        self.thinker = ProactiveThinker(
            db_path=db,
            memory=self.memory,
            notify=self.notify,
            rules=self.rules,
            reports=self.reports,
            generate_fn=fake_gen,
            ctx_factory=lambda: self.ctx,
            min_gap_hours=0,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_thinks_once_then_respects_gates(self) -> None:
        first = self.thinker.run_once()
        self.assertTrue(first["thought"])
        self.assertIn("owner_notify", self.prompts[0])
        self.assertEqual(self.notify.pending_count(), 1)
        # pending notification gate: stay quiet while the owner hasn't seen it
        self.assertFalse(self.thinker.run_once()["thought"])
        # signature gate: nothing new since the last thought
        pending = self.notify.list_items(pending_only=True)[0]
        self.notify.resolve(pending["id"])
        self.assertFalse(self.thinker.run_once()["thought"])
        # new material (a fresh rule) re-opens thinking
        self.rules.create("قاعدة جديدة للتجربة", audience="all")
        self.assertTrue(self.thinker.run_once()["thought"])


if __name__ == "__main__":
    unittest.main()
