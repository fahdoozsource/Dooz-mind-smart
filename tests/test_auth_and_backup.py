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


def _record_login_failures_worker(db_path: str, key: str, count: int) -> None:
    store = AuthStore(Path(db_path))
    for _ in range(count):
        store.record_login_failure(key)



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
    def test_owner_reset_cli_rejects_non_interactive_password_input(self) -> None:
        from unittest import mock
        from scripts import owner_reset_cli

        with mock.patch("scripts.owner_reset_cli.sys.stdin") as stdin:
            stdin.isatty.return_value = False
            self.assertEqual(owner_reset_cli.main(["password"]), 2)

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

    def test_password_verification_rejects_malformed_or_unbounded_hashes(self) -> None:
        valid = hash_password("strong-pass-99")
        _scheme, _rounds, salt, digest = valid.split("$", 3)
        self.assertFalse(verify_password("strong-pass-99", f"pbkdf2_sha256$999999999${salt}${digest}"))
        self.assertFalse(verify_password("strong-pass-99", f"pbkdf2_sha256$1${salt}${digest}"))
        self.assertFalse(verify_password("strong-pass-99", "pbkdf2_sha256$200000$YQ==$Yg=="))
        self.assertFalse(verify_password("strong-pass-99", "pbkdf2_sha256$200000$%%%$%%%"))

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

        self.assertFalse(self.auth.delete_user(owner["id"]))

        old_tok, _ = self.auth.authenticate("owner", "owner-secret-1") or ("", {})
        with self.assertRaises(PermissionError):
            self.auth.update_owner(owner["id"], "wrong-pass", new_username="owner2")
        with self.assertRaises(ValueError):
            self.auth.update_owner(owner["id"], "owner-secret-1", new_username="member1")
        updated = self.auth.update_owner(owner["id"], "owner-secret-1", new_username="owner_new")
        self.assertEqual(updated["username"], "owner_new")
        self.assertIsNone(self.auth.get_session_user(old_tok))
        self.assertIsNone(self.auth.authenticate("owner", "owner-secret-1"))
        self.assertIsNotNone(self.auth.authenticate("owner_new", "owner-secret-1"))
        self.assertIsNone(self.auth.authenticate("owner_new", "new-owner-password"))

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

        lid = self.memory.list_lessons(5)[0]["id"]
        self.memory.delete_lesson(lid)
        self.assertEqual(self.memory.stats()["lessons"], 0)
        res = backup.restore_local_backup(self.memory, snap["filename"], backups_dir=self.backups_dir)
        self.assertEqual(res["imported"], 1)
        self.assertEqual(self.memory.stats()["candidates"], 1)
        self.assertEqual(self.memory.stats()["verified"], 0)

    def test_legacy_plaintext_drive_upload_is_disabled_by_default(self) -> None:
        with mock.patch.dict("os.environ", {"DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": ""}):
            self.assertFalse(backup.drive_status()["legacy_plaintext_upload_enabled"])
            with mock.patch("zimil.ops.backup._drive_get_access_token") as token:
                with self.assertRaisesRegex(RuntimeError, "غير المشفرة"):
                    backup.drive_upload_backup(self.memory)
                token.assert_not_called()

    def test_google_drive_backup_mocked(self) -> None:
        self.memory.save_lesson("github", "درس سحابي", "سبب", "حل", status="verified")
        env = {
            "GOOGLE_DRIVE_CLIENT_ID": "cid",
            "GOOGLE_DRIVE_CLIENT_SECRET": "csec",
            "GOOGLE_DRIVE_REFRESH_TOKEN": "rtok",
            "GOOGLE_DRIVE_FOLDER_ID": "folder123",
            "DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": "1",
        }
        with mock.patch.dict("os.environ", env, clear=False):
            self.assertTrue(backup.drive_status()["configured"])
            with mock.patch(
                "zimil.ops.backup.urllib.request.urlopen",
                side_effect=[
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

    def test_passphrase_binding_and_local_mode_reset_preserve_accounts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(Path(td) / "zimil.ops.auth.sqlite3")
            owner = store.setup_owner("owner", "pw-12345")
            with self.assertRaises(ValueError):
                store.set_owner_passphrase_local("abc")
            store.set_owner_passphrase_local("salam2026")
            self.assertTrue(store.has_owner_passphrase())
            self.assertTrue(store.verify_owner_passphrase("salam2026"))
            self.assertFalse(store.verify_owner_passphrase("wrong-phrase"))
            store.bind_owner_device("fp-phone")
            self.assertEqual(store.owner_device_fp(), "fp-phone")
            store.create_user("guest1", "pw-12345")
            res = store.reset_owner_mode_local()
            self.assertTrue(res["ok"])
            self.assertTrue(store.has_owner())
            self.assertEqual(store.get_owner()["id"], owner["id"])
            self.assertEqual(store.owner_device_fp(), "")
            self.assertFalse(store.has_owner_passphrase())
            self.assertIsNotNone(store.authenticate("owner", "pw-12345"))
            usernames = [u["username"] for u in store.list_users()]
            self.assertIn("guest1", usernames)

    def test_combined_owner_reset_is_atomic_across_auth_face_and_voice_stores(self) -> None:
        import sqlite3

        from tests.test_owner_biometrics import _feats, _frame
        from zimil.voice.owner_biometrics import FaceProfileStore
        from zimil.voice.voice_guard import VALID_MOODS, VoiceProfileStore

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "owner-atomic.sqlite3"
            store = AuthStore(db)
            owner = store.setup_owner("owner", "pw-12345")
            owner_id = str(owner["id"])
            store.set_owner_passphrase_local("owner-phrase-123")
            store.bind_owner_device("phone-fingerprint")
            token = store.create_session_for_user(owner_id)
            faces = FaceProfileStore(db)
            faces.enroll_face(owner_id, [_frame(24), _frame(26)])
            voices = VoiceProfileStore(db)
            for mood in VALID_MOODS:
                voices.enroll(_feats(), mood=mood, owner_id=owner_id)

            with sqlite3.connect(str(db)) as conn:
                conn.execute(
                    "CREATE TRIGGER reject_voice_clear BEFORE DELETE ON voice_profiles "
                    "BEGIN SELECT RAISE(ABORT, 'forced test failure'); END"
                )
                conn.commit()

            with self.assertRaises(sqlite3.IntegrityError):
                store.reset_owner_credentials_local("new-owner-pass-456")

            # The failure must roll back every preceding delete/update.
            self.assertTrue(store.has_owner_passphrase())
            self.assertEqual(store.owner_device_fp(), "phone-fingerprint")
            self.assertIsNotNone(store.get_session_user(token))
            self.assertIsNotNone(store.authenticate("owner", "pw-12345"))
            self.assertIsNone(store.authenticate("owner", "new-owner-pass-456"))
            self.assertTrue(faces.has_face(owner_id))
            self.assertTrue(voices.training_status(owner_id)["ready"])

            with sqlite3.connect(str(db)) as conn:
                conn.execute("DROP TRIGGER reject_voice_clear")
                conn.commit()
            store.reset_owner_credentials_local("new-owner-pass-456")
            self.assertFalse(store.has_owner_passphrase())
            self.assertEqual(store.owner_device_fp(), "")
            self.assertIsNone(store.get_session_user(token))
            self.assertIsNone(store.authenticate("owner", "pw-12345"))
            self.assertIsNotNone(store.authenticate("owner", "new-owner-pass-456"))
            self.assertFalse(faces.has_face(owner_id))
            self.assertFalse(voices.training_status(owner_id)["ready"])

    def test_termux_owner_recovery_keeps_account_and_revokes_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(Path(td) / "owner.sqlite3")
            owner = store.setup_owner("owner", "old-pass-123")
            store.bind_owner_device("phone-fingerprint")
            store.set_owner_passphrase_local("owner-phrase-123")
            old_token = store.create_session_for_user(owner["id"])
            self.assertIsNotNone(store.get_session_user(old_token))

            changed = store.reset_owner_password_local("new-pass-456")
            self.assertEqual(changed["username"], "owner")
            self.assertIsNone(store.get_session_user(old_token))
            self.assertIsNone(store.authenticate("owner", "old-pass-123"))
            self.assertIsNotNone(store.authenticate("owner", "new-pass-456"))
            self.assertTrue(store.has_owner())
            self.assertTrue(store.verify_owner_passphrase("owner-phrase-123"))

            mode_token = store.create_session_for_user(owner["id"])
            self.assertIsNotNone(store.get_session_user(mode_token))
            mode = store.reset_owner_mode_local()
            self.assertEqual(mode["username"], "owner")
            self.assertIsNone(store.get_session_user(mode_token))
            self.assertTrue(store.has_owner())
            self.assertFalse(store.has_owner_passphrase())
            self.assertEqual(store.owner_device_fp(), "")
            self.assertIsNotNone(store.authenticate("owner", "new-pass-456"))

    def test_owner_session_device_challenge_over_http(self) -> None:
        import threading
        import urllib.error
        import urllib.request

        from zimil.ops.auth import SESSION_COOKIE_NAME
        from web_app import create_server

        with tempfile.TemporaryDirectory() as td:
            server, state = create_server(host="127.0.0.1", port=0, data_dir=Path(td), load_env=False)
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

                # Owner recognition phrases are set locally from Termux,
                # never through the web API. Local phrase changes revoke old
                # sessions, so log in again before checking the legacy route.
                state.auth.set_owner_passphrase_local("salam2026")
                st, body, cookies = req(
                    "/api/auth/login",
                    {"username": "owner", "password": "pw-12345"},
                    ua="PhoneUA-A",
                )
                self.assertEqual(st, 200, body)
                cookie = cookies[0].split(";")[0] if cookies else ""
                st, body, _ = req(
                    "/api/auth/owner/passphrase",
                    {"password": "pw-12345", "phrase": "web-must-not-set"},
                    cookie=cookie,
                    ua="PhoneUA-A",
                )
                self.assertEqual(st, 404, body)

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

    def test_owner_recovery_commands_are_termux_only(self) -> None:
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "u.sqlite3"
            store = AuthStore(db)
            store.setup_owner("owner", "pw-12345")
            denied = handle_unified_command("/ownerreset confirm", db_path=db, channel="telegram", user_id="111", is_owner=True)
            self.assertIn("Termux", denied["reply"])
            self.assertTrue(store.has_owner())
            made = handle_unified_command(
                "/ownercreate owner2 pw-67890", db_path=db, channel="telegram", user_id="111", is_owner=True
            )
            self.assertIn("الجهاز المحلي", made["reply"])
            self.assertTrue(store.has_owner())
            self.assertEqual(store.get_owner()["username"], "owner")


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
        self.assertIsNotNone(self.auth.authenticate("member1", "member-pass-1"))
        self.assertIsNotNone(self.auth.authenticate("member1@example.com", "member-pass-1"))
        self.assertIsNone(self.auth.authenticate("member1@example.com", "wrong-pass"))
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
        self.assertIsNone(self.auth.authenticate("olduser", "member-pass-1"))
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
        self.assertTrue(chats.summary_payload("owner", "owner")["chats"])

    def test_old_schema_db_migrates_email_columns(self) -> None:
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
        self._server_state = _state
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
        user = self.auth.create_self_user("Fresh@Example.com", "member-pass-9")
        self.assertEqual(user["email"], "fresh@example.com")
        self.assertFalse(user["email_verified"])
        import hashlib
        import sqlite3

        code = self.auth.issue_email_code("fresh@example.com", "register")
        self.assertEqual(len(code), 6)
        with sqlite3.connect(str(self.db_path)) as conn:
            stored_hash = conn.execute(
                "SELECT code_hash FROM auth_email_codes WHERE email=? AND purpose='register'",
                ("fresh@example.com",),
            ).fetchone()[0]
        self.assertTrue(stored_hash.startswith("pbkdf2_email_sha256$"))
        self.assertFalse(self.auth.verify_email_code("fresh@example.com", "000000", "register"))
        self.assertTrue(self.auth.verify_email_code("fresh@example.com", code, "register"))
        self.assertFalse(self.auth.verify_email_code("fresh@example.com", code, "register"))

        # A still-live code from the previous release remains verifiable during rollout.
        legacy_code = "654321"
        legacy_hash = hashlib.sha256(
            f"fresh@example.com:register:{legacy_code}".encode("utf-8")
        ).hexdigest()
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO auth_email_codes(email,purpose,code_hash,expires_at,attempts,last_sent_at) "
                "VALUES(?,?,?,?,0,?)",
                ("fresh@example.com", "register", legacy_hash, __import__("time").time() + 600, __import__("time").time() - 60),
            )
            conn.commit()
        self.assertTrue(self.auth.verify_email_code("fresh@example.com", legacy_code, "register"))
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

    def test_registration_creates_account_only_after_verified_email(self) -> None:
        email = self.auth.begin_self_registration("verified@example.com")
        self.assertEqual(email, "verified@example.com")
        code = self.auth.issue_email_code(email, "register")
        ticket = self.auth.verify_self_registration_email(email, code)
        self.assertTrue(ticket)
        self.assertIsNone(self.auth.user_by_email(email))

        with self.assertRaisesRegex(ValueError, "انتهت صلاحية تأكيد البريد"):
            self.auth.complete_self_registration(email, "member-pass-9", "wrong-ticket", accept_terms=True)
        with self.assertRaisesRegex(ValueError, "لازم توافق على شروط الاستخدام"):
            self.auth.complete_self_registration(email, "member-pass-9", ticket or "")

        created = self.auth.complete_self_registration(email, "member-pass-9", ticket or "", "Test Member", accept_terms=True)
        self.assertTrue(created["email_verified"])
        self.assertEqual(created["email"], email)
        self.assertEqual(created["display_name"], "Test Member")
        self.assertIsNotNone(self.auth.authenticate(email, "member-pass-9"))
        consent = self.auth.voice_training_consent_status(created["id"])
        self.assertTrue(consent["recorded"])
        self.assertTrue(consent["granted"])
        self.assertEqual(consent["policy_version"], "terms-2027-01-02")
        import sqlite3
        with sqlite3.connect(str(self.db_path)) as conn:
            accepted = conn.execute(
                "SELECT terms_version FROM auth_terms_acceptances WHERE user_id = ?",
                (created["id"],),
            ).fetchone()
        self.assertEqual(accepted[0], "terms-2027-01-02")
        terms_status = self.auth.terms_acceptance_status(created["id"])
        self.assertTrue(terms_status["accepted"])
        self.assertEqual(terms_status["terms_version"], "terms-2027-01-02")

        with self.assertRaisesRegex(ValueError, "انتهت صلاحية تأكيد البريد"):
            self.auth.complete_self_registration(email, "member-pass-10", ticket or "", accept_terms=True)

    def test_owner_can_revoke_regular_user_sessions_without_touching_owner(self) -> None:
        user = self.auth.create_user("revoke-me", "member-pass-9", "Member", email="revoke@example.com")
        token = self.auth.create_session_for_user(user["id"])
        self.assertIsNotNone(self.auth.get_session_user(token))
        revoked = self.auth.revoke_user_sessions(user["id"])
        self.assertEqual(revoked, 1)
        self.assertIsNone(self.auth.get_session_user(token))

    def test_registration_ui_has_one_required_terms_acceptance(self) -> None:
        root = Path(__file__).resolve().parents[1]
        html = (root / "ui" / "index.html").read_text(encoding="utf-8")
        terms = (root / "ui" / "terms.html").read_text(encoding="utf-8")
        app_js = (root / "ui" / "app.js").read_text(encoding="utf-8")

        self.assertIn('id="reg-send-code-btn"', html)
        self.assertIn('id="reg-verify-btn"', html)
        self.assertIn('id="reg-complete-btn"', html)
        self.assertIn('id="reg-display-name-input"', html)
        self.assertEqual(html.count('id="reg-accept-terms"'), 1)
        self.assertNotIn("reg-voice-training-consent", html)
        self.assertIn("معالجة المقاطع الصوتية لتحسين صوت زميل", terms)
        self.assertIn("موافقتك الواحدة المطلوبة", terms)
        self.assertIn("/api/auth/register/start", app_js)
        self.assertIn("registration_ticket", app_js)

    def test_registration_ticket_expiry_does_not_create_account(self) -> None:
        import sqlite3
        import time as _time

        email = self.auth.begin_self_registration("expired-ticket@example.com")
        code = self.auth.issue_email_code(email, "register")
        ticket = self.auth.verify_self_registration_email(email, code)
        self.assertTrue(ticket)
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "UPDATE auth_registration_tickets SET expires_at = ? WHERE email = ?",
                (_time.time() - 1, email),
            )
            conn.commit()
        with self.assertRaisesRegex(ValueError, "انتهت صلاحية تأكيد البريد"):
            self.auth.complete_self_registration(email, "member-pass-9", ticket or "", accept_terms=True)
        self.assertIsNone(self.auth.user_by_email(email))

    def test_code_cooldown_attempts_and_expiry(self) -> None:
        import sqlite3
        import time as _time

        self.auth.create_self_user("codes@example.com", "member-pass-9")
        code = self.auth.issue_email_code("codes@example.com", "register")
        with self.assertRaises(ValueError):
            self.auth.issue_email_code("codes@example.com", "register")
        for _ in range(3):
            self.assertFalse(self.auth.verify_email_code("codes@example.com", "999999", "register"))
        self.assertFalse(self.auth.verify_email_code("codes@example.com", code, "register"))
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("UPDATE auth_email_codes SET last_sent_at = ?", (_time.time() - 120,))
            conn.commit()
        code2 = self.auth.issue_email_code("codes@example.com", "register")
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("UPDATE auth_email_codes SET expires_at = ?", (_time.time() - 1,))
            conn.commit()
        self.assertFalse(self.auth.verify_email_code("codes@example.com", code2, "register"))

    def test_owner_password_cannot_be_reset_by_email_code(self) -> None:
        import sqlite3

        owner = self.auth.setup_owner("owner", "owner-secret-1")
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "UPDATE auth_users SET email = ?, email_verified = 1 WHERE id = ?",
                ("owner-recovery@example.com", owner["id"]),
            )
            conn.commit()

        with self.assertRaisesRegex(ValueError, "Termux"):
            self.auth.issue_email_code("owner-recovery@example.com", "reset")
        self.assertFalse(
            self.auth.reset_user_password_by_code(
                "owner-recovery@example.com", "000000", "attacker-new-pass-1"
            )
        )
        self.assertIsNotNone(self.auth.authenticate("owner", "owner-secret-1"))
        self.assertIsNone(self.auth.authenticate("owner", "attacker-new-pass-1"))

    def test_selfedit_password_recovery_uses_hidden_termux_prompt(self) -> None:
        import contextlib as _contextlib
        import io as _io
        from unittest import mock as _mock

        from zimil.ops import selfedit_unlock as _seu

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            output = _io.StringIO()
            with _mock.patch.object(_seu, "_PW_FILE", root / "selfedit_password.json"), _mock.patch.object(
                _seu, "_STATE_FILE", root / "selfedit_unlocks.json"
            ), _contextlib.redirect_stdout(output), _mock.patch(
                "zimil.ops.selfedit_unlock.getpass.getpass",
                side_effect=["new-selfedit-pass-2026", "new-selfedit-pass-2026"],
            ):
                self.assertEqual(
                    _seu.cli_main(
                        [],
                        server_running_fn=lambda: False,
                        input_fn=lambda _prompt: "OWNER",
                        tty_check_fn=lambda: True,
                    ),
                    0,
                )
                self.assertNotIn("new-selfedit-pass-2026", output.getvalue())
                self.assertTrue(_seu.has_password())
                self.assertTrue(_seu.verify_password("new-selfedit-pass-2026", "termux-test")["ok"])

    def test_password_reset_by_email_code(self) -> None:
        self.auth.create_self_user("resetme@example.com", "old-pass-99")
        # Password reset is only available to verified email accounts. Verify
        # the address before creating sessions so this test exercises reset
        # and session invalidation rather than the login verification gate.
        self.auth.confirm_user_email("resetme@example.com")
        old_session, _ = self.auth.authenticate("resetme@example.com", "old-pass-99") or ("", {})
        second_session, _ = self.auth.authenticate("resetme@example.com", "old-pass-99") or ("", {})
        self.assertTrue(old_session)
        self.assertTrue(second_session)
        self.assertIsNotNone(self.auth.get_session_user(old_session))
        self.assertIsNotNone(self.auth.get_session_user(second_session))
        code = self.auth.issue_email_code("resetme@example.com", "reset")
        self.assertFalse(self.auth.reset_user_password_by_code("resetme@example.com", "000000", "new-pass-99"))
        with self.assertRaises(ValueError):
            self.auth.reset_user_password_by_code("resetme@example.com", code, "123")
        self.assertTrue(self.auth.reset_user_password_by_code("resetme@example.com", code, "new-pass-99"))
        self.assertIsNone(self.auth.get_session_user(old_session))
        self.assertIsNone(self.auth.get_session_user(second_session))
        self.assertIsNone(self.auth.authenticate("resetme@example.com", "old-pass-99"))
        self.assertIsNotNone(self.auth.authenticate("resetme@example.com", "new-pass-99"))
        self.assertTrue(self.auth.user_by_email("resetme@example.com")["email_verified"])

    def test_owner_password_and_mode_reset_are_termux_only_over_http(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            try:
                status, body, cookies = req(
                    "/api/auth/setup",
                    {"username": "owner", "password": "owner-secret-1"},
                )
                self.assertEqual(status, 200, body)
                self.assertTrue(body.get("is_owner"), body)
                cookie = cookies[0].split(";")[0] if cookies else ""
                self.assertTrue(cookie.startswith("dooz_session="), cookie)

                status, body, _ = req("/api/auth/owner/reset", {"action": "reset"}, cookie=cookie)
                self.assertEqual(status, 403, body)
                self.assertIn("Termux", body.get("error", ""))

                status, body, _ = req("/api/auth/owner/unbind", {}, cookie=cookie)
                self.assertEqual(status, 403, body)
                self.assertIn("dooz owner mode", body.get("error", ""))

                status, body, _ = req(
                    "/api/auth/biometric/challenge",
                    {"action": "owner_reset"},
                    cookie=cookie,
                )
                self.assertEqual(status, 403, body)
                self.assertIn("Termux", body.get("error", ""))

                status, body, _ = req(
                    "/api/auth/owner/update",
                    {"new_password": "attacker-chosen-password"},
                    cookie=cookie,
                )
                self.assertEqual(status, 403, body)
                self.assertIn("Termux", body.get("error", ""))

            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_http_register_without_smtp_stays_pending(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            server, thread, req = self._boot(td)
            try:
                st, body, _ = req("/api/auth/setup", {"username": "owner", "password": "owner-secret-1"})
                self.assertEqual(st, 200, body)
                st, body, cks = req("/api/auth/register/start", {"email": "newphone@example.com"})
                self.assertEqual(st, 503, body)
                self.assertFalse(body.get("ok"), body)
                self.assertFalse(cks, "no session cookie may be issued before verification")
                self.assertIsNone(self._server_state.auth.user_by_email("newphone@example.com"))
                st, body, cks2 = req("/api/auth/login", {"username": "newphone@example.com", "password": "member-pass-9"})
                self.assertFalse(body.get("ok"), body)
                self.assertFalse(cks2)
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
                    st, body, cks = req("/api/auth/register/start", {"email": "prove@example.com"})
                    self.assertEqual(st, 200, body)
                    self.assertTrue(body.get("needs_verification"), body)
                    self.assertFalse(cks)
                    self.assertEqual(captured.get("to"), "prove@example.com")
                    self.assertTrue(captured.get("code"))
                    self.assertIsNone(self._server_state.auth.user_by_email("prove@example.com"))

                    st, body, cks2 = req("/api/auth/login", {"username": "prove@example.com", "password": "member-pass-9"})
                    self.assertFalse(body.get("ok"), body)
                    self.assertFalse(cks2)

                    st, body, cks3 = req("/api/auth/verify-email", {"email": "prove@example.com", "code": "000000"})
                    self.assertEqual(st, 400, body)
                    st, body, cks4 = req("/api/auth/verify-email", {"email": "prove@example.com", "code": captured["code"]})
                    self.assertEqual(st, 200, body)
                    self.assertTrue(body.get("registration_ticket"), body)
                    self.assertFalse(cks4, "email verification alone must not create a session")
                    self.assertIsNone(self._server_state.auth.user_by_email("prove@example.com"))

                    st, body, cks5 = req("/api/auth/register", {
                        "email": "prove@example.com", "password": "member-pass-9",
                        "display_name": "Prove User", "accept_terms": True,
                        "registration_ticket": body["registration_ticket"],
                    })
                    self.assertEqual(st, 200, body)
                    self.assertTrue(body.get("ok"), body)
                    self.assertTrue(cks5)
                    self.assertTrue(self._server_state.auth.user_by_email("prove@example.com")["email_verified"])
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
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiL"), "ZiMiL")
        self.assertEqual(self.auth.set_assistant_name(user["id"], "ZiMiLK DoOoZ"), "ZiMiLK DoOoZ")
        self.assertEqual(self.auth.assistant_name(user["id"]), "ZiMiLK DoOoZ")
        with self.assertRaises(ValueError):
            self.auth.set_assistant_name(user["id"], "ZiMiL")
        with self.assertRaises(ValueError):
            self.auth.set_assistant_name(user["id"], "ZiMiLK DoOoZ")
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

    def test_login_lockout_updates_are_atomic_across_processes(self) -> None:
        import multiprocessing
        import time

        key = "user:multi-process@example.com"
        method = "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"
        ctx = multiprocessing.get_context(method)
        workers = [
            ctx.Process(
                target=_record_login_failures_worker,
                args=(str(self.db), key, 20),
            )
            for _ in range(3)
        ]
        for worker in workers:
            worker.start()
        deadline = time.monotonic() + 30
        for worker in workers:
            worker.join(max(0.0, deadline - time.monotonic()))
        alive = [worker for worker in workers if worker.is_alive()]
        for worker in alive:
            worker.terminate()
            worker.join(5)
        self.assertFalse(alive, "login lockout workers did not finish within 30 seconds")
        for worker in workers:
            self.assertEqual(worker.exitcode, 0)
        self.assertTrue(AuthStore(self.db).login_locked(key, max_failures=60))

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


class TestEncryptedBackupCollect(unittest.TestCase):
    """The encrypted project archive includes the DB but excludes key material."""

    def test_collect_excludes_secrets_and_includes_database(self) -> None:
        import tempfile
        from pathlib import Path as _P
        from scripts.encrypted_project_backup import iter_backup_files

        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            (root / ".env").write_text("SECRET=1", encoding="utf-8")
            (root / ".env.example").write_text("EXAMPLE=", encoding="utf-8")
            (root / "allowed_external").mkdir()
            (root / "allowed_external" / "vault.env").write_text("K=1", encoding="utf-8")
            data = root / "data"
            data.mkdir()
            (data / "mind.sqlite3").write_bytes(b"SQLite format 3\x00" + b"snapshot")
            (data / "provider_keys.json").write_text('{"OPENAI_API_KEY":"secret"}', encoding="utf-8")
            (root / "code.py").write_text("x = 1", encoding="utf-8")
            (root / "zimil-release.jks").write_bytes(b"PRIVATEKEY")
            (root / "keystore.b64.txt").write_text("QUJD", encoding="utf-8")
            names = {arcname for _source, arcname in iter_backup_files(root, data)}
        self.assertIn(".env.example", names)
        self.assertIn("code.py", names)
        self.assertIn("data/mind.sqlite3", names)
        self.assertNotIn(".env", names)
        self.assertNotIn("allowed_external/vault.env", names)
        self.assertNotIn("data/provider_keys.json", names)
        self.assertNotIn("zimil-release.jks", names)
        self.assertNotIn("keystore.b64.txt", names)


if __name__ == "__main__":
    unittest.main()
