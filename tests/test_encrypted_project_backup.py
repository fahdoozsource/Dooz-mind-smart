from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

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
        (root / ".ENV").write_text("OPENAI_API_KEY=case-insensitive-secret\n", encoding="utf-8")
        (root / "private.key").write_text("private-key-material\n", encoding="utf-8")
        (root / "allowed_external").mkdir()
        (root / "allowed_external" / "vault.json").write_text("secret-vault\n", encoding="utf-8")
        (data / "platform_keys.json").write_text('{"key_hashes": []}\n', encoding="utf-8")
        (data / "runtime_config.json").write_text('{"theme": "dark"}\n', encoding="utf-8")
        (data / "chats_history.json").write_text('{"items": []}\n', encoding="utf-8")
        (data / "server.log").write_text("private log\n", encoding="utf-8")
        (data / "backups").mkdir()
        (data / "backups" / "old.zip").write_bytes(b"old backup")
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
            self.assertNotIn(".ENV", names)
            self.assertNotIn("private.key", names)
            self.assertNotIn("allowed_external/vault.json", names)
            self.assertNotIn("data/platform_keys.json", names)
            self.assertNotIn("data/server.log", names)
            self.assertNotIn("data/backups/old.zip", names)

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

    def test_manifest_preserves_executable_modes_in_restore_staging(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td))
            scripts = root / "scripts"
            scripts.mkdir()
            executable = scripts / "run.sh"
            executable.write_text("#!/bin/sh\necho safe\n", encoding="utf-8")
            executable.chmod(0o755)
            payload = io.BytesIO()
            manifest = build_archive(payload, root, data)
            self.assertEqual(manifest["format_version"], 2)
            record = next(item for item in manifest["files"] if item["path"] == "scripts/run.sh")
            self.assertEqual(record["mode"], 0o755)
            payload.seek(0)
            with zipfile.ZipFile(payload, "r") as archive, tempfile.TemporaryDirectory() as staging:
                report = validate_archive(archive, extract_to=Path(staging))
                restored = Path(staging) / "scripts" / "run.sh"
                self.assertTrue(report["ok"])
                self.assertEqual(restored.stat().st_mode & 0o777, 0o755)

    def test_restore_validation_rejects_noncanonical_and_secret_paths(self) -> None:
        cases = ("../escape.txt", "data/Provider_Keys.JSON", "data/ID_RSA", "data/folder/./file.txt", "data/service-account.JSON")
        for name in cases:
            with self.subTest(name=name):
                payload = io.BytesIO()
                raw = b"must-not-restore"
                record = {
                    "path": name,
                    "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "kind": "file",
                    "mode": 0o600,
                }
                manifest = {
                    "format": "zimil-encrypted-project-backup",
                    "format_version": 2,
                    "file_count": 1,
                    "files": [record],
                }
                with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(name, raw)
                    archive.writestr("backup_manifest.json", json.dumps(manifest))
                payload.seek(0)
                with zipfile.ZipFile(payload, "r") as archive:
                    with self.assertRaises(ValueError):
                        validate_archive(archive)

    def test_build_archive_obeys_total_restore_size_limit(self) -> None:
        from scripts import encrypted_project_backup as backup

        with tempfile.TemporaryDirectory() as td:
            root, data = self._fixture(Path(td))
            with mock.patch.object(backup, "MAX_TOTAL_UNCOMPRESSED_BYTES", 1):
                with self.assertRaisesRegex(ValueError, "total safe backup size limit"):
                    build_archive(io.BytesIO(), root, data)

    def test_restore_validation_rejects_unsafe_permission_bits(self) -> None:
        payload = io.BytesIO()
        raw = b"script"
        record = {
            "path": "scripts/run.sh",
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "kind": "file",
            "mode": 0o777,
        }
        manifest = {
            "format": "zimil-encrypted-project-backup",
            "format_version": 2,
            "file_count": 1,
            "files": [record],
        }
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("scripts/run.sh", raw)
            archive.writestr("backup_manifest.json", json.dumps(manifest))
        payload.seek(0)
        with zipfile.ZipFile(payload, "r") as archive:
            with self.assertRaisesRegex(ValueError, "file mode is invalid"):
                validate_archive(archive)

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
