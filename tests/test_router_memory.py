"""Unit tests for router_memory.py (memory, chats, cache, breaker, router)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import zimil.core.config as config
from zimil.memory.router_memory import (
    ChatStore,
    CircuitBreaker,
    MemoryStore,
    ModelRouter,
    RuntimeConfigStore,
    _call_gemini,
    _extract_learn_items,
    atomic_write_text,
    classify_prompt,
    normalize_tags,
    sanitize_output,
)
from tools import ToolContext, build_default_registry

_ISOLATED_ENV = {
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GROQ_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "OLLAMA_BASE_URL": "",
    "DOOZ_ACCESS_TOKEN": "",
    "GITHUB_TOKEN": "",
}


class TestMemoryAndChats(unittest.TestCase):
    def setUp(self) -> None:
        env_patch = mock.patch.dict("os.environ", _ISOLATED_ENV, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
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

        def fake_invoke(model_id, messages, system_prompt, thinking_level, include_thoughts=True):
            calls.append(model_id)
            if model_id == "gemini-3.5-flash-lite":
                raise RuntimeError("429 quota exceeded")
            return "تمت الإجابة من النموذج البديل.", "خطوة تفكير تجريبية"

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch.object(self.router, "_invoke_model_once", side_effect=fake_invoke):
                res = self.router.generate([{"role": "user", "content": "مرحبا"}], "مرحبا", ctx)
                self.assertEqual(res["model"], "gemini-3.8-flash")
                self.assertIn("النموذج البديل", res["reply"])
                self.assertEqual(res["thinking"], "خطوة تفكير تجريبية")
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
        self.assertEqual(config.infer_provider("auto"), "auto")
        self.assertEqual(config.infer_provider("gemini-3.5-flash-lite"), "gemini")
        self.assertEqual(config.infer_provider("claude-sonnet-4"), "anthropic")
        self.assertEqual(config.infer_provider("groq/llama-3.3-70b"), "groq")
        self.assertEqual(config.infer_provider("ollama/qwen2.5"), "ollama")
        self.assertEqual(config.infer_provider("demo-local"), "demo")

    def test_classify_prompt_tiers(self) -> None:
        self.assertEqual(classify_prompt("مرحبا كيف حالك")["tier"], "fast")
        self.assertEqual(classify_prompt("اشرح الفرق بين الخوارزميات")["tier"], "balanced")
        self.assertEqual(classify_prompt("راجع https://github.com/exampleowner/Dooz-mind-smart")["tier"], "deep")
        self.assertEqual(classify_prompt("ا" * 520)["tier"], "deep")
        self.assertEqual(classify_prompt("```python\nprint(1)\n```")["thinking_level"], "medium")
        self.assertEqual(classify_prompt("فكر بعمق وحلل برهان كامل")["thinking_level"], "high")
        # v1.5.1 regressions from Termux screenshots:
        repo_route = classify_prompt("ابحث كدة وقولي المفيد والمشروع شغال ازاي", session_repo="exampleowner/Zimil")
        self.assertEqual(repo_route["tier"], "deep")
        self.assertEqual(repo_route["thinking_level"], "medium")
        cap_route = classify_prompt("عندك وصول دلوقتي ل اي ملفات في جيتهب أو وصول ل جيتهب ؟")
        self.assertEqual(cap_route["tier"], "balanced")
        self.assertEqual(cap_route["thinking_level"], "low")

    def test_v151_tool_loop_guard_and_empty_recovery(self) -> None:
        self.cfg.update({"active_model": "auto"})
        ctx = ToolContext(source="web", allow_write=True, memory_api=self.memory, session_repo="exampleowner/Zimil")
        calls = {"n": 0}

        def fake_invoke(*_args, **_kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return '<<TOOL>>{"name":"github_read_file","args":{"repo":"exampleowner/Zimil"}}<</TOOL>>', ""
            if calls["n"] == 2:
                # Duplicate call should be blocked by loop guard without re-executing the tool!
                return '<<TOOL>>{"name":"github_read_file","args":{"repo":"exampleowner/Zimil"}}<</TOOL>>', ""
            if calls["n"] == 3:
                # Empty intermediate text should be nudged cleanly instead of restarting loop.
                return "", "thought only"
            return "تم التلخيص من البيانات المتاحة بنجاح.", ""

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch.object(self.router, "_invoke_model_once", side_effect=fake_invoke):
                res = self.router.generate([{"role": "user", "content": "ابحث كدة في المشروع"}], "ابحث كدة في المشروع", ctx)
                self.assertEqual(res["reply"], "تم التلخيص من البيانات المتاحة بنجاح.")
                self.assertEqual(calls["n"], 4)
                # Tool executed only once despite two identical tool requests.
                self.assertEqual(res["tools_used"].count("github_read_file"), 1)
                self.assertTrue(any("إيقاف تكرار" in s.get("title", "") for s in res["steps"]))

    def test_legacy_db_migration(self) -> None:
        legacy_db = self.root / "legacy.sqlite3"
        conn = sqlite3.connect(str(legacy_db))
        conn.execute(
            """
            CREATE TABLE memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                key_hash TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                root_cause TEXT NOT NULL DEFAULT '',
                fix TEXT NOT NULL DEFAULT '',
                payload TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO memory(kind, key_hash, title, root_cause, fix, payload, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("lesson", "legacyhash1", "درس قديم", "سبب قديم", "حل قديم", "{}", 100.0),
        )
        conn.commit()
        conn.close()

        migrated = MemoryStore(db_path=legacy_db, md_log_path=self.root / "legacy_decisions.md")
        items = migrated.list_lessons(10)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "درس قديم")
        self.assertEqual(items[0]["status"], "verified")
        self.assertEqual(items[0]["source_model"], "user")
        self.assertEqual(items[0]["confidence"], 1.0)
        self.assertEqual(items[0]["uses"], 0)

    def test_candidate_isolation_verify_and_export(self) -> None:
        self.memory.save_lesson("bug", "مشكلة موثّقة", "alias قديم", "إزالة alias", status="verified", source_model="user")
        self.memory.save_lesson(
            "bug",
            "اقتراح غير مراجع",
            "تخمين غير مؤكد",
            "حل غير موثّق بعد",
            status="candidate",
            source_model="gemini-3.8-flash",
            confidence=0.65,
            evidence="ai_extracted",
        )
        stats = self.memory.stats()
        self.assertEqual(stats["verified"], 1)
        self.assertEqual(stats["candidates"], 1)

        # Prompt injection recalls ONLY verified lessons and increments uses.
        sys_prompt, mem_hits, _ = self.router._build_system_prompt("مشكلة موثّقة اقتراح غير مراجع")
        self.assertEqual(mem_hits, 1)
        self.assertIn("مشكلة موثّقة", sys_prompt)
        self.assertNotIn("اقتراح غير مراجع", sys_prompt)
        self.assertEqual(self.memory.stats()["total_uses"], 1)

        # Promote candidate via verify_lesson
        cand = self.memory.list_lessons(10, status="candidate")[0]
        promoted = self.memory.verify_lesson(cand["id"])
        self.assertIsNotNone(promoted)
        self.assertEqual(promoted["status"], "verified")
        self.assertEqual(promoted["confidence"], 1.0)
        self.assertEqual(self.memory.stats()["candidates"], 0)
        self.assertEqual(self.memory.stats()["verified"], 2)
        self.assertIn("اقتراح غير مراجع", (self.root / "decisions.md").read_text(encoding="utf-8"))

        exported = self.memory.export_memory()
        self.assertEqual(exported["version"], config.APP_VERSION)
        self.assertEqual(len(exported["verified"]), 2)
        self.assertEqual(len(exported["candidates"]), 0)

    def test_auto_router_extracts_learn_candidates_and_strips_tag(self) -> None:
        self.cfg.update({"active_model": "auto", "include_thoughts": True})
        ctx = ToolContext(source="web", allow_write=False, memory_api=self.memory)
        raw_reply = (
            "السبب هو وجود اختصار قديم.\n"
            '<<LEARN>>{"kind":"lesson","title":"تعارض alias","root_cause":"اختصار قديم","fix":"إزالته من .bashrc"}<</LEARN>>'
        )
        self.assertEqual(len(_extract_learn_items(raw_reply)), 1)
        self.assertEqual(len(_extract_learn_items("<<LEARN>>{bad json<</LEARN>>")), 0)
        self.assertNotIn("<<LEARN>>", sanitize_output(raw_reply))

        def fake_invoke(model_id, messages, system_prompt, thinking_level, include_thoughts=True):
            self.assertEqual(model_id, "gemini-3.8-flash")
            self.assertEqual(thinking_level, "medium")
            self.assertTrue(include_thoughts)
            return raw_reply, "فحصت الكود واكتشفت تعارض الاختصار."

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch.object(self.router, "_invoke_model_once", side_effect=fake_invoke):
                res = self.router.generate(
                    [{"role": "user", "content": "راجع خطأ الكود"}],
                    "راجع خطأ الكود",
                    ctx,
                )
        self.assertNotIn("<<LEARN>>", res["reply"])
        self.assertEqual(res["routing_reason"], "deep: code/analysis (fast-medium)")
        self.assertEqual(res["thinking"], "فحصت الكود واكتشفت تعارض الاختصار.")
        self.assertEqual(res["learned_candidates"], 1)
        self.assertEqual(self.memory.stats()["candidates"], 1)
        self.assertEqual(self.memory.stats()["verified"], 0)

        learn_cmd = self.router.generate([{"role": "user", "content": "/learn"}], "/learn", ctx)
        self.assertIn("تعارض alias", learn_cmd["reply"])

    def test_call_gemini_separates_thought_parts_rest(self) -> None:
        captured = {}

        def fake_post(url, payload, headers, timeout):
            captured["url"] = url
            captured["payload"] = payload
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "ملخص التفكير الفعلي", "thought": True},
                                {"text": "الإجابة النهائية النظيفة"},
                            ]
                        }
                    }
                ]
            }

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch.dict("sys.modules", {"google": None, "google.genai": None}):
                with mock.patch("zimil.providers.router_providers._http_post_json", side_effect=fake_post):
                    text, thought = _call_gemini(
                        "gemini-3.8-flash",
                        [{"role": "user", "content": "اختبار"}],
                        "system",
                        "high",
                        15,
                        include_thoughts=True,
                    )
        self.assertEqual(text, "الإجابة النهائية النظيفة")
        self.assertEqual(thought, "ملخص التفكير الفعلي")
        self.assertTrue(captured["payload"]["generationConfig"]["thinkingConfig"]["includeThoughts"])
        self.assertEqual(captured["payload"]["generationConfig"]["thinkingConfig"]["thinkingLevel"], "high")

    def test_tags_migration_filtering_and_import_forces_candidate(self) -> None:
        self.assertEqual(normalize_tags(["Termux", " python ", "TERMUX", "عربي/ممتاز"]), "termux,python,عربي-ممتاز")
        self.assertEqual(normalize_tags("sqlite، github, termux"), "sqlite,github,termux")

        # Migrate a v2.3 schema (has status/uses, missing tags)
        v23_db = self.root / "v23.sqlite3"
        conn = sqlite3.connect(str(v23_db))
        conn.execute(
            """
            CREATE TABLE memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                key_hash TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                root_cause TEXT NOT NULL DEFAULT '',
                fix TEXT NOT NULL DEFAULT '',
                payload TEXT NOT NULL,
                created_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'verified',
                source_model TEXT NOT NULL DEFAULT 'user',
                confidence REAL NOT NULL DEFAULT 1.0,
                evidence TEXT NOT NULL DEFAULT '',
                uses INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            "INSERT INTO memory(kind, key_hash, title, root_cause, fix, payload, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("bug", "h_v23", "خطأ قديم 23", "سبب", "حل", "{}", 200.0),
        )
        conn.commit()
        conn.close()
        migrated = MemoryStore(db_path=v23_db, md_log_path=self.root / "v23_decisions.md")
        self.assertEqual(migrated.list_lessons(10)[0]["tags"], "")

        # Category & tag filtering and recall scoring
        self.memory.save_lesson("github", "قراءة المستودعات", "alias", "استخدم github_read_file", tags="github,read-only")
        self.memory.save_lesson("security", "منع تسريب المفاتيح", "env", "لا ترفع .env", tags=["security", "termux"])
        self.assertEqual(len(self.memory.list_lessons(10, kind="github")), 1)
        self.assertEqual(len(self.memory.list_lessons(10, tag="termux")), 1)
        self.assertIn("termux", self.memory.list_tags())
        hits = self.memory.search_lessons("read-only", limit=3, status="verified")
        self.assertEqual(hits[0]["title"], "قراءة المستودعات")

        # <<LEARN>> with tags
        learned = _extract_learn_items(
            '<<LEARN>>{"kind":"tool","title":"فحص JSON","root_cause":"صيغة","fix":"تحقق قبل الحفظ","tags":["json","tool"]}<</LEARN>>'
        )
        self.assertEqual(learned[0]["tags"], "json,tool")

        # import_memory strictly forces candidate even when payload claims verified + confidence 1.0
        result = self.memory.import_memory(
            {
                "verified": [
                    {
                        "kind": "bug",
                        "title": "درس مستورد",
                        "root_cause": "تأخر شبكة",
                        "fix": "اعزل الاختبارات عن .env",
                        "status": "verified",
                        "confidence": 1.0,
                        "tags": ["termux", "tests"],
                    },
                    {
                        "kind": "bug",
                        "title": "درس مستورد",
                        "root_cause": "تأخر شبكة",
                        "fix": "اعزل الاختبارات عن .env",
                    },
                    {"title": "ناقص الحل"},
                ]
            }
        )
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["skipped_duplicates"], 1)
        self.assertEqual(result["skipped_invalid"], 1)
        cand = self.memory.list_lessons(10, status="candidate")
        self.assertEqual(len(cand), 1)
        self.assertEqual(cand[0]["status"], "candidate")
        self.assertLessEqual(cand[0]["confidence"], 0.75)
        self.assertEqual(cand[0]["tags"], "termux,tests")
        self.assertTrue(cand[0]["evidence"].startswith("json_import"))

    def test_v15_sessions_conflicts_feedback_usage_and_steps(self) -> None:
        # Per-session repo isolation & cross-session search
        self.chats.set_chat_repo("exampleowner/Dooz-mind-smart", chat_id=self.chats.summary_payload()["active_id"])
        self.chats.append_message("user", "مراجعة ملف الذاكرة")
        created = self.chats.create_chat("مشروع ثان")
        s2_id = created["active_id"]
        self.assertEqual(created["active_chat"]["github_repo"], "")
        self.assertIn("Dooz-mind-smart", self.chats.other_sessions_context(exclude_chat_id=s2_id))
        hits = self.chats.search_other_sessions("الذاكرة", exclude_chat_id=s2_id)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["github_repo"], "exampleowner/Dooz-mind-smart")

        # Conflict / duplicate / clean detection
        self.memory.save_lesson("security", "منع رفع ملف البيئة", "تسريب مفاتيح", "لا ترفع ملف .env إلى Git")
        self.memory.save_lesson("security", "منع رفع ملف البيئة", "تجربة", "ارفع ملف .env دائماً مع الكود", status="candidate")
        cand = self.memory.list_lessons(5, status="candidate")[0]
        conf = self.memory.detect_conflicts(cand["id"])
        self.assertEqual(conf["status"], "conflict")

        # Stale review + feedback boost/demote
        old_id = conf["matches"][0]["id"]
        conn = sqlite3.connect(str(self.root / "mem.sqlite3"))
        conn.execute("UPDATE memory SET created_at = 1000, updated_at = 1000, reviewed_at = 1000 WHERE id = ?", (old_id,))
        conn.commit()
        conn.close()
        self.assertEqual(len(self.memory.list_lessons(10, status="stale")), 1)
        self.memory.record_feedback(old_id, "reviewed")
        self.assertEqual(len(self.memory.list_lessons(10, status="stale")), 0)

        # Pricing (verified Gemini rates vs unpriced -> None)
        self.assertIsNotNone(config.estimate_model_cost("gemini-3.5-flash-lite", 1_000_000, 1_000_000))
        self.assertAlmostEqual(config.estimate_model_cost("gemini-3.5-flash-lite", 1_000_000, 1_000_000), 2.80, places=4)
        self.assertIsNone(config.estimate_model_cost("custom-unknown-model", 1000, 1000))

        self.memory.log_usage("gemini-3.8-flash", "gemini", "owner", 1000, 500, 0, 200, latency_ms=100)
        self.memory.log_usage("custom-unknown-model", "openai", "owner", 500, 500, 0, 0, latency_ms=120)
        summary = self.memory.usage_summary(days=7)
        self.assertEqual(summary["totals"]["requests"], 2)
        self.assertEqual(summary["totals"]["unpriced_requests"], 1)

        # Live event_cb step emission during router.generate
        events: list[tuple[str, dict]] = []
        ctx = ToolContext(source="web", allow_write=True, memory_api=self.memory, chats_api=self.chats, chat_id=s2_id, session_repo="")
        res = self.router.generate([{"role": "user", "content": "مرحبا"}], "مرحبا", ctx, event_cb=lambda ev, data: events.append((ev, data)))
        self.assertTrue(any(ev == "step" for ev, _ in events))
        self.assertTrue(len(res["steps"]) >= 1)


if __name__ == "__main__":
    unittest.main()
