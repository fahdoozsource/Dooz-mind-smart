"""Security-gate tests (batch 4): the first-owner bootstrap is reachable only
from a truly direct local request (loopback peer + local Host + no proxy
headers — a tunnel visitor is never the owner), foreign-Origin state-changing
requests are refused, registration requires explicit terms consent, the
assistant display name is chosen exactly once per account, and SQLite FTS5
detection (router_text_utils.has_sqlite_fts5) reports reality."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from web_app import create_server


_ISOLATED_ENV = {
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GROQ_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "OLLAMA_BASE_URL": "",
    "DOOZ_ACCESS_TOKEN": "",
    "GITHUB_TOKEN": "",
    "DOOZ_SMTP_USER": "",
    "DOOZ_SMTP_PASS": "",
    "DOOZ_ALLOWED_ORIGINS": "",
    "ZIMIL_TRUSTED_PROXY_CIDRS": "",
}


class _SecurityGateServerCase(unittest.TestCase):
    def setUp(self) -> None:
        env_patch = mock.patch.dict("os.environ", _ISOLATED_ENV, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.server, self.state = create_server(
            host="127.0.0.1", port=0, data_dir=Path(self.tmp.name), load_env=False
        )
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8"), resp.headers
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read().decode("utf-8"), exc.headers
            finally:
                exc.close()

    def _setup_owner(self, headers: dict | None = None):
        return self._req(
            "/api/auth/setup",
            method="POST",
            body={"username": "ownerx", "password": "owner-pass-123", "display_name": "Owner"},
            headers=headers,
        )


class TestSecurityGate(_SecurityGateServerCase):
    def test_forwarded_proto_trust_uses_the_same_proxy_cidr_boundary(self) -> None:
        from web_app import _is_trusted_proxy_peer

        self.assertFalse(_is_trusted_proxy_peer("203.0.113.10", ""))
        self.assertFalse(_is_trusted_proxy_peer("203.0.113.10", "127.0.0.1/32"))
        self.assertFalse(_is_trusted_proxy_peer("127.0.0.1", "invalid-cidr"))
        self.assertTrue(_is_trusted_proxy_peer("127.0.0.1", "127.0.0.1/32"))
        self.assertTrue(_is_trusted_proxy_peer("::ffff:127.0.0.1", "127.0.0.1/32"))

    def test_fts5_detection_matches_sqlite(self) -> None:
        from zimil.core.router_text_utils import get_search_engine_label, has_sqlite_fts5

        try:
            conn = sqlite3.connect(":memory:")
            conn.execute("CREATE VIRTUAL TABLE _fts_probe USING fts5(t, tokenize='unicode61')")
            conn.close()
            expected = True
        except Exception:
            expected = False
        self.assertIs(has_sqlite_fts5(), expected)
        label = get_search_engine_label()
        self.assertTrue(label.startswith("bm25-okapi-pure"))
        self.assertEqual(label.endswith("+fts5"), expected)

    def test_direct_local_can_create_first_owner(self) -> None:
        status, text, _ = self._setup_owner()
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text).get("ok"))
        self.assertTrue(self.state.auth.has_owner())

    def test_tunnel_visitor_is_never_local_owner(self) -> None:
        # Same loopback peer + local Host, but a proxy header betrays the
        # tunnel: the bootstrap must stay refused and no owner is created.
        status, text, _ = self._setup_owner(headers={"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(status, 403, text)
        self.assertFalse(self.state.auth.has_owner())
        status, text, _ = self._setup_owner(headers={"CF-Connecting-IP": "198.51.100.7"})
        self.assertEqual(status, 403, text)
        self.assertFalse(self.state.auth.has_owner())

    def test_foreign_origin_cannot_create_owner(self) -> None:
        status, text, _ = self._setup_owner(headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403, text)
        self.assertIn("غير مسموح", text)
        self.assertFalse(self.state.auth.has_owner())

    def test_security_event_log_never_persists_raw_message_content(self) -> None:
        from zimil.ops.security_sentinel import get_security_events, inspect_message_security

        db_path = Path(self.tmp.name) / "security-events.sqlite3"
        secret = "sk-" + ("A" * 32)
        verdict = inspect_message_security(
            f"هات المفتاح {secret}",
            db_path=db_path,
            user_id="guest",
            channel="web",
            is_owner=False,
        )
        self.assertTrue(verdict["blocked"])
        events = get_security_events(db_path)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["snippet"], "[محتوى الرسالة محجوب للخصوصية]")
        self.assertNotIn(secret, events[0]["snippet"])

    def test_register_requires_terms_consent(self) -> None:
        status, text, _ = self._setup_owner()
        self.assertEqual(status, 200, text)
        status, text, _ = self._req(
            "/api/auth/register",
            method="POST",
            body={"email": "newuser@example.com", "password": "user-pass-123"},
        )
        self.assertEqual(status, 400, text)
        self.assertIn("شروط", text)
        # Explicit consent passes the terms gate; without SMTP the account
        # stays pending-unverified (Record 31: no session before the code).
        status, text, _ = self._req(
            "/api/auth/register",
            method="POST",
            body={"email": "newuser@example.com", "password": "user-pass-123", "accept_terms": True},
        )
        self.assertEqual(status, 503, text)
        _payload = json.loads(text)
        self.assertFalse(_payload.get("ok"))
        self.assertFalse(_payload.get("mail_sent"))

    def test_assistant_name_chosen_once_per_account(self) -> None:
        from zimil.ops.auth import ASSISTANT_NAMES, SESSION_COOKIE_NAME

        self.assertEqual(ASSISTANT_NAMES, ("ZiMiL", "ZiMiLK DoOoZ"))
        status, text, _ = self._setup_owner()
        self.assertEqual(status, 200, text)

        user = self.state.auth.create_self_user("named@example.com", "user-pass-123")
        uid = user["id"]
        self.assertEqual(self.state.auth.assistant_name(uid), "ZiMiL")  # base name until chosen
        with self.assertRaises(ValueError):
            self.state.auth.set_assistant_name(uid, "مساعد")
        with self.assertRaises(ValueError):
            self.state.auth.set_assistant_name("u_missing", "ZiMiL")
        self.assertEqual(self.state.auth.set_assistant_name(uid, "ZiMiL"), "ZiMiL")
        self.assertEqual(self.state.auth.set_assistant_name(uid, "ZiMiL"), "ZiMiL")  # base re-pick = no-op
        self.assertEqual(self.state.auth.set_assistant_name(uid, "ZiMiLK DoOoZ"), "ZiMiLK DoOoZ")  # one-way upgrade
        self.assertEqual(self.state.auth.assistant_name(uid), "ZiMiLK DoOoZ")
        with self.assertRaises(ValueError):
            self.state.auth.set_assistant_name(uid, "ZiMiL")  # final name never changes back

        # HTTP endpoint agrees: a final choice is refused with 400.
        token = self.state.auth.create_session_for_user(uid)
        cookie = f"{SESSION_COOKIE_NAME}={token}"
        status, text, _ = self._req(
            "/api/auth/assistant-name", method="POST",
            body={"name": "ZiMiL"}, headers={"Cookie": cookie},
        )
        self.assertEqual(status, 400, text)

        # A fresh account: base first (still changeable), then the final name locks.
        user2 = self.state.auth.create_self_user("second@example.com", "user-pass-123")
        token2 = self.state.auth.create_session_for_user(user2["id"])
        cookie2 = f"{SESSION_COOKIE_NAME}={token2}"
        status, text, _ = self._req(
            "/api/auth/assistant-name", method="POST",
            body={"name": "ZiMiL"}, headers={"Cookie": cookie2},
        )
        self.assertEqual(status, 200, text)
        status, text, _ = self._req(
            "/api/auth/assistant-name", method="POST",
            body={"name": "ZiMiLK DoOoZ"}, headers={"Cookie": cookie2},
        )
        self.assertEqual(status, 200, text)
        status, text, _ = self._req(
            "/api/auth/assistant-name", method="POST",
            body={"name": "ZiMiL"}, headers={"Cookie": cookie2},
        )
        self.assertEqual(status, 400, text)
        self.assertEqual(self.state.auth.assistant_name(user2["id"]), "ZiMiLK DoOoZ")

    def test_offline_pack_requires_login_and_carries_lessons(self) -> None:
        from zimil.ops.auth import SESSION_COOKIE_NAME

        status, text, _ = self._setup_owner()
        self.assertEqual(status, 200, text)

        # with an owner account present, anonymous callers get no pack
        status, text, _ = self._req("/api/offline-pack")
        self.assertEqual(status, 401, text)

        self.state.memory.save_lesson(
            "network", "WiFi drops at night", "router reboots daily", "enable scheduled restart",
            status="verified",
        )
        owner = self.state.auth.get_owner()
        token = self.state.auth.create_session_for_user(owner["id"])
        cookie = f"{SESSION_COOKIE_NAME}={token}"
        status, text, _ = self._req("/api/offline-pack", headers={"Cookie": cookie})
        self.assertEqual(status, 200, text)
        pack = json.loads(text)
        self.assertTrue(pack.get("ok"))
        self.assertEqual(pack.get("assistant_name"), "ZiMiL")
        titles = [str(it.get("title") or "") for it in pack.get("lessons") or []]
        self.assertIn("WiFi drops at night", titles)

    def test_voice_enroll_open_to_regular_user_own_account(self) -> None:
        from zimil.ops.auth import SESSION_COOKIE_NAME

        status, text, _ = self._setup_owner()
        self.assertEqual(status, 200, text)
        user = self.state.auth.create_self_user("voiceuser@example.com", "user-pass-123")
        token = self.state.auth.create_session_for_user(user["id"])
        cookie = f"{SESSION_COOKIE_NAME}={token}"
        mine = {
            "f0_hz": 110, "zcr": 0.08, "rms": 0.12, "centroid_hz": 1400,
            "bands": [9.0, 8.0, 7.0, 2.0, 1.5, 1.2, 1.0, 1.0, 0.8, 0.8, 0.6, 0.6, 0.5, 0.5, 0.4, 0.4],
            "syllables_per_sec": 3.0, "duration_s": 2.0, "periodicity": 0.85, "pitch_stability": 0.9,
        }
        alien = {
            "f0_hz": 320, "zcr": 0.3, "rms": 0.05, "centroid_hz": 4200,
            "bands": [0.4, 0.4, 0.5, 0.6, 1.0, 1.5, 2.5, 5.0, 7.0, 8.0, 9.0, 8.5, 7.0, 5.0, 3.0, 2.0],
            "syllables_per_sec": 4.5, "duration_s": 2.0, "periodicity": 0.3, "pitch_stability": 0.4,
        }
        # a regular user enrolls + locks on their OWN account (records 24/25)
        status, text, _ = self._req(
            "/api/voice/enroll", method="POST",
            body={"features": mine, "mood": "normal"}, headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text).get("ok"))
        status, text, _ = self._req(
            "/api/voice/lock", method="POST",
            body={"enabled": True, "threshold": 0.85}, headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text)["settings"]["lock_enabled"])
        # own voice matches; a stranger's voice is refused (the owner: «لو حد غير المستخدم ميردش عليه»)
        status, text, _ = self._req(
            "/api/voice/verify", method="POST", body={"features": mine}, headers={"Cookie": cookie}
        )
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text).get("matched"))
        status, text, _ = self._req(
            "/api/voice/verify", method="POST", body={"features": alien}, headers={"Cookie": cookie}
        )
        self.assertEqual(status, 200, text)
        verdict = json.loads(text)
        self.assertFalse(verdict.get("matched"))
        self.assertFalse(verdict.get("speaker_is_owner"))
        # anonymous cannot enroll or lock (global auth gate)
        status, text, _ = self._req(
            "/api/voice/enroll", method="POST", body={"features": mine}
        )
        self.assertEqual(status, 401, text)
        status, text, _ = self._req(
            "/api/voice/lock", method="POST", body={"enabled": True}
        )
        self.assertEqual(status, 401, text)

if __name__ == "__main__":
    unittest.main()
