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
    def test_fts5_detection_matches_sqlite(self) -> None:
        from router_text_utils import get_search_engine_label, has_sqlite_fts5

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
        # Explicit consent passes (no SMTP in tests -> account works unverified).
        status, text, _ = self._req(
            "/api/auth/register",
            method="POST",
            body={"email": "newuser@example.com", "password": "user-pass-123", "accept_terms": True},
        )
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text).get("ok"))

    def test_assistant_name_chosen_once_per_account(self) -> None:
        from auth import ASSISTANT_NAMES, SESSION_COOKIE_NAME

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
        self.assertEqual(self.state.auth.assistant_name(uid), "ZiMiL")
        with self.assertRaises(ValueError):
            self.state.auth.set_assistant_name(uid, "ZiMiLK DoOoZ")

        # HTTP endpoint agrees: a locked choice is refused with 400.
        token = self.state.auth.create_session_for_user(uid)
        cookie = f"{SESSION_COOKIE_NAME}={token}"
        status, text, _ = self._req(
            "/api/auth/assistant-name", method="POST",
            body={"name": "ZiMiLK DoOoZ"}, headers={"Cookie": cookie},
        )
        self.assertEqual(status, 400, text)

        # A fresh account chooses once through the endpoint, then locks.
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
        self.assertEqual(status, 400, text)
        self.assertEqual(self.state.auth.assistant_name(user2["id"]), "ZiMiL")


if __name__ == "__main__":
    unittest.main()
