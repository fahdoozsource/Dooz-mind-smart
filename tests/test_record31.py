"""Record 31 (the owner directives): owner reset CLI, email-code integrity,
voiceprint auto-classify + approval gate, agent secrecy, TTS default,
tool lifecycle catalog. Fast sqlite/unit level only."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TestOwnerResetCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "mind.sqlite3"
        from zimil.ops.auth import AuthStore

        self.store = AuthStore(self.db)
        self.owner = self.store.setup_owner("fahdoooz", "old-owner-pass-123")
        self.store.bind_owner_device("phone-fp")
        self.store.set_owner_passphrase_local("owner-phrase-123")
        self.old_session = self.store.create_session_for_user(self.owner["id"])
        self.store.create_user("member1", "member-pass-123")

    def tearDown(self):
        self.tmp.cleanup()

    def test_password_reset_keeps_owner_and_revokes_sessions(self):
        from scripts.owner_reset_cli import reset_owner_password

        result = reset_owner_password(self.db, "new-owner-pass-456")
        self.assertTrue(result["ok"])
        self.assertEqual(result["username"], "fahdoooz")
        self.assertTrue(self.store.has_owner())
        self.assertIsNone(self.store.get_session_user(self.old_session))
        self.assertIsNone(self.store.authenticate("fahdoooz", "old-owner-pass-123"))
        self.assertIsNotNone(self.store.authenticate("fahdoooz", "new-owner-pass-456"))
        self.assertEqual(len(self.store.list_users()), 2)

    def test_phrase_change_is_local_and_revokes_sessions(self):
        from scripts.owner_reset_cli import set_owner_phrase

        result = set_owner_phrase(self.db, "new-owner-phrase-456")
        self.assertTrue(result["ok"])
        self.assertEqual(result["username"], "fahdoooz")
        self.assertTrue(self.store.verify_owner_passphrase("new-owner-phrase-456"))
        self.assertFalse(self.store.verify_owner_passphrase("owner-phrase-123"))
        self.assertIsNone(self.store.get_session_user(self.old_session))

    def test_mode_reset_keeps_password_and_owner_account(self):
        from scripts.owner_reset_cli import reset_owner_mode

        result = reset_owner_mode(self.db)
        self.assertTrue(result["ok"])
        self.assertEqual(result["username"], "fahdoooz")
        self.assertTrue(self.store.has_owner())
        self.assertFalse(self.store.has_owner_passphrase())
        self.assertEqual(self.store.owner_device_fp(), "")
        self.assertIsNotNone(self.store.authenticate("fahdoooz", "old-owner-pass-123"))
        self.assertEqual(len(self.store.list_users()), 2)

    def test_unknown_owner_raises(self):
        from scripts.owner_reset_cli import reset_owner_password

        empty_db = Path(self.tmp.name) / "empty.sqlite3"
        with self.assertRaises(LookupError):
            reset_owner_password(empty_db, "new-owner-pass-456")

    def test_server_stop_guard_falls_back_to_proc_and_fails_closed(self):
        from unittest import mock

        from scripts.owner_reset_cli import _server_running

        proc = Path(self.tmp.name) / "proc"
        process = proc / "1234"
        process.mkdir(parents=True)
        cmdline = process / "cmdline"
        cmdline.write_bytes(b"python3\\x00web_app.py\\x00")
        with mock.patch("scripts.owner_reset_cli.shutil.which", return_value=None):
            self.assertTrue(_server_running(proc_root=proc))
            cmdline.write_bytes(b"python3\\x00other.py\\x00")
            self.assertFalse(_server_running(proc_root=proc))
            self.assertTrue(_server_running(proc_root=proc / "unavailable"))


class TestEmailCodeIntegrity(unittest.TestCase):
    def test_register_never_issues_unverified_session(self):
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertNotIn("unverified_no_smtp", src)
        self.assertIn("لن يتم أي تسجيل دخول قبل تأكيد الإيميل", src)

    def test_unverified_login_gate_and_termux_owner_recovery(self):
        auth_src = Path("zimil/ops/auth.py").read_text(encoding="utf-8")
        self.assertIn("EMAIL_UNVERIFIED", auth_src)
        web_src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertNotIn("_owner_reset_email", web_src)
        self.assertNotIn("ZIMIL_OWNER_EMAIL", web_src)
        self.assertIn("Termux فقط", web_src)
        self.assertNotIn("fahdfarouk94@gmail.com", web_src)


class TestVoiceprintAutoGate(unittest.TestCase):
    def test_auto_mood_classification(self):
        from web_app import _zimil_auto_voice_mood

        self.assertEqual(_zimil_auto_voice_mood("auto", {"rms": 0.25, "f0_hz": 150}), "loud")
        self.assertEqual(_zimil_auto_voice_mood("auto", {"rms": 0.10, "f0_hz": 240}), "happy")
        self.assertEqual(_zimil_auto_voice_mood("auto", {"rms": 0.05, "f0_hz": 125}), "tired")
        self.assertEqual(_zimil_auto_voice_mood("auto", {"rms": 0.02, "f0_hz": 180}), "calm")
        self.assertEqual(_zimil_auto_voice_mood("auto", {"rms": 0.09, "f0_hz": 170}), "normal")
        self.assertEqual(_zimil_auto_voice_mood(None, {}), "normal")
        self.assertEqual(_zimil_auto_voice_mood("loud", {"rms": 0.01, "f0_hz": 90}), "loud")

    def test_corpus_and_approval_gate(self):
        from zimil.voice.voice_guard import VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            store = VoiceProfileStore(Path(td) / "v.sqlite3")
            st = store.get_settings("u1")
            self.assertFalse(st["approved"])
            self.assertFalse(st["analysis_complete"])
            feats = {"f0_hz": 150.0, "rms": 0.1, "duration_s": 3.0, "bands": [1.0, 2.0, 3.0, 4.0]}
            store.enroll(feats, mood="normal", owner_id="u1")
            st = store.get_settings("u1")
            self.assertLess(st["corpus_minutes"], 120.0)
            self.assertFalse(st["analysis_complete"])
            store.approve(owner_id="u1")
            self.assertTrue(store.get_settings("u1")["approved"])
            long_feats = {"f0_hz": 150.0, "rms": 0.1, "duration_s": 60.0, "bands": [1.0, 2.0, 3.0, 4.0]}
            for _ in range(121):
                store.enroll(long_feats, mood="normal", owner_id="u1")
            st = store.get_settings("u1")
            self.assertGreaterEqual(st["corpus_minutes"], 120.0)
            self.assertTrue(st["analysis_complete"])


class TestAgentSecrecy(unittest.TestCase):
    def test_public_overview_names_nobody(self):
        from zimil.brain.agents import AGENT_ROSTER
        from zimil.core.privacy_shield import public_agents_overview

        text = public_agents_overview()
        for a in AGENT_ROSTER:
            self.assertNotIn(a["name"], text)
        self.assertNotIn("متخصص", text)

    def test_voice_rules(self):
        from zimil.brain.agents import voice_rule

        public = voice_rule(False)
        owner = voice_rule(True)
        self.assertIn("ZiMiL", public)
        self.assertIn("ممنوع", public)
        self.assertIn("المالك", owner)
        self.assertNotEqual(public, owner)

    def test_frontend_gates(self):
        v2 = Path("ui/zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("is-regular-user", v2)
        self.assertIn('class="zimil-owner-only"', v2)
        self.assertNotIn("zvp-mood", v2)
        self.assertIn("liveChatId", v2)


class TestTtsDefault(unittest.TestCase):
    def test_flash_without_lite_is_first(self):
        import zimil.core.config as config

        ids = [m["id"] for m in config.DEFAULT_TTS_MODELS]
        self.assertEqual(ids[0], "gemini-3.8-flash-tts")
        self.assertIn("gemini-3.8-flash-lite-tts", ids)


class TestToolCatalog(unittest.TestCase):
    def test_groups_and_problems(self):
        from zimil.studio.tool_catalog import build_catalog

        c = build_catalog([{"name": "design_check", "summary": "فحص التصميم"}])
        self.assertGreaterEqual(c["installed_count"], 1)
        self.assertTrue(any(t["id"] == "design_check" for t in c["installed"]))
        problem_ids = {p["id"] for p in c["problems"]}
        self.assertIn("playwright-browser", problem_ids)
        for item in c["available"]:
            self.assertIn("install_cmd", item)


if __name__ == "__main__":
    unittest.main()
