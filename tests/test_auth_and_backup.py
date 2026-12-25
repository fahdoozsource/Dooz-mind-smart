"""Unit tests for auth.py and backup.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import backup
from auth import AuthStore, hash_password, verify_password
from router_memory import MemoryStore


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
        owner = self.auth.setup_owner("Fahd", "owner-secret-1", "فهد")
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
        old_tok, _ = self.auth.authenticate("fahd", "owner-secret-1") or ("", {})
        with self.assertRaises(PermissionError):
            self.auth.update_owner(owner["id"], "wrong-pass", new_username="fahd2")
        with self.assertRaises(ValueError):
            self.auth.update_owner(owner["id"], "owner-secret-1", new_username="member1")
        updated = self.auth.update_owner(owner["id"], "owner-secret-1", new_username="fahd_new", new_password="new-owner-password")
        self.assertEqual(updated["username"], "fahd_new")
        self.assertIsNone(self.auth.get_session_user(old_tok))
        self.assertIsNone(self.auth.authenticate("fahd", "owner-secret-1"))
        self.assertIsNotNone(self.auth.authenticate("fahd_new", "new-owner-password"))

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
                "backup.urllib.request.urlopen",
                side_effect=[
                    _FakeHttpResp({"access_token": "acc_1"}),
                    _FakeHttpResp({"id": "file_12345678", "name": "dooz-memory-test.json", "size": 321}),
                ],
            ):
                up = backup.drive_upload_backup(self.memory)
                self.assertTrue(up["ok"])
                self.assertEqual(up["file_id"], "file_12345678")

            with mock.patch(
                "backup.urllib.request.urlopen",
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
                "backup.urllib.request.urlopen",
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
            store = AuthStore(Path(td) / "auth.sqlite3")
            self.assertFalse(store.set_owner_passphrase("abc"))
            self.assertTrue(store.set_owner_passphrase("salam2026"))
            self.assertTrue(store.has_owner_passphrase())
            self.assertTrue(store.verify_owner_passphrase("salam2026"))
            self.assertFalse(store.verify_owner_passphrase("wrong-phrase"))
            store.setup_owner("fahd", "pw-12345")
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
            store.setup_owner("fahd-new", "pw-67890")
            self.assertTrue(store.has_owner())
            self.assertTrue(store.reset_owner_account()["ok"])
            self.assertFalse(store.has_owner())

    def test_owner_session_device_challenge_over_http(self) -> None:
        import threading
        import urllib.error
        import urllib.request

        from auth import SESSION_COOKIE_NAME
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
                st, body, cks = req("/api/auth/setup", {"username": "fahd", "password": "pw-12345"}, ua="PhoneUA-A")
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
        from unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "u.sqlite3"
            ref = handle_unified_command("/ownerreset", db_path=db, channel="telegram", user_id="999", is_owner=False)
            self.assertIn("للمالك فقط", ref["reply"])
            warn = handle_unified_command("/ownerreset", db_path=db, channel="telegram", user_id="999", is_owner=True)
            self.assertIn("confirm", warn["reply"])
            AuthStore(db).setup_owner("fahd", "pw-12345")
            done = handle_unified_command(
                "/ownerreset confirm", db_path=db, channel="telegram", user_id="999", is_owner=True
            )
            self.assertIn("تم مسح", done["reply"])
            self.assertFalse(AuthStore(db).has_owner())
            made = handle_unified_command(
                "/ownercreate fahd2 pw-67890", db_path=db, channel="telegram", user_id="999", is_owner=True
            )
            self.assertIn("تم إنشاء", made["reply"])
            store = AuthStore(db)
            self.assertTrue(store.has_owner())
            self.assertEqual(store.get_owner()["username"], "fahd2")


if __name__ == "__main__":
    unittest.main()
