from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import scripts.encrypted_project_backup as backup_module

from scripts.encrypted_project_backup import (
    build_archive,
    create_encrypted_backup,
    generate_identity,
    iter_backup_files,
    main,
    restore_test,
    validate_archive,
)


class TestEncryptedProjectBackup(unittest.TestCase):
    def _fixture(self, root: Path) -> tuple[Path, Path]:
        data = root / "data"
        data.mkdir(parents=True)
        (root / "src").mkdir()
        (root / "src" / "module.py").write_text("VALUE = 7\n", encoding="utf-8")
        (root / ".env").write_text("OPENAI_API_KEY=must-not-be-backed-up\n", encoding="utf-8")
        (root / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
        (root / "private.key").write_text("private-key-material\n", encoding="utf-8")
        (root / "allowed_external").mkdir()
        (root / "allowed_external" / "vault.json").write_text("secret-vault\n", encoding="utf-8")
        (data / "platform_keys.json").write_text('{"key_hashes": []}\n', encoding="utf-8")
        (data / "runtime_config.json").write_text('{"theme": "dark"}\n', encoding="utf-8")
        (data / "chats_history.json").write_text('{"items": []}\n', encoding="utf-8")
        (data / "server.log").write_text("private log\n", encoding="utf-8")
        (data / "backups").mkdir()
        (data / "backups" / "old.zip").write_bytes(b"old backup")
        (root / "backups").mkdir()
        (root / "backups" / "legacy.zip").write_bytes(b"root backup")
        (root / "src" / "backups").mkdir()
        (root / "src" / "backups" / "nested.zip").write_bytes(b"nested backup")
        db_path = data / "mind_memory.sqlite3"
        with sqlite3.connect(db_path) as db:
            db.execute("CREATE TABLE sample (value TEXT)")
            db.execute("INSERT INTO sample VALUES ('restorable')")
        return root, data

    def test_archive_includes_project_and_sqlite_snapshot_but_excludes_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td))
            names = {name for _, name in iter_backup_files(root, data)}
            self.assertIn("src/module.py", names)
            self.assertIn(".env.example", names)
            self.assertIn("data/runtime_config.json", names)
            self.assertIn("data/chats_history.json", names)
            self.assertIn("data/mind_memory.sqlite3", names)
            self.assertNotIn(".env", names)
            self.assertNotIn("private.key", names)
            self.assertNotIn("allowed_external/vault.json", names)
            self.assertNotIn("data/platform_keys.json", names)
            self.assertNotIn("data/server.log", names)
            self.assertNotIn("data/backups/old.zip", names)
            self.assertNotIn("backups/legacy.zip", names)
            self.assertNotIn("src/backups/nested.zip", names)

    def test_manifest_integrity_and_database_restore_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td))
            payload = io.BytesIO()
            manifest = build_archive(payload, root, data)
            self.assertGreater(manifest["file_count"], 0)
            payload.seek(0)
            with zipfile.ZipFile(payload, "r") as archive:
                report = validate_archive(archive)
            self.assertTrue(report["ok"])
            self.assertGreaterEqual(report["verified_databases"], 1)
            self.assertEqual(report["verified_files"], manifest["file_count"])

    def test_archive_rejects_traversal_and_noncanonical_paths(self) -> None:
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("../escape.txt", "escape")
            archive.writestr("backup_manifest.json", json.dumps({
                "format": "zimil-encrypted-project-backup",
                "format_version": 1,
                "file_count": 1,
                "files": [{"path": "../escape.txt", "sha256": "0" * 64, "size": 6}],
            }))
        payload.seek(0)
        with zipfile.ZipFile(payload, "r") as archive:
            with self.assertRaisesRegex(ValueError, "unsafe archive path"):
                validate_archive(archive)

    def test_archive_rejects_symlink_entries_and_declared_size_bombs(self) -> None:
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            link = zipfile.ZipInfo("link")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "outside")
            archive.writestr("backup_manifest.json", json.dumps({
                "format": "zimil-encrypted-project-backup",
                "format_version": 1,
                "file_count": 1,
                "files": [{"path": "link", "sha256": "0" * 64, "size": 7}],
            }))
        payload.seek(0)
        with zipfile.ZipFile(payload, "r") as archive:
            with self.assertRaisesRegex(ValueError, "unsafe archive path"):
                validate_archive(archive)

        oversized = io.BytesIO()
        with zipfile.ZipFile(oversized, "w") as archive:
            archive.writestr("large.txt", "1234")
            archive.writestr("backup_manifest.json", json.dumps({
                "format": "zimil-encrypted-project-backup",
                "format_version": 1,
                "file_count": 1,
                "files": [{"path": "large.txt", "sha256": "0" * 64, "size": 4}],
            }))
        oversized.seek(0)
        with zipfile.ZipFile(oversized, "r") as archive, mock.patch.object(
            backup_module, "MAX_FILE_BYTES", 3
        ):
            with self.assertRaisesRegex(ValueError, "safe size limit"):
                validate_archive(archive)

    def test_manifest_size_is_checked_before_decompression(self) -> None:
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("backup_manifest.json", "x" * 64)
        payload.seek(0)
        with zipfile.ZipFile(payload, "r") as archive, mock.patch.object(
            backup_module, "MAX_MANIFEST_BYTES", 16
        ):
            with self.assertRaisesRegex(ValueError, "manifest is too large"):
                validate_archive(archive)

    def test_extract_target_cannot_escape_staging_directory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td) / "project")
            payload = io.BytesIO()
            build_archive(payload, root, data)
            payload.seek(0)
            stage = Path(td) / "stage"
            outside = Path(td) / "outside"
            stage.mkdir()
            outside.mkdir()
            try:
                (stage / "data").symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("directory symlinks unavailable")
            with zipfile.ZipFile(payload, "r") as archive:
                with self.assertRaisesRegex(ValueError, "escapes the staging directory"):
                    validate_archive(archive, extract_to=stage)

    def test_backup_closes_age_pipes_after_success(self) -> None:
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stdin = io.BytesIO()
            stderr = io.BytesIO(b"")
            fake = SimpleNamespace(stdin=stdin, stderr=stderr, returncode=0,
                                   wait=lambda: 0, kill=lambda: None)
            with mock.patch.object(backup_module, "_server_running", return_value=False), \
                 mock.patch.object(backup_module.shutil, "which", return_value="/usr/bin/age"), \
                 mock.patch.object(backup_module.subprocess, "Popen", return_value=fake), \
                 mock.patch.object(backup_module, "build_archive", return_value={"files": 1}):
                archive = create_encrypted_backup(root, root / "data", root / "out", "age1testrecipient")
            self.assertTrue(archive.is_file())
            self.assertTrue(stdin.closed)
            self.assertTrue(stderr.closed)

    def test_backup_creation_refuses_while_server_is_running(self) -> None:
        with mock.patch.object(backup_module, "_server_running", return_value=True), mock.patch.object(
            backup_module.shutil, "which", return_value="/usr/bin/age"
        ):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                with self.assertRaisesRegex(RuntimeError, "dooz stop"):
                    create_encrypted_backup(root, root / "data", root / "out", "age1testrecipient")

    def test_backup_creation_is_disabled_without_explicit_opt_in(self) -> None:
        with mock.patch.dict(os.environ, {"DOOZ_ENABLE_ENCRYPTED_PROJECT_BACKUP": ""}):
            self.assertEqual(main(["--create"]), 2)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age CLI not installed")
    def test_real_age_encryption_and_restore_test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td) / "project")
            key = Path(td) / "recovery.agekey"
            recipient = generate_identity(key)
            output = Path(td) / "encrypted"
            archive = create_encrypted_backup(root, data, output, recipient)
            self.assertTrue(archive.is_file())
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(b"must-not-be-backed-up", archive.read_bytes())
            report = restore_test(archive, key)
            self.assertTrue(report["ok"])
            self.assertGreaterEqual(report["verified_databases"], 1)


if __name__ == "__main__":
    unittest.main()
