"""Record 36 tests: recognition-phrase lockout fix (normalize on set AND
verify), numbered Drive versions + choose-a-version pull with safety
upload, 2-day Drive health logic, per-agent specialty model routing +
DeepSeek direct provider, daily media caps, Firecrawl tool with free
fallback, voiceprint percent-only for regular users, strict seed #17,
and the no-external-identity sweep over shipped surfaces."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class TestPhraseLockout36(unittest.TestCase):
    def _store(self, td: str):
        from zimil.ops.auth import AuthStore

        return AuthStore(db_path=Path(td) / "zimil.ops.auth.sqlite3")

    def test_trailing_space_no_longer_locks_out(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            auth = self._store(td)
            self.assertTrue(auth.set_owner_passphrase("كلمة-سر-قوية-123"))
            # The old bug: verify did not strip, so phone-keyboard trailing
            # spaces made the correct phrase fail forever.
            self.assertTrue(auth.verify_owner_passphrase("كلمة-سر-قوية-123 "))
            self.assertTrue(auth.verify_owner_passphrase(" كلمة-سر-قوية-123"))
            self.assertTrue(auth.verify_owner_passphrase("كلمة-سر-قوية-123"))
            self.assertFalse(auth.verify_owner_passphrase("كلمة-غلط-123"))
            self.assertFalse(auth.verify_owner_passphrase(""))

    def test_set_strips_and_min_six(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            auth = self._store(td)
            self.assertTrue(auth.set_owner_passphrase("  secret6+  "))
            self.assertTrue(auth.verify_owner_passphrase("secret6+"))
            self.assertFalse(auth.set_owner_passphrase("abc12"))  # 5 chars < 6
            self.assertFalse(auth.set_owner_passphrase("   "))

    def test_unicode_normalization(self) -> None:
        import unicodedata

        with tempfile.TemporaryDirectory() as td:
            auth = self._store(td)
            decomposed = unicodedata.normalize("NFD", "café-2026")
            composed = unicodedata.normalize("NFC", decomposed)
            self.assertNotEqual(decomposed, composed)
            self.assertTrue(auth.set_owner_passphrase(decomposed))
            self.assertTrue(auth.verify_owner_passphrase(composed))


class TestDriveVersions36(unittest.TestCase):
    def test_parse_format_next(self) -> None:
        from zimil.ops.backup import format_drive_version_name, next_drive_version, parse_drive_version

        self.assertEqual(parse_drive_version("dooz-memory-v007-20261224-093015.json")["version"], 7)
        self.assertEqual(parse_drive_version("dooz-memory-v007-20261224-093015.json")["date_text"], "2026-12-24")
        self.assertIsNone(parse_drive_version("dooz-memory-20260101-120000.json")["version"])
        self.assertTrue(format_drive_version_name(3).startswith("dooz-memory-v003-"))
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(
                next_drive_version(["dooz-memory-v007-20261224-093015.json"], backups_dir=Path(td)), 8
            )

    def test_health_status_due_logic(self) -> None:
        from zimil.ops.backup import drive_health_status, record_drive_upload

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            now = 1_800_000_000.0
            self.assertTrue(drive_health_status(backups_dir=d, now=now)["due"])  # never uploaded
            record_drive_upload(
                {"uploaded_at": now - 3600, "name": "dooz-memory-v001-20261224-000000.json", "version": 1},
                backups_dir=d,
            )
            fresh = drive_health_status(backups_dir=d, now=now)
            self.assertFalse(fresh["due"])
            self.assertEqual(fresh["last_version"], 1)
            self.assertTrue(drive_health_status(backups_dir=d, now=now + 49 * 3600)["due"])

    def test_replace_version_uploads_safety_for_old_copy(self) -> None:
        from zimil.memory.router_memory import MemoryStore
        from zimil.ops import backup as bk

        with tempfile.TemporaryDirectory() as td:
            mem = MemoryStore(Path(td) / "m.sqlite3")
            mem.save_lesson(kind="lesson", title="الحالية", root_cause="س", fix="حل حالي كامل التفاصيل هنا",
                            status="verified", tags="")
            items = [
                {"id": "newest0001", "name": "dooz-memory-v005-20261224-120000.json", "modified_time": "t2", "size": 1},
                {"id": "oldver0002", "name": "dooz-memory-v002-20261220-120000.json", "modified_time": "t1", "size": 1},
            ]
            payload_old = {"verified": [{
                "kind": "lesson", "title": "نسخة قديمة للتجربة", "root_cause": "", "fix": "محتوى النسخة القديمة هنا",
                "status": "verified", "confidence": 0.9, "tags": "", "created_at": 1700000000.0,
            }], "candidates": []}
            calls: list[str] = []

            def fake_upload(memory, timeout=25):
                calls.append("upload")
                return {"name": "dooz-memory-v006-20261224-130000.json", "version": 6, "ok": True}

            with mock.patch.object(bk, "drive_list_backups", return_value=items), \
                 mock.patch.object(bk, "drive_upload_backup", side_effect=fake_upload), \
                 mock.patch.object(bk, "_drive_download_payload", return_value=("oldver0002", payload_old)) as dl, \
                 mock.patch.object(bk, "create_local_backup", return_value={"filename": "safety.json"}):
                res = bk.drive_replace_version(mem, "oldver0002")
                self.assertEqual(calls, ["upload"])  # current copy uploaded BEFORE replacing
                self.assertTrue(dl.called)
                self.assertEqual(res["safety_upload_version"], 6)
                self.assertEqual(res["version"], 2)
                titles = [v["title"] for v in mem.list_lessons(status="verified")]
                self.assertIn("نسخة قديمة للتجربة", titles)
                # latest version: no safety upload needed
                calls.clear()
                with mock.patch.object(bk, "_drive_download_payload", return_value=("newest0001", payload_old)):
                    bk.drive_replace_version(mem, "newest0001")
                self.assertEqual(calls, [])
                with self.assertRaises(ValueError):
                    bk.drive_replace_version(mem, "missing0000")


class TestAgentModels36(unittest.TestCase):
    def test_preferences_cover_every_agent(self) -> None:
        from zimil.brain.agents import AGENT_ROSTER
        from zimil.core.config import AGENT_MODEL_PREFERENCES, agent_model_preference

        ids = {a["id"] for a in AGENT_ROSTER}
        self.assertEqual(len(ids), 25)  # 53  # 49: +krombo/designauditor  # 48: +maestro  # 39: +gamedesigner/hrevaluator
        for aid in ids:
            self.assertIn(aid, AGENT_MODEL_PREFERENCES, aid)
            self.assertTrue(agent_model_preference(aid), aid)
        self.assertNotEqual(agent_model_preference("engineer"), agent_model_preference("judge"))

    def test_env_override_and_deepseek_infer(self) -> None:
        from zimil.core import config as c

        with mock.patch.dict(os.environ, {"ZIMIL_AGENT_MODELS": '{"engineer":"mistral/codestral-latest"}'}):
            self.assertEqual(c.agent_model_preference("engineer"), "mistral/codestral-latest")
            self.assertEqual(c.agent_model_preference("judge"), "deepseek-reasoner")
        self.assertEqual(c.infer_provider("deepseek-chat"), "deepseek")
        self.assertEqual(c.infer_provider("deepseek-reasoner"), "deepseek")
        self.assertEqual(c.infer_provider("deepseek-direct/deepseek-chat"), "deepseek")
        self.assertEqual(c.infer_provider("deepseek/deepseek-chat"), "openrouter")
        self.assertTrue(any(m["id"] == "deepseek-chat" and m["provider"] == "deepseek"
                            for m in c.build_available_models()))

    def test_candidate_models_prefers_specialty_when_configured(self) -> None:
        from zimil.memory.router_memory import MemoryStore, ModelRouter, RuntimeConfigStore
        from tools.registry import ToolRegistry

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            router = ModelRouter(
                MemoryStore(root / "m.sqlite3"),
                RuntimeConfigStore(path=root / "cfg.json"),
                ToolRegistry(),
            )
            router.runtime_cfg.update({"active_model": "auto"})
            env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
            with mock.patch.dict(os.environ, env, clear=True):
                plain = router._candidate_models(tier="deep", specialist_id="engineer")
                self.assertNotEqual(plain[0], "deepseek-chat")
            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}, clear=False):
                preferred = router._candidate_models(tier="deep", specialist_id="engineer")
                self.assertEqual(preferred[0], "deepseek-chat")


class TestMediaCapsAndFirecrawl36(unittest.TestCase):
    def test_today_count_and_caps(self) -> None:
        import tools.builtin as tb

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            now_ms = int(time.time() * 1000)
            (d / f"zimil-img-{now_ms}.jpg").write_bytes(b"x")
            (d / f"zimil-img-{now_ms - 86400000}.jpg").write_bytes(b"x")  # yesterday
            self.assertEqual(tb._media_today_count(d, r"zimil-img-(\d{13})"), 1)
            vdir = Path(td) / "vids"; vdir.mkdir()
            (vdir / f"zimil_{int(time.time())}_abc123.mp4").write_bytes(b"x")
            self.assertEqual(tb._media_today_count(vdir, r"zimil_(\d{10})_"), 1)
            with mock.patch.object(tb.config, "get_generated_dir", return_value=d), \
                 mock.patch.dict(os.environ, {"ZIMIL_IMAGE_DAILY_CAP": "1"}):
                res = tb._tool_generate_image({"prompt": "a cat"}, None)
                self.assertFalse(res.get("ok"))
                self.assertIn("حد توليد الصور", res.get("error") or "")
            with mock.patch.object(tb.config, "get_generated_videos_dir", return_value=vdir), \
                 mock.patch.dict(os.environ, {"ZIMIL_VIDEO_DAILY_CAP": "1"}):
                resv = tb._tool_generate_video({"prompt": "waves"}, None)
                self.assertFalse(resv.get("ok"))
                self.assertIn("حد توليد الفيديو", resv.get("error") or "")

    def test_firecrawl_fallback_and_key_path(self) -> None:
        import json as _json

        import tools.builtin as tb

        fake_clean = {"ok": True, "text": "نص الصفحة النظيف", "title": "T"}
        with mock.patch.object(tb, "_tool_fetch_webpage_clean", return_value=dict(fake_clean)), \
             mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}, clear=False):
            env = {k: v for k, v in os.environ.items() if k != "FIRECRAWL_API_KEY"}
            with mock.patch.dict(os.environ, env, clear=True):
                res = tb._tool_firecrawl_scrape({"url": "https://example.com/x"}, None)
            self.assertTrue(res.get("ok"))
            self.assertEqual(res.get("source"), "builtin-clean-fetch")

            class _Resp:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self):
                    return _json.dumps({"success": True, "data": {"markdown": "# صفحة\nمحتوى"}}).encode("utf-8")

            with mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": "fc-test"}, clear=True), \
                 mock.patch.object(tb.urllib.request, "urlopen", return_value=_Resp()):
                res2 = tb._tool_firecrawl_scrape({"url": "https://example.com/y"}, None)
            self.assertTrue(res2.get("ok"))
            self.assertEqual(res2.get("source"), "firecrawl")
            self.assertIn("محتوى", res2.get("markdown") or "")

            res3 = tb._tool_firecrawl_scrape({"url": "ftp://bad"}, None)
            self.assertFalse(res3.get("ok"))

    def test_firecrawl_registered_42_tools(self) -> None:
        from tools.builtin import register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry(); register_builtin_tools(reg)
        names = [(x.get("name") if isinstance(x, dict) else x.name) for x in reg.list_tools()]
        self.assertEqual(len(names), 62)  # 52: +humanlike_check/browser_check/project_review  # 51: +agent_move  # 50: +project_preview  # 39: +sandbox_profiles/credential/knowledge/router
        self.assertIn("firecrawl_scrape", names)


class TestWiringAndSweep36(unittest.TestCase):
    def test_seed17_seeded(self) -> None:
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            rules = RulesStore(db_path=str(Path(td) / "m.sqlite3"))
            self.assertEqual(rules.ensure_defaults(), 57)  # 56: +hardest/vault/voice-speed seeds  # 55: +hygiene/intent seeds  # 54: +3 strict seeds  # 52: +ask-first/sandbox/humanlike seed  # 50: +orthography seed  # 49: +learning seed  # 39: +privacy/audience/7x seed  # 38: +5 strict seeds (five-rounds/digits/free-chat/branch-drive/app-link)
            titles = [r.get("title") or "" for r in rules.list_rules()]
            self.assertTrue(any("فرعاً معزولاً" in t for t in titles))  # 38: rule 17 replaced by branch model

    def test_backend_and_ui_wiring(self) -> None:
        web = Path("web_app.py").read_text(encoding="utf-8")
        for needle in ("/api/backups/drive/replace-version", "_zimil_drive_health_check", "drive_health"):
            self.assertIn(needle, web)
        v2 = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        for needle in ("data-zdrivever", "data-znotdrive", "data-zmemverify", "بصمة صوتك بتتجهز", "open-version"):  # 38: branch pull
            self.assertIn(needle, v2)
        self.assertIn("state.isOwner) ? vpSamples.map", v2)
        app = Path("ui/app.js").read_text(encoding="utf-8")
        self.assertIn("auth-phrase-input').value.trim()", app)
        self.assertIn("owner-phrase-input').value.trim()", app)
        idx = Path("ui/index.html").read_text(encoding="utf-8")
        self.assertIn("اسحب نسخة من Drive (كل النسخ المرقّمة)", idx)
        self.assertIn("6 أحرف على الأقل", idx)

    def test_no_external_identity_in_shipped_surfaces(self) -> None:
        surfaces = ["README.md", "CONTINUITY.md", "ui/zimil-v2.js", "ui/app.js", "ui/index.html"]
        banned = ["amrporto", "arena.ai/agent/", "Claude-Code", "ChatGPT", "سجلا الجسر"]
        for rel in surfaces:
            txt = Path(rel).read_text(encoding="utf-8").lower()
            for needle in banned:
                self.assertNotIn(needle.lower(), txt, f"{needle} leaked into {rel}")

    def test_voice_learning_percent_present(self) -> None:
        from zimil.voice.voice_guard import VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            vs = VoiceProfileStore(Path(td) / "m.sqlite3")
            vs.enroll({"bands": [1, 2, 3, 4], "duration_s": 30.0, "f0_hz": 110}, mood="normal", owner_id="u1")
            st = vs.learning_status("u1")
            self.assertIn("percent", st)
            self.assertGreaterEqual(int(st["percent"]), 0)
            self.assertLessEqual(int(st["percent"]), 100)


if __name__ == "__main__":
    unittest.main()
