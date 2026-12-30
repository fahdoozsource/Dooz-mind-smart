"""Record 31 (the owner directives): owner reset CLI, email-code integrity,
voiceprint auto-classify + approval gate, agent secrecy, TTS default,
tool lifecycle catalog. Fast sqlite/unit level only."""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _seed_auth_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE auth_users (id TEXT PRIMARY KEY, username TEXT, email TEXT, role TEXT);
        CREATE TABLE auth_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT);
        CREATE TABLE auth_email_codes (email TEXT, code_hash TEXT);
        CREATE TABLE auth_login_failures (key TEXT PRIMARY KEY, count INTEGER);
        CREATE TABLE auth_bio_cooldowns (user_id TEXT);
        CREATE TABLE owner_binding (k TEXT, v TEXT);
        CREATE TABLE face_profiles (id INTEGER PRIMARY KEY, user_id TEXT);
        CREATE TABLE biometric_challenges (id INTEGER PRIMARY KEY, user_id TEXT);
        CREATE TABLE face_embedder_refs (id INTEGER PRIMARY KEY, user_id TEXT);
        CREATE TABLE email_codes (email TEXT);
        CREATE TABLE voice_profiles (id INTEGER PRIMARY KEY, owner_id TEXT);
        CREATE TABLE lessons (id INTEGER PRIMARY KEY, body TEXT);
        CREATE TABLE chats (id INTEGER PRIMARY KEY, body TEXT);
        """
    )
    conn.execute(
        "INSERT INTO auth_users VALUES ('u1','fahdooooz','owner@example.com','owner')"
    )
    conn.execute("INSERT INTO auth_sessions VALUES ('t1','u1')")
    conn.execute("INSERT INTO auth_email_codes VALUES ('owner@example.com','h')")
    conn.execute("INSERT INTO auth_login_failures VALUES ('u1', 3)")
    conn.execute("INSERT INTO owner_binding VALUES ('device','u1')")
    conn.execute("INSERT INTO face_profiles (user_id) VALUES ('u1')")
    conn.execute("INSERT INTO biometric_challenges (user_id) VALUES ('u1')")
    conn.execute("INSERT INTO voice_profiles (owner_id) VALUES ('u1')")
    conn.execute("INSERT INTO lessons (body) VALUES ('درس مهم')")
    conn.execute("INSERT INTO chats (body) VALUES ('محادثة مهمة')")
    conn.commit()
    conn.close()


class TestOwnerResetCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "mind.sqlite3"
        _seed_auth_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def _count(self, table: str) -> int:
        conn = sqlite3.connect(str(self.db))
        try:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        finally:
            conn.close()

    def test_account_only_wipe_keeps_biometrics_and_lessons(self):
        from scripts.owner_reset_cli import wipe_account

        s = wipe_account(self.db, "fahdooooz", full_owner=False)
        self.assertTrue(s["account_deleted"])
        self.assertEqual(self._count("auth_users"), 0)
        self.assertEqual(self._count("auth_sessions"), 0)
        self.assertEqual(self._count("auth_email_codes"), 0)
        # Biometrics survive an account-only reset; chats/lessons always do.
        self.assertEqual(self._count("face_profiles"), 1)
        self.assertEqual(self._count("lessons"), 1)
        self.assertEqual(self._count("chats"), 1)

    def test_full_owner_wipe_clears_binding_and_biometrics(self):
        from scripts.owner_reset_cli import wipe_account

        s = wipe_account(self.db, "owner@example.com", full_owner=True)
        self.assertTrue(s["account_deleted"])
        self.assertEqual(self._count("owner_binding"), 0)
        self.assertEqual(self._count("face_profiles"), 0)
        self.assertEqual(self._count("biometric_challenges"), 0)
        self.assertEqual(self._count("voice_profiles"), 0)
        self.assertEqual(self._count("lessons"), 1)
        self.assertEqual(self._count("chats"), 1)

    def test_unknown_user_raises(self):
        from scripts.owner_reset_cli import wipe_account

        with self.assertRaises(LookupError):
            wipe_account(self.db, "nobody", full_owner=True)


class TestEmailCodeIntegrity(unittest.TestCase):
    def test_register_never_issues_unverified_session(self):
        src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertNotIn("unverified_no_smtp", src)
        self.assertIn("لن يتم أي تسجيل دخول قبل تأكيد الإيميل", src)

    def test_unverified_login_gate_and_owner_reset_email(self):
        auth_src = Path("zimil/ops/auth.py").read_text(encoding="utf-8")
        self.assertIn("EMAIL_UNVERIFIED", auth_src)
        web_src = Path("web_app.py").read_text(encoding="utf-8")
        self.assertIn("_owner_reset_email", web_src)
        self.assertIn("ZIMIL_OWNER_EMAIL", web_src)  # Record 32d: env-only, zero hardcoded personal email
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
            # 121 one-minute samples push the corpus over the 120-min goal.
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
