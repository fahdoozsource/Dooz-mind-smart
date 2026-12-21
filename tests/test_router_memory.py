"""Unit tests for router_memory.py (memory, chats, cache, breaker, router)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from router_memory import (
    ChatStore,
    CircuitBreaker,
    MemoryStore,
    ModelRouter,
    RuntimeConfigStore,
    atomic_write_text,
    sanitize_output,
)
from tools import ToolContext, build_default_registry


class TestMemoryAndChats(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.memory = MemoryStore(
            db_path=self.root / "mem.sqlite3",
            md_log_path=self.root / "decisions.md",
        )
        self.chats = ChatStore(path=self.root / "chats.json")
        self.cfg = RuntimeConfigStore(path=self.root / "cfg.json")
        self.registry = build_default_registry()
        self.router = ModelRouter(self.memory, self.cfg, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_atomic_write_utf8_arabic(self) -> None:
        target = self.root / "ar.txt"
        atomic_write_text(target, "اختبار كتابة ذرية بالعربية")
        self.assertEqual(target.read_text(encoding="utf-8"), "اختبار كتابة ذرية بالعربية")

    def test_sanitize_closes_unbalanced_code_fence(self) -> None:
        raw = "مثال:\n```python\nprint(1)\x00"
        cleaned = sanitize_output(raw)
        self.assertNotIn("\x00", cleaned)
        self.assertEqual(cleaned.count("```"), 2)

    def test_lesson_dedup_search_and_delete(self) -> None:
        self.assertTrue(self.memory.save_lesson("parser", "right-associativity", "missing recursion", "recurse right"))
        self.assertFalse(self.memory.save_lesson("parser", "right-associativity", "missing recursion", "recurse right"))
        self.memory.save_lesson("ui", "textarea-grow", "fixed height", "auto resize on input")
        self.assertEqual(self.memory.stats()["lessons"], 2)

        hits = self.memory.search_lessons("parser associativity", limit=3)
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["title"], "right-associativity")

        self.assertTrue((self.root / "decisions.md").exists())
        self.assertTrue(self.memory.delete_lesson(hits[0]["id"]))
        self.assertEqual(self.memory.stats()["lessons"], 1)

    def test_composite_cache_respects_model_and_ttl(self) -> None:
        k1 = self.memory.build_cache_key("gemini-3.5-flash-lite", "sysA", "low", [{"role": "user", "content": "hi"}])
        k2 = self.memory.build_cache_key("gemini-3.8-flash", "sysA", "low", [{"role": "user", "content": "hi"}])
        self.assertNotEqual(k1, k2)
        self.memory.cache_set(k1, "cached-answer", model_id="gemini-3.5-flash-lite", ttl_seconds=60)
        self.assertEqual(self.memory.cache_get(k1), "cached-answer")
        self.assertIsNone(self.memory.cache_get(k2))

    def test_chat_store_sessions_and_context_window(self) -> None:
        self.chats.append_message("user", "أول سؤال")
        self.chats.append_message("model", "أول رد")
        first_id = self.chats.summary_payload()["active_id"]

        created = self.chats.create_chat("جلسة ثانية")
        second_id = created["active_id"]
        self.assertNotEqual(first_id, second_id)

        self.chats.append_message("user", "سؤال 1")
        self.chats.append_message("model", "رد 1")
        self.chats.append_message("user", "سؤال 2")
        self.chats.append_message("model", "رد 2")
        # Context window must never end with a model turn.
        window = self.chats.get_context_window(4)
        self.assertEqual(window[-1]["role"], "user")

        fname, md = self.chats.export_markdown(first_id)
        self.assertTrue(fname.endswith(".md"))
        self.assertIn("أول سؤال", md)

        self.chats.delete_chat(second_id)
        self.assertEqual(self.chats.summary_payload()["active_id"], first_id)

    def test_circuit_breaker_trips_and_resets(self) -> None:
        br = CircuitBreaker(failure_threshold=2, cooldown_seconds=30)
        self.assertTrue(br.allow("m1"))
        br.record_failure("m1", "429")
        self.assertTrue(br.allow("m1"))
        br.record_failure("m1", "500")
        self.assertFalse(br.allow("m1"))
        br.record_success("m1")
        self.assertTrue(br.allow("m1"))

    def test_router_failover_and_caching(self) -> None:
        self.cfg.update({"active_model": "gemini-3.5-flash-lite", "fallback_models": ["gemini-3.8-flash"], "auto_failover": True})
        ctx = ToolContext(source="cli", allow_write=True, memory_api=self.memory)

        calls = []

        def fake_invoke(model_id, messages, system_prompt, thinking_level):
            calls.append(model_id)
            if model_id == "gemini-3.5-flash-lite":
                raise RuntimeError("429 quota exceeded")
            return "تمت الإجابة من النموذج البديل."

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch.object(self.router, "_invoke_model_once", side_effect=fake_invoke):
                res = self.router.generate([{"role": "user", "content": "مرحبا"}], "مرحبا", ctx)
                self.assertEqual(res["model"], "gemini-3.8-flash")
                self.assertIn("النموذج البديل", res["reply"])
                self.assertGreaterEqual(calls.count("gemini-3.8-flash"), 1)

    def test_router_slash_calc_and_memory(self) -> None:
        ctx = ToolContext(source="web", allow_write=True, memory_api=self.memory)
        res = self.router.generate([{"role": "user", "content": "/calc 2**3**2"}], "/calc 2**3**2", ctx)
        self.assertIn("512", res["reply"])
        self.assertEqual(res["tools_used"], ["calc_eval"])

        saved = self.router.generate(
            [{"role": "user", "content": "/mem save خطأ عربي | ترميز | استخدم UTF-8"}],
            "/mem save خطأ عربي | ترميز | استخدم UTF-8",
            ctx,
        )
        self.assertIn("تم حفظ الدرس", saved["reply"])
        found = self.router.generate([{"role": "user", "content": "/mem ترميز"}], "/mem ترميز", ctx)
        self.assertIn("UTF-8", found["reply"])

    def test_infer_provider_mapping(self) -> None:
        self.assertEqual(config.infer_provider("gemini-3.5-flash-lite"), "gemini")
        self.assertEqual(config.infer_provider("claude-sonnet-4"), "anthropic")
        self.assertEqual(config.infer_provider("groq/llama-3.3-70b"), "groq")
        self.assertEqual(config.infer_provider("ollama/qwen2.5"), "ollama")
        self.assertEqual(config.infer_provider("demo-local"), "demo")


if __name__ == "__main__":
    unittest.main()
