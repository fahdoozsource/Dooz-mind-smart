"""Unit tests for auth.py and backup.py."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import zimil.ops.backup as backup
from zimil.ops.auth import AuthStore, hash_password, verify_password
from zimil.memory.router_memory import MemoryStore


class _FakeHttpResp:
    def __init__(self, payload: dict | bytes) -> None:
        self._bytes = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class TestAuthAndBackup(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "app.sqlite3"
        self.memory = MemoryStore(db_path=self.db_path, md_log_path=self.root / "decisions.md")
        self.auth = AuthStore(db_path=self.db_path)
        self.backups_dir = self.root / "backups"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_password_hashing_and_verification(self) -> None:
        pw_hash = hash_password("strong-pass-99")
        self.assertTrue(pw_hash.startswith("pbkdf2_sha256$"))
        self.assertNotIn("strong-pass-99", pw_hash)
        self.assertTrue(verify_password("strong-pass-99", pw_hash))
        self.assertFalse(verify_password("wrong-pass", pw_hash))
        with self.assertRaises(ValueError):
            hash_password("123")

    def test_owner_and_user_lifecycle(self) -> None:
        self.assertFalse(self.auth.has_owner())
        owner = self.auth.setup_owner("owner", "owner-secret-1", "المالك")
        self.assertEqual(owner["role"], "owner")
        self.assertTrue(self.auth.has_owner())

        with self.assertRaises(PermissionError):
            self.auth.setup_owner("other", "secret-123")

        user = self.auth.create_user("member1", "member-pass-1", "عضو")
        self.assertEqual(user["role"], "user")
        self.assertEqual(len(self.auth.list_users()), 2)

        auth_res = self.auth.authenticate("member1", "member-pass-1")
        self.assertIsNotNone(auth_res)
        tok, info = auth_res
        self.assertEqual(info["username"], "member1")
        self.assertIsNotNone(self.auth.get_session_user(tok))
        self.auth.revoke_session(tok)
        self.assertIsNone(self.auth.get_session_user(tok))

        # Owner cannot be deleted via delete_user
        self.assertFalse(self.auth.delete_user(owner["id"]))

        # Owner credentials update requires valid current password and rotates sessions
        old_tok, _ = self.auth.authenticate("owner", "owner-secret-1") or ("", {})
        with self.assertRaises(PermissionError):
            self.auth.update_owner(owner["id"], "wrong-pass", new_username="owner2")
        with self.assertRaises(ValueError):
            self.auth.update_owner(owner["id"], "owner-secret-1", new_username="member1")
        updated = self.auth.update_owner(owner["id"], "owner-secret-1", new_username="owner_new", new_password="new-owner-password")
        self.assertEqual(updated["username"], "owner_new")
        self.assertIsNone(self.auth.get_session_user(old_tok))
        self.assertIsNone(self.auth.authenticate("owner", "owner-secret-1"))
        self.assertIsNotNone(self.auth.authenticate("owner_new", "new-owner-password"))

        self.assertTrue(self.auth.delete_user(user["id"]))

    def test_local_backups_and_safe_restore(self) -> None:
        self.memory.save_lesson("bug", "خطأ محلي", "سبب", "حل مؤكد", status="verified")
        snap = backup.create_local_backup(self.memory, backups_dir=self.backups_dir)
        self.assertTrue(snap["filename"].startswith("dooz-memory-"))
        self.assertEqual(snap["verified_count"], 1)

        listing = backup.list_local_backups(backups_dir=self.backups_dir)
        self.assertEqual(len(listing), 1)

        with self.assertRaises(ValueError):
            backup.read_local_backup_bytes("../secret.json", backups_dir=self.backups_dir)

        # Delete from DB then restore -> MUST enter candidate review queue!
        lid = self.memory.list_lessons(5)[0]["id"]
        self.memory.delete_lesson(lid)
        self.assertEqual(self.memory.stats()["lessons"], 0)
        res = backup.restore_local_backup(self.memory, snap["filename"], backups_dir=self.backups_dir)
        self.assertEqual(res["imported"], 1)
        self.assertEqual(self.memory.stats()["candidates"], 1)
        self.assertEqual(self.memory.stats()["verified"], 0)

    def test_google_drive_backup_mocked(self) -> None:
        self.memory.save_lesson("github", "درس سحابي", "سبب", "حل", status="verified")
        env = {
            "GOOGLE_DRIVE_CLIENT_ID": "cid",
            "GOOGLE_DRIVE_CLIENT_SECRET": "csec",
            "GOOGLE_DRIVE_REFRESH_TOKEN": "rtok",
            "GOOGLE_DRIVE_FOLDER_ID": "folder123",
        }
        with mock.patch.dict("os.environ", env, clear=False):
            self.assertTrue(backup.drive_status()["configured"])
            with mock.patch(
                "zimil.ops.backup.urllib.request.urlopen",
                side_effect=[
                    # Record 36: upload first lists Drive (to stamp the next
                    # version number), which takes its own token+list calls.
                    _FakeHttpResp({"access_token": "acc_1"}),
                    _FakeHttpResp({"access_token": "acc_1"}),
                    _FakeHttpResp({"files": [{"id": "file_00000004", "name": "dooz-memory-v004-20261220-120000.json", "size": 111}]}),
                    _FakeHttpResp({"id": "file_12345678", "name": "dooz-memory-v005-20261224-120000.json", "size": 321}),
                ],
            ):
                with mock.patch.object(backup.config, "get_backups_dir", return_value=Path(self.backups_dir)):
                    up = backup.drive_upload_backup(self.memory)
                self.assertTrue(up["ok"])
                self.assertEqual(up["file_id"], "file_12345678")
                self.assertEqual(up["version"], 5)

            with mock.patch(
                "zimil.ops.backup.urllib.request.urlopen",
                side_effect=[
                    _FakeHttpResp({"access_token": "acc_1"}),
                    _FakeHttpResp({"files": [{"id": "file_12345678", "name": "dooz-memory-test.json", "size": 321}]}),
                ],
            ):
                files = backup.drive_list_backups()
                self.assertEqual(len(files), 1)

            exported = json.dumps(self.memory.export_memory()).encode("utf-8")
            self.memory.delete_lesson(self.memory.list_lessons(5)[0]["id"])
            with mock.patch(
                "zimil.ops.backup.urllib.request.urlopen",
                side_effect=[
                    _FakeHttpResp({"access_token": "acc_1"}),
                    _FakeHttpResp(exported),
                ],
            ):
                rest = backup.drive_restore_backup(self.memory, "file_12345678")
                self.assertEqual(rest["imported"], 1)
                self.assertEqual(self.memory.stats()["candidates"], 1)
                self.assertEqual(self.memory.stats()["verified"], 0)

            with self.assertRaises(ValueError):
                backup.drive_restore_backup(self.memory, "bad/id")



class TestOwnerPhraseAndDevice(unittest.TestCase):
    """Owner recognition phrase + device binding + chat reset (owner-everywhere spec)."""

    def test_passphrase_binding_and_reset_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(Path(td) / "zimil.ops.auth.sqlite3")
            self.assertFalse(store.set_owner_passphrase("abc"))
            self.assertTrue(store.set_owner_passphrase("salam2026"))
            self.assertTrue(store.has_owner_passphrase())
            self.assertTrue(store.verify_owner_passphrase("salam2026"))
            self.assertFalse(store.verify_owner_passphrase("wrong-phrase"))
            store.setup_owner("owner", "pw-12345")
            store.bind_owner_device("fp-phone")
            self.assertEqual(store.owner_device_fp(), "fp-phone")
            store.create_user("guest1", "pw-12345")
            res = store.reset_owner_account()
            self.assertTrue(res["ok"])
            self.assertFalse(store.has_owner())
            self.assertEqual(store.owner_device_fp(), "")
            self.assertFalse(store.has_owner_passphrase())
            usernames = [u["username"] for u in store.list_users()]
            self.assertIn("guest1", usernames)
            store.setup_owner("owner-new", "pw-67890")
            self.assertTrue(store.has_owner())
            self.assertTrue(store.reset_owner_account()["ok"])
            self.assertFalse(store.has_owner())

    def test_owner_session_device_challenge_over_http(self) -> None:
        import threading
        import urllib.error
        import urllib.request

        from zimil.ops.auth import SESSION_COOKIE_NAME
        from web_app import create_server

        with tempfile.TemporaryDirectory() as td:
            server, _state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def req(path, payload=None, cookie="", ua="PhoneUA-A"):
                data = json.dumps(payload).encode() if payload is not None else None
                r = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=data,
                    headers={"Content-Type": "application/json", "User-Agent": ua},
                    method="POST" if payload is not None else "GET",
                )
                if cookie:
                    r.add_header("Cookie", cookie)
                try:
                    with urllib.request.urlopen(r, timeout=15) as resp:
                        raw = resp.read().decode() or "{}"
                        return resp.status, json.loads(raw), resp.headers.get_all("Set-Cookie")
                except urllib.error.HTTPError as e:
                    raw = e.read().decode() or "{}"
                    return e.code, json.loads(raw), []

            try:
                st, body, cks = req("/api/auth/setup", {"username": "owner", "password": "pw-12345"}, ua="PhoneUA-A")
                self.assertEqual(st, 200, body)
                cookie = cks[0].split(";")[0] if cks else ""
                self.assertTrue(cookie.startswith(SESSION_COOKIE_NAME + "="), cookie)

                st, body, _ = req("/api/auth/status", cookie=cookie, ua="PhoneUA-A")
                self.assertTrue(body.get("authenticated"))
                self.assertTrue(body.get("is_owner"))
                self.assertFalse(body.get("device_challenge"))

                st, body, _ = req("/api/auth/status", cookie=cookie, ua="PcUA-B")
                self.assertFalse(body.get("authenticated"))
                self.assertTrue(body.get("device_challenge"))

                st, body, _ = req(
                    "/api/auth/owner/passphrase",
                    {"password": "pw-12345", "phrase": "salam2026"},
                    cookie=cookie,
                    ua="PhoneUA-A",
                )
                self.assertEqual(st, 200, body)
                self.assertTrue(body.get("ok"))

                st, body, _ = req("/api/auth/owner/phrase", {"phrase": "nope99"}, ua="PcUA-B")
                self.assertEqual(st, 401)

                st, body, cks2 = req("/api/auth/owner/phrase", {"phrase": "salam2026"}, ua="PcUA-B")
                self.assertEqual(st, 200, body)
                cookie2 = cks2[0].split(";")[0] if cks2 else ""
                self.assertTrue(cookie2.startswith(SESSION_COOKIE_NAME + "="), cookie2)

                st, body, _ = req("/api/auth/status", cookie=cookie2, ua="PcUA-B")
                self.assertTrue(body.get("authenticated"))
                self.assertTrue(body.get("is_owner"))
                self.assertFalse(body.get("device_challenge"))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_owner_chat_reset_and_recreate_commands(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "u.sqlite3"
            ref = handle_unified_command("/ownerreset", db_path=db, channel="telegram", user_id="999", is_owner=False)
            self.assertIn("للمالك فقط", ref["reply"])
            warn = handle_unified_command("/ownerreset", db_path=db, channel="telegram", user_id="999", is_owner=True)
            self.assertIn("confirm", warn["reply"])
            AuthStore(db).setup_owner("owner", "pw-12345")
            done = handle_unified_command(
                "/ownerreset confirm", db_path=db, channel="telegram", user_id="999", is_owner=True
            )
            self.assertIn("تم مسح", done["reply"])
            self.assertFalse(AuthStore(db).has_owner())
            made = handle_unified_command(
                "/ownercreate owner2 pw-67890", db_path=db, channel="telegram", user_id="999", is_owner=True
            )
            self.assertIn("تم إنشاء", made["reply"])
            store = AuthStore(db)
            self.assertTrue(store.has_owner())
            self.assertEqual(store.get_owner()["username"], "owner2")


class TestRecord17EmailRestorePurgeGuest(unittest.TestCase):
    """Bridge record 17: user email identity + cross-device restore, the
    1-year inactivity purge, and the guest/lent-phone restriction store."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "app.sqlite3"
        self.memory = MemoryStore(db_path=self.db_path, md_log_path=self.root / "decisions.md")
        self.auth = AuthStore(db_path=self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_email_login_and_duplicate_rules(self) -> None:
        self.auth.setup_owner("owner", "owner-secret-1")
        user = self.auth.create_user("member1", "member-pass-1", "عضو", email="Member1@Example.com")
        self.assertEqual(user["email"], "member1@example.com")
        # Login by username AND by email both work (new-phone restore identity).
        self.assertIsNotNone(self.auth.authenticate("member1", "member-pass-1"))
        self.assertIsNotNone(self.auth.authenticate("member1@example.com", "member-pass-1"))
        self.assertIsNone(self.auth.authenticate("member1@example.com", "wrong-pass"))
        # Duplicate email and malformed email are rejected at creation.
        with self.assertRaises(ValueError):
            self.auth.create_user("member2", "member-pass-2", email="member1@example.com")
        with self.assertRaises(ValueError):
            self.auth.create_user("member3", "member-pass-3", email="not-an-email")

    def test_set_user_email_checked_password_gate(self) -> None:
        user = self.auth.create_user("member1", "member-pass-1")
        with self.assertRaises(PermissionError):
            self.auth.set_user_email_checked(user["id"], "wrong-pass", "m1@example.com")
        res = self.auth.set_user_email_checked(user["id"], "member-pass-1", "M1@Example.com")
        self.assertEqual(res["email"], "m1@example.com")
        self.assertIsNotNone(self.auth.authenticate("m1@example.com", "member-pass-1"))
        other = self.auth.create_user("member2", "member-pass-2")
        with self.assertRaises(ValueError):
            self.auth.set_user_email_checked(other["id"], "member-pass-2", "m1@example.com")

    def test_one_year_inactivity_purge_spares_owner_and_fresh(self) -> None:
        import sqlite3
        import time as _time

        owner = self.auth.setup_owner("owner", "owner-secret-1")
        stale = self.auth.create_user("olduser", "member-pass-1")
        fresh = self.auth.create_user("newuser", "member-pass-2")
        old_ts = _time.time() - (366 * 86400)
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("UPDATE auth_users SET last_seen_at = ? WHERE id IN (?, ?)", (old_ts, stale["id"], owner["id"]))
            conn.commit()
        # Stale user cannot log in anymore (self-purge on authenticate).
        self.assertIsNone(self.auth.authenticate("olduser", "member-pass-1"))
        # Startup sweep: fresh user + owner survive regardless of age.
        purged = self.auth.purge_stale_users()
        self.assertNotIn(fresh["id"], purged)
        self.assertNotIn(owner["id"], purged)
        self.assertIsNotNone(self.auth.authenticate("owner", "owner-secret-1"))
        self.assertIsNotNone(self.auth.authenticate("newuser", "member-pass-2"))

    def test_store_purges_wipe_chats_and_profile(self) -> None:
        from zimil.memory.router_memory import ChatStore

        user = self.auth.create_user("member1", "member-pass-1")
        self.memory.upsert_profile_fact(user["id"], "style", "tone", "هادي", source="test")
        self.assertTrue(self.memory.get_user_profile(user["id"]))
        chats = ChatStore(path=self.root / "chats_history.json")
        chats.create_chat(title="محادثة العضو", user_id=user["id"], user_role="user")
        self.assertTrue(chats.summary_payload(user["id"], "user")["chats"])
        self.memory.purge_user_data(user["id"])
        chats.purge_user(user["id"])
        self.assertFalse(self.memory.get_user_profile(user["id"]))
        # Owner's default chat is untouched by a user purge.
        self.assertTrue(chats.summary_payload("owner", "owner")["chats"])

    def test_old_schema_db_migrates_email_columns(self) -> None:
        # Pre-record-17 databases have no email/last_seen_at columns — opening
        # them must migrate additively and keep existing logins working.
        import sqlite3

        legacy = self.root / "legacy.sqlite3"
        with sqlite3.connect(str(legacy)) as conn:
            conn.execute(
                "CREATE TABLE auth_users (id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, "
                "display_name TEXT NOT NULL DEFAULT '', password_hash TEXT NOT NULL, "
                "role TEXT NOT NULL, created_at REAL NOT NULL)"
            )
            import time as _time

            conn.execute(
                "INSERT INTO auth_users VALUES ('u_old', 'legacy1', 'قديم', ?, 'user', ?)",
                (hash_password("member-pass-1"), _time.time() - 1000),
            )
            conn.commit()
        store = AuthStore(legacy)
        self.assertIsNotNone(store.authenticate("legacy1", "member-pass-1"))
        users = store.list_users()
        self.assertEqual(users[0]["email"], "")
        self.assertGreater(users[0]["last_seen_at"], 0)

    def test_guest_mode_store_roundtrip_and_scope_filter(self) -> None:
        self.assertFalse(self.auth.get_guest_mode()["enabled"])
        gm = self.auth.set_guest_mode(True, ["chat", "bogus", "voice", "chat"], device_fp="fp123")
        self.assertTrue(gm["enabled"])
        self.assertEqual(gm["allowed"], ["chat", "voice"])
        self.assertEqual(gm["device_fp"], "fp123")
        gm2 = self.auth.set_guest_mode(False)
        self.assertFalse(gm2["enabled"])
        self.assertEqual(gm2["device_fp"], "")


class TestRecord18SelfRegistration(unittest.TestCase):
    """Bridge record 18 (the owner): a user opens his OWN account with email +
    password, proves the inbox with a 6-digit code, logs in by that email on
    any device, and can reset a forgotten password by email code."""

    def setUp(self) -> None:
        import os as _os

        self._saved_env = {k: _os.environ.get(k) for k in ("DOOZ_SMTP_USER", "DOOZ_SMTP_PASS", "DOOZ_SMTP_HOST", "DOOZ_SMTP_PORT")}
        for k in self._saved_env:
            _os.environ.pop(k, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "app.sqlite3"
        self.memory = MemoryStore(db_path=self.db_path, md_log_path=self.root / "decisions.md")
        self.auth = AuthStore(db_path=self.db_path)

    def tearDown(self) -> None:
        import os as _os

        for k, v in self._saved_env.items():
            if v is None:
                _os.environ.pop(k, None)
            else:
                _os.environ[k] = v
        self.tmp.cleanup()

    def _boot(self, td: str):
        from web_app import create_server

        server, _state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def req(path, payload=None, cookie="", ua="PhoneUA-A"):
            import urllib.error as _ue
            import urllib.request as _ur

            data = json.dumps(payload).encode() if payload is not None else None
            r = _ur.Request(
                f"http://127.0.0.1:{port}{path}", data=data,
                headers={"Content-Type": "application/json", "User-Agent": ua},
                method="POST" if payload is not None else "GET",
            )
            if cookie:
                r.add_header("Cookie", cookie)
            try:
                with _ur.urlopen(r, timeout=20) as resp:
                    return resp.status, json.loads(resp.read().decode() or "{}"), resp.headers.get_all("Set-Cookie") or []
            except _ue.HTTPError as e:
                hdrs = e.headers.get_all("Set-Cookie") if e.headers else []
                return e.code, json.loads(e.read().decode() or "{}"), hdrs or []

        return server, thread, req

    def test_self_register_code_lifecycle(self) -> None:
        import sqlite3

        user = self.auth.create_self_user("Fresh@Example.com", "member-pass-9")
        self.assertEqual(user["email"], "fresh@example.com")
        self.assertFalse(user["email_verified"])
        code = self.auth.issue_email_code("fresh@example.com", "register")
        self.assertEqual(len(code), 6)
        with sqlite3.connect(str(self.db_path)) as conn:
            stored_code_hash = conn.execute(
                "SELECT code_hash FROM auth_email_codes WHERE email=? AND purpose='register'",
                ("fresh@example.com",),
            ).fetchone()[0]
        self.assertTrue(stored_code_hash.startswith("pbkdf2_email_sha256$"))
        self.assertFalse(self.auth.verify_email_code("fresh@example.com", "000000", "register"))
        self.assertTrue(self.auth.verify_email_code("fresh@example.com", code, "register"))
        # single-use: the same code never works twice
        self.assertFalse(self.auth.verify_email_code("fresh@example.com", code, "register"))
        confirmed = self.auth.confirm_user_email("fresh@example.com")
        self.assertTrue(confirmed["email_verified"])
        self.assertIsNotNone(self.auth.authenticate("fresh@example.com", "member-pass-9"))

    def test_self_register_validation(self) -> None:
        self.auth.create_self_user("taken@example.com", "member-pass-9")
        with self.assertRaises(ValueError):
            self.auth.create_self_user("taken@example.com", "member-pass-9")
        with self.assertRaises(ValueError):
            self.auth.create_self_user("not-an-email", "member-pass-9")
        with self.assertRaises(ValueError):
            self.auth.create_self_user("short@example.com", "123")

    def test_code_cooldown_attempts_and_expiry(self) -> None:
        import sqlite3
        import time as _time

        self.auth.create_self_user("codes@example.com", "member-pass-9")
        code = self.auth.issue_email_code("codes@example.com", "register")
        with self.assertRaises(ValueError):
            self.auth.issue_email_code("codes@example.com", "register")  # 60s cooldown
        for _ in range(3):
            self.assertFalse(self.auth.verify_email_code("codes@example.com", "999999", "register"))
        # three strikes kill the code — even the right one now fails
        self.assertFalse(self.auth.verify_email_code("codes@example.com", code, "register"))
        # expired code fails too
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("UPDATE auth_email_codes SET last_sent_at = ?", (_time.time() - 120,))
            conn.commit()
        code2 = self.auth.issue_email_code("codes@example.com", "register")
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("UPDATE auth_email_codes SET expires_at = ?", (_time.time() - 1,))
            conn.commit()
        self.assertFalse(self.auth.verify_email_code("codes@example.com", code2, "register"))

    def test_password_reset_by_email_code(self) -> None:
        user = self.auth.create_self_user("resetme@example.com", "old-pass-99")
        old_session = self.auth.create_session_for_user(user["id"])
        self.assertIsNotNone(self.auth.get_session_user(old_session))
        code = self.auth.issue_email_code("resetme@example.com", "reset")
        self.assertFalse(self.auth.reset_user_password_by_code("resetme@example.com", "000000", "new-pass-99"))
        with self.assertRaises(ValueError):
            self.auth.reset_user_password_by_code("resetme@example.com", code, "123")  # too short — code kept
        self.assertTrue(self.auth.reset_user_password_by_code("resetme@example.com", code, "new-pass-99"))
        self.assertIsNone(self.auth.get_session_user(old_session), "password reset must revoke pre-existing sessions")
        self.assertIsNone(self.auth.authenticate("resetme@example.com", "old-pass-99"))
        self.assertIsNotNone(self.auth.authenticate("resetme@example.com", "new-pass-99"))
        # receiving the reset code proved ownership of the inbox
        self.assertTrue(self.auth.user_by_email("resetme@example.com")["email_verified"])

    def test_http_owner_password_reset_keeps_short_session(self) -> None:
        import os as _os
        import sqlite3 as _sqlite3
        import urllib.error as _ue
        import urllib.request as _ur

        from web_app import create_server

        owner_email = "owner-reset@example.com"
        old_owner_email = _os.environ.get("ZIMIL_OWNER_EMAIL")
        _os.environ["ZIMIL_OWNER_EMAIL"] = owner_email
        with tempfile.TemporaryDirectory() as td:
            server, state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
            port = server.server_address[1]
            owner = state.auth.setup_owner("owner", "owner-secret-1")
            old_session = state.auth.create_session_for_user(owner["id"], ttl_seconds=6 * 3600)
            with _sqlite3.connect(str(state.auth.db_path)) as conn:
                conn.execute(
                    "UPDATE auth_users SET email = ?, email_verified = 1 WHERE id = ?",
                    (owner_email, owner["id"]),
                )
                conn.commit()
            code = state.auth.issue_email_code(owner_email, "reset")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def req(path: str, payload: dict):
                data = json.dumps(payload).encode()
                request = _ur.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=data,
                    headers={"Content-Type": "application/json", "User-Agent": "PhoneUA-A"},
                    method="POST",
                )
                try:
                    with _ur.urlopen(request, timeout=20) as response:
                        return response.status, json.loads(response.read().decode() or "{}"), response.headers.get_all("Set-Cookie") or []
                except _ue.HTTPError as exc:
                    return exc.code, json.loads(exc.read().decode() or "{}"), exc.headers.get_all("Set-Cookie") or []

            try:
                status, body, cookies = req(
                    "/api/auth/password-reset/confirm",
                    {"email": owner_email, "code": code, "password": "owner-new-secret-2"},
                )
                self.assertEqual(status, 200, body)
                self.assertTrue(body.get("ok"), body)
                self.assertTrue(any("Max-Age=21600" in cookie for cookie in cookies), cookies)
                self.assertIsNone(state.auth.get_session_user(old_session), "reset must revoke the prior owner session")
                with _sqlite3.connect(str(state.auth.db_path)) as conn:
                    row = conn.execute(
                        "SELECT created_at, expires_at FROM auth_sessions WHERE user_id = ?",
                        (owner["id"],),
                    ).fetchone()
                self.assertIsNotNone(row)
                self.assertAlmostEqual(float(row[1]) - float(row[0]), 6 * 3600, delta=1)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
                if old_owner_email is None:
                    _os.environ.pop("ZIMIL_OWNER_EMAIL", None)
                else:
                    _os.environ["ZIMIL_OWNER_EMAIL"] = old_owner_email

    def test_http_register_without_smtp_stays_pending(self) -> None:
        # Record 31 (the owner): without SMTP no code can arrive, so the account
        # stays PENDING — no session is ever issued before the emailed code.
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            try:
                st, body, _ = req("/api/auth/setup", {"username": "owner", "password": "owner-secret-1"})
                self.assertEqual(st, 200, body)
                st, body, cks = req("/api/auth/register", {"email": "newphone@example.com", "password": "member-pass-9", "accept_terms": True})
                self.assertEqual(st, 503, body)
                self.assertFalse(body.get("ok"), body)
                self.assertFalse(body.get("mail_sent"), body)
                self.assertFalse(cks, "no session cookie may be issued before verification")
                # login is gated until the inbox code is verified
                st, body, _ = req("/api/auth/login", {"username": "newphone@example.com", "password": "member-pass-9"})
                self.assertFalse(body.get("ok"), body)
                self.assertTrue(body.get("needs_verification"), body)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=5)

    def test_http_register_with_smtp_requires_the_code(self) -> None:
        import os as _os
        import re as _re

        import web_app as _web

        _os.environ["DOOZ_SMTP_USER"] = "zimil-sender@gmail.com"
        _os.environ["DOOZ_SMTP_PASS"] = "fake-app-password"
        captured: dict[str, str] = {}
        _orig_send = _web._zimil_send_smtp_email

        def _fake_send(to_addr, subject, body_text):
            m = _re.search(r"(\d{6})", body_text or "")
            captured["code"] = m.group(1) if m else ""
            captured["to"] = to_addr
            return True

        _web._zimil_send_smtp_email = _fake_send
        try:
            with tempfile.TemporaryDirectory() as td:
                server, thread, req = self._boot(td)
                try:
                    st, body, _ = req("/api/auth/setup", {"username": "owner", "password": "owner-secret-1"})
                    self.assertEqual(st, 200, body)
                    st, body, cks = req("/api/auth/register", {"email": "prove@example.com", "password": "member-pass-9", "accept_terms": True})
                    self.assertEqual(st, 200, body)
                    self.assertTrue(body.get("needs_verification"), body)
                    self.assertEqual(captured.get("to"), "prove@example.com")
                    self.assertTrue(captured.get("code"))
                    # password alone is NOT enough before the inbox is proven
                    st, body, cks2 = req("/api/auth/login", {"username": "prove@example.com", "password": "member-pass-9"})
                    self.assertTrue(body.get("needs_verification"), body)
                    self.assertFalse(cks2)
                    # wrong code refused; right code opens the session
                    st, body, _ = req("/api/auth/verify-email", {"email": "prove@example.com", "code": "000000"})
                    self.assertEqual(st, 400, body)
                    st, body, cks3 = req("/api/auth/verify-email", {"email": "prove@example.com", "code": captured["code"]})
                    self.assertEqual(st, 200, body)
                    self.assertTrue(cks3)
                    st, body, _ = req("/api/auth/login", {"username": "prove@example.com", "password": "member-pass-9"})
                    self.assertEqual(st, 200, body)
                    self.assertTrue(body.get("ok"), body)
                finally:
                    server.shutdown(); server.server_close(); thread.join(timeout=5)
        finally:
            _web._zimil_send_smtp_email = _orig_send


class TestAssistantNameStore(unittest.TestCase):
    """Batch 4: per-account assistant display name — asked once, then locked."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "chat.db"
        self.auth = AuthStore(self.db)
        self.auth.create_self_user("old-db@example.com", "user-pass-99")

    def test_legacy_row_defaults_to_zamil(self) -> None:
        user = self.auth.user_by_email("old-db@example.com")
        # raw column stays empty until the one-time choice; the accessor
        # presents the «ZiMiL» base name for unchosen accounts.
        self.assertFalse(user["assistant_name"])
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiL")

    def test_unknown_and_blank_users_fall_back(self) -> None:
        self.assertEqual(self.auth.assistant_name(""), "ZiMiL")
        self.assertEqual(self.auth.assistant_name("u_missing"), "ZiMiL")

    def test_invalid_names_rejected(self) -> None:
        user = self.auth.user_by_email("old-db@example.com")
        for bad in ("", "مساعد", "ZAMIL", "zimil", "زميل", None, 42):
            with self.assertRaises(ValueError):
                self.auth.set_assistant_name(user["id"], bad)

    def test_alt_name_accepted_as_choice(self) -> None:
        user = self.auth.user_by_email("old-db@example.com")
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiLK DoOoZ"), "ZiMiLK DoOoZ")
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiLK DoOoZ")

    def test_padded_choice_is_normalized(self) -> None:
        user = self.auth.user_by_email("old-db@example.com")
        self.assertEqual(self.auth.set_assistant_name(user["id"], "  ZiMiL  "), "ZiMiL")
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiL")

    def test_first_choice_locks_and_persists(self) -> None:
        user = self.auth.user_by_email("old-db@example.com")
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiL"), "ZiMiL")
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiL")
        # base name re-pick is a no-op; the final name is a one-way upgrade
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiL"), "ZiMiL")
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiLK DoOoZ"), "ZiMiLK DoOoZ")
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiLK DoOoZ")
        with self.assertRaises(ValueError):
            self.auth.set_assistant_name(user["id"], "ZiMiL")
        with self.assertRaises(ValueError):
            self.auth.set_assistant_name(user["id"], "ZiMiLK DoOoZ")
        # survives a store reopen; a missing account cannot be given a name
        reopened = AuthStore(self.db)
        self.assertEqual(reopened.assistant_name(user["id"]), "ZiMiLK DoOoZ")
        with self.assertRaises(ValueError):
            reopened.set_assistant_name("u_missing", "ZiMiL")


class TestPersistentLockouts(unittest.TestCase):
    """Record 24: login lockout + biometric cooldown persist in SQLite so a
    server restart cannot reset an attacker's counters."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "chat.db"
        self.auth = AuthStore(self.db)

    def test_login_lockout_survives_reopen(self) -> None:
        key = "user:target@example.com"
        self.assertFalse(self.auth.login_locked(key))
        for _ in range(5):
            self.auth.record_login_failure(key)
        self.assertTrue(self.auth.login_locked(key))
        reopened = AuthStore(self.db)
        self.assertTrue(reopened.login_locked(key))
        reopened.record_login_success(key)
        self.assertFalse(reopened.login_locked(key))
        self.assertFalse(AuthStore(self.db).login_locked(key))

    def test_login_lockout_is_per_key(self) -> None:
        for _ in range(5):
            self.auth.record_login_failure("ip:203.0.113.9")
        self.assertTrue(self.auth.login_locked("ip:203.0.113.9"))
        self.assertFalse(self.auth.login_locked("ip:198.51.100.7"))
        self.assertFalse(self.auth.login_locked("user:someone@example.com"))
        self.assertFalse(self.auth.login_locked(""))

    def test_bio_cooldown_survives_reopen(self) -> None:
        import time as _time

        until = self.auth.set_bio_cooldown("fp-device|203.0.113.9", 60)
        self.assertGreater(until, _time.time())
        reopened = AuthStore(self.db)
        self.assertGreater(reopened.bio_cooldown_until("fp-device|203.0.113.9"), _time.time())
        self.assertEqual(reopened.bio_cooldown_until("unknown-key"), 0.0)


class TestDriveBackupCollect(unittest.TestCase):
    """Record 25: the automatic Drive project backup must never pack secrets."""

    def test_collect_excludes_secrets_and_databases(self) -> None:
        import importlib.util
        import tempfile
        from pathlib import Path as _P

        spec = importlib.util.spec_from_file_location(
            "zimil_drive_backup_script",
            _P(__file__).resolve().parent.parent / "scripts" / "drive_backup.py",
        )
        self.assertIsNotNone(spec)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            (root / ".env").write_text("SECRET=1", encoding="utf-8")
            (root / ".env.example").write_text("EXAMPLE=", encoding="utf-8")
            (root / ".env.local").write_text("LOCAL_SECRET=1", encoding="utf-8")
            (root / ".env.production").write_text("PROD_SECRET=1", encoding="utf-8")
            (root / ".envrc").write_text("export SECRET=1", encoding="utf-8")
            (root / "allowed_external").mkdir()
            (root / "allowed_external" / "vault.env").write_text("K=1", encoding="utf-8")
            (root / "allowed_external" / "private.txt").write_text("K=2", encoding="utf-8")
            (root / "credentials.json").write_text('{"private_key":"x"}', encoding="utf-8")
            (root / "credentials-prod.json").write_text('{"private_key":"x"}', encoding="utf-8")
            (root / "my-service-account.json").write_text('{"private_key":"x"}', encoding="utf-8")
            (root / "service_account.json").write_text('{"private_key":"x"}', encoding="utf-8")
            (root / "chats_history.json").write_text('[{"message":"private"}]', encoding="utf-8")
            (root / "dooz_runtime_config.json").write_text('{"token":"private"}', encoding="utf-8")
            (root / ".server.pid").write_text("123", encoding="utf-8")
            (root / "runtime.log").write_text("private log", encoding="utf-8")
            (root / "cache.sqlite3-wal").write_bytes(b"wal")
            (root / "cache.sqlite3-shm").write_bytes(b"shm")
            (root / "backup.bak").write_text("old", encoding="utf-8")
            (root / "temp.tmp").write_text("tmp", encoding="utf-8")
            (root / "signing.p12").write_bytes(b"PRIVATEKEY")
            (root / "signing.pfx").write_bytes(b"PRIVATEKEY")
            (root / "data").mkdir()
            (root / "data" / "mind.sqlite3").write_text("x", encoding="utf-8")
            (root / "code.py").write_text("x = 1", encoding="utf-8")
            (root / "zimil-release.jks").write_bytes(b"PRIVATEKEY")
            (root / "keystore.b64.txt").write_text("QUJD", encoding="utf-8")
            names = {p.relative_to(root).as_posix() for p in mod._collect_files(root)}
        self.assertIn(".env.example", names)
        self.assertIn("code.py", names)
        self.assertNotIn(".env", names)
        self.assertNotIn(".env.local", names)
        self.assertNotIn(".env.production", names)
        self.assertNotIn(".envrc", names)
        self.assertNotIn("allowed_external/vault.env", names)
        self.assertNotIn("allowed_external/private.txt", names)
        self.assertNotIn("credentials.json", names)
        self.assertNotIn("credentials-prod.json", names)
        self.assertNotIn("my-service-account.json", names)
        self.assertNotIn("service_account.json", names)
        self.assertNotIn("chats_history.json", names)
        self.assertNotIn("dooz_runtime_config.json", names)
        self.assertNotIn(".server.pid", names)
        self.assertNotIn("runtime.log", names)
        self.assertNotIn("cache.sqlite3-wal", names)
        self.assertNotIn("cache.sqlite3-shm", names)
        self.assertNotIn("backup.bak", names)
        self.assertNotIn("temp.tmp", names)
        self.assertNotIn("signing.p12", names)
        self.assertNotIn("signing.pfx", names)
        self.assertFalse(any(n.endswith(".sqlite3") for n in names))
        self.assertNotIn("zimil-release.jks", names)
        self.assertNotIn("keystore.b64.txt", names)


if __name__ == "__main__":
    unittest.main()
