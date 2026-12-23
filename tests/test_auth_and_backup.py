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


if __name__ == "__main__":
    unittest.main()
