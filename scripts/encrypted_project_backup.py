#!/usr/bin/env python3
"""Authenticated age-encrypted project backup; disabled until explicit owner opt-in."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from zimil.core import config

DEFAULT_IDENTITY = Path.home() / ".config" / "zimil" / "backup.agekey"
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".gradle", "build", "dist",
    "allowed_external", ".uploads", ".ssh", "secrets", "secret", "vault", "credentials", "tokens", "keys",
}
EXCLUDED_SUFFIXES = {
    ".log", ".tmp", ".bak", ".pem", ".key", ".p12", ".pfx", ".jks",
    ".keystore", ".agekey", ".age", ".env", ".token", ".credentials", ".secret", ".p8", ".der", ".asc",
}
SQLITE_SUFFIXES = {".sqlite", ".sqlite3", ".db"}
SECRET_FILE_NAMES = {"platform_keys.json", "server.log", "api_keys.json", "provider_keys.json", "secrets.json", "private_key.json", "tokens.json", "token.json"}
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_FILES = 50_000
MAX_SINGLE_FILE_BYTES = 8 * 1024 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 20 * 1024 * 1024 * 1024
MAX_SQLITE_SNAPSHOT_BYTES = 512 * 1024 * 1024


def _within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _excluded(path: Path, root: Path, data_dir: Path) -> bool:
    name = path.name
    folded = name.casefold()
    if folded == ".env" or (folded.startswith(".env.") and folded != ".env.example"):
        return True
    if folded in SECRET_FILE_NAMES or folded.startswith("credentials") or "service-account" in folded:
        return True
    if _within(path.resolve(), data_dir) and re.search(
        r"(?:^|[_-])(api[_-]?key|provider[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|secret)(?:$|[_-])",
        name,
        re.I,
    ):
        return True
    if path.suffix.casefold() in EXCLUDED_SUFFIXES:
        return True
    if folded.endswith(("-wal", "-shm")):
        return True
    if any(part.casefold() in EXCLUDED_DIRS for part in path.parts):
        return True
    if _within(path.resolve(), data_dir) and "backups" in {
        part.casefold() for part in path.relative_to(data_dir).parts
    }:
        return True
    if folded in {"keystore.b64.txt", "id_rsa", "id_ed25519", "id_ecdsa"}:
        return True
    return False


def iter_backup_files(root: Path, data_dir: Path) -> list[tuple[Path, str]]:
    """Return deterministic source/archive path pairs, including external DATA_DIR."""
    root = root.resolve()
    data_dir = data_dir.resolve()
    items: dict[str, Path] = {}

    def collect(base: Path, prefix: str) -> None:
        if not base.is_dir():
            return
        for current, dirs, files in os.walk(base, followlinks=False):
            current_path = Path(current)
            dirs[:] = sorted(
                d for d in dirs
                if d.casefold() not in EXCLUDED_DIRS and not (current_path == data_dir and d.casefold() == "backups")
            )
            for filename in sorted(files):
                source = current_path / filename
                if source.is_symlink() or not source.is_file() or _excluded(source, root, data_dir):
                    continue
                rel = source.relative_to(base).as_posix()
                arcname = f"{prefix}/{rel}" if prefix else rel
                items[arcname] = source

    collect(root, "")
    if not _within(data_dir, root):
        collect(data_dir, "runtime_data")
    return [(items[name], name) for name in sorted(items)]


def _sqlite_snapshot(path: Path) -> bytes:
    uri = path.resolve().as_uri() + "?mode=ro"
    source = sqlite3.connect(uri, uri=True)
    snapshot = sqlite3.connect(":memory:")
    try:
        source.backup(snapshot)
        if not hasattr(snapshot, "serialize"):
            raise RuntimeError("Python SQLite serialize() is required for safe in-memory backup.")
        return snapshot.serialize()
    finally:
        snapshot.close()
        source.close()


def _write_file(zf: zipfile.ZipFile, source: Path, arcname: str) -> dict[str, Any]:
    if source.stat().st_size > MAX_SINGLE_FILE_BYTES:
        raise ValueError(f"Project file exceeds the safe backup size limit: {arcname}.")
    suffix = source.suffix.lower()
    is_sqlite = suffix in SQLITE_SUFFIXES
    if is_sqlite:
        try:
            with source.open("rb") as handle:
                is_sqlite = handle.read(16) == b"SQLite format 3\x00"
        except OSError:
            is_sqlite = False
    if is_sqlite:
        raw = _sqlite_snapshot(source)
        if len(raw) > MAX_SQLITE_SNAPSHOT_BYTES:
            raise ValueError(f"SQLite database exceeds the safe snapshot limit: {arcname}.")
        zf.writestr(arcname, raw)
        return {
            "path": arcname,
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "kind": "sqlite_snapshot",
            "mode": stat.S_IMODE(source.stat().st_mode) & 0o755,
        }

    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as handle, zf.open(arcname, "w") as target:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
            target.write(chunk)
    return {
        "path": arcname,
        "size": size,
        "sha256": digest.hexdigest(),
        "kind": "file",
        "mode": stat.S_IMODE(source.stat().st_mode) & 0o755,
    }


def build_archive(target: BinaryIO, root: Path, data_dir: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    total_bytes = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for source, arcname in iter_backup_files(root, data_dir):
            if len(files) >= MAX_ARCHIVE_FILES:
                raise ValueError("Project contains too many files for a safe backup.")
            record = _write_file(zf, source, arcname)
            if record["size"] > MAX_SINGLE_FILE_BYTES:
                raise ValueError(f"Project file exceeds the safe backup size limit: {arcname}.")
            total_bytes += int(record["size"])
            if total_bytes > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise ValueError("Project exceeds the total safe backup size limit.")
            files.append(record)
        manifest = {
            "format": "zimil-encrypted-project-backup",
            "format_version": 2,
            "app_version": config.APP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "file_count": len(files),
            "files": files,
            "excluded_policy": [
                ".env and .env.* except .env.example",
                "allowed_external secret vault",
                "provider/platform key material and credential files",
                "logs, temporary files, caches, build outputs and prior backups",
            ],
        }
        manifest_raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        if total_bytes + len(manifest_raw) > MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise ValueError("Project plus backup manifest exceeds the total safe backup size limit.")
        zf.writestr("backup_manifest.json", manifest_raw)
    return manifest


def validate_archive(zf: zipfile.ZipFile, *, extract_to: Path | None = None) -> dict[str, Any]:
    infos = zf.infolist()
    names = [info.filename for info in infos]
    if len(names) > MAX_ARCHIVE_FILES + 1:
        raise ValueError("Backup contains too many files.")
    if len(names) != len(set(names)):
        raise ValueError("Backup contains duplicate archive paths.")
    total_uncompressed = 0
    for info in infos:
        name = info.filename
        posix = PurePosixPath(name)
        segments = name.split("/")
        if (
            not name
            or "\x00" in name
            or "\\" in name
            or name.startswith("/")
            or re.match(r"^[A-Za-z]:", name)
            or any(part in {"", ".", ".."} for part in segments)
            or posix.is_absolute()
            or posix.as_posix() != name
        ):
            raise ValueError("Backup contains an unsafe or non-canonical archive path.")
        if info.file_size < 0 or info.file_size > MAX_SINGLE_FILE_BYTES:
            raise ValueError("Backup contains a file larger than the restore safety limit.")
        total_uncompressed += info.file_size
        if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise ValueError("Backup exceeds the total uncompressed restore safety limit.")
    try:
        manifest_raw = zf.read("backup_manifest.json")
    except KeyError as exc:
        raise ValueError("Backup manifest is missing.") from exc
    if len(manifest_raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Backup manifest is too large.")
    manifest = json.loads(manifest_raw.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Backup manifest must be a JSON object.")
    if manifest.get("format") != "zimil-encrypted-project-backup" or manifest.get("format_version") != 2:
        raise ValueError("Unsupported backup format.")
    records = manifest.get("files")
    if not isinstance(records, list) or len(records) != int(manifest.get("file_count") or -1):
        raise ValueError("Backup manifest file list is invalid.")
    expected = {str(item.get("path") or "") for item in records if isinstance(item, dict)}
    if len(expected) != len(records) or expected != (set(names) - {"backup_manifest.json"}):
        raise ValueError("Backup contents do not match the manifest.")
    verified_databases = 0
    verified_bytes = 0
    if extract_to is not None:
        extract_to.mkdir(parents=True, exist_ok=True)
        os.chmod(extract_to, 0o700)
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Backup manifest entry is invalid.")
        name = str(item.get("path") or "")
        posix_name = PurePosixPath(name)
        mode = item.get("mode")
        expected_size = item.get("size")
        expected_hash = item.get("sha256")
        kind = item.get("kind")
        if type(mode) is not int or mode < 0 or mode & ~0o755:
            raise ValueError(f"Backup file mode is invalid for {name}.")
        if type(expected_size) is not int or expected_size < 0 or expected_size > MAX_SINGLE_FILE_BYTES:
            raise ValueError(f"Backup file size is invalid for {name}.")
        if kind not in {"file", "sqlite_snapshot"}:
            raise ValueError(f"Backup file kind is invalid for {name}.")
        if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            raise ValueError(f"Backup SHA-256 value is invalid for {name}.")
        if (
            posix_name.name.casefold() in SECRET_FILE_NAMES
            or posix_name.name.casefold() == ".env"
            or (
                posix_name.name.casefold().startswith(".env.")
                and posix_name.name.casefold() != ".env.example"
            )
            or posix_name.name.casefold().startswith("credentials")
            or "service-account" in posix_name.name.casefold()
            or posix_name.name.casefold() in {
                "keystore.b64.txt", "id_rsa", "id_ed25519", "id_ecdsa"
            }
            or posix_name.suffix.casefold() in EXCLUDED_SUFFIXES
            or any(part.casefold() in EXCLUDED_DIRS for part in posix_name.parts)
            or (
                bool(posix_name.parts)
                and posix_name.parts[0] in {"data", "runtime_data"}
                and re.search(
                    r"(?:^|[_-])(api[_-]?key|provider[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|secret)(?:$|[_-])",
                    posix_name.name,
                    re.I,
                )
            )
            or any(part.casefold() == "backups" for part in posix_name.parts)
        ):
            raise ValueError(f"Backup contains a prohibited secret or recursive-backup path: {name}.")
        digest = hashlib.sha256()
        size = 0
        is_database = str(item.get("kind")) == "sqlite_snapshot"
        if is_database and zf.getinfo(name).file_size > MAX_SQLITE_SNAPSHOT_BYTES:
            raise ValueError(f"SQLite snapshot exceeds the safe validation limit: {name}.")
        target = extract_to.joinpath(*posix_name.parts) if extract_to is not None else None
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            output = target.open("wb")
        else:
            output = None
        try:
            if is_database:
                raw = zf.read(name)
                digest.update(raw)
                size = len(raw)
                if output is not None:
                    output.write(raw)
                with sqlite3.connect(":memory:") as db:
                    db.deserialize(raw)
                    result = db.execute("PRAGMA quick_check").fetchone()
                    if not result or str(result[0]).lower() != "ok":
                        raise ValueError(f"SQLite integrity check failed for {name}.")
                verified_databases += 1
            else:
                with zf.open(name, "r") as source:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                        size += len(chunk)
                        if output is not None:
                            output.write(chunk)
        finally:
            if output is not None:
                output.close()
        if digest.hexdigest() != expected_hash or size != expected_size:
            raise ValueError(f"Backup integrity check failed for {name}.")
        if target is not None:
            os.chmod(target, mode)
        verified_bytes += size
    return {
        "ok": True,
        "verified_files": len(records),
        "verified_databases": verified_databases,
        "verified_bytes": verified_bytes,
    }


def generate_identity(identity_path: Path) -> str:
    if not shutil.which("age-keygen"):
        raise RuntimeError("age-keygen is not installed.")
    path = identity_path.expanduser().resolve()
    if path.exists():
        raise FileExistsError("Recovery identity already exists; refusing to overwrite it.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    subprocess.run(["age-keygen", "-o", str(path)], check=True, capture_output=True, text=True)
    os.chmod(path, 0o600)
    match = re.search(r"(?m)^# public key: (age1[0-9a-z]+)\s*$", path.read_text(encoding="utf-8"))
    if not match:
        raise RuntimeError("Could not read the public recipient from the generated identity.")
    return match.group(1)


def create_encrypted_backup(root: Path, data_dir: Path, output_dir: Path, recipient: str) -> Path:
    if not shutil.which("age"):
        raise RuntimeError("age is not installed.")
    if not recipient.startswith("age1"):
        raise ValueError("DOOZ_BACKUP_RECIPIENT must be a valid age public recipient.")
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(output_dir, 0o700)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    output = output_dir / f"zimil-project-{stamp}-{secrets.token_hex(3)}.zip.age"
    with output.open("xb") as encrypted:
        os.chmod(output, 0o600)
        process = subprocess.Popen(
            ["age", "-r", recipient],
            stdin=subprocess.PIPE,
            stdout=encrypted,
            stderr=subprocess.PIPE,
        )
        try:
            if process.stdin is None:
                raise RuntimeError("Could not open the age encryption stream.")
            manifest = build_archive(process.stdin, root, data_dir)
            process.stdin.close()
            stderr = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
            if process.stderr and not process.stderr.closed:
                process.stderr.close()
            code = process.wait()
            if code != 0:
                raise RuntimeError(f"age encryption failed ({code}): {stderr[:200]}")
        except Exception:
            for stream in (process.stdin, process.stderr):
                try:
                    if stream and not stream.closed:
                        stream.close()
                except Exception:
                    pass
            try:
                if process.poll() is None:
                    process.kill()
            except ProcessLookupError:
                pass
            process.wait()
            output.unlink(missing_ok=True)
            raise
    return output


def restore_test(archive_path: Path, identity_path: Path) -> dict[str, Any]:
    if not shutil.which("age"):
        raise RuntimeError("age is not installed.")
    identity = identity_path.expanduser().resolve()
    if not identity.is_file():
        raise FileNotFoundError("Recovery identity file was not found.")
    if identity.stat().st_mode & 0o077:
        raise PermissionError("Recovery identity must be private (chmod 600).")
    with tempfile.TemporaryFile(mode="w+b") as decrypted:
        result = subprocess.run(
            ["age", "-d", "-i", str(identity), str(archive_path)],
            stdout=decrypted,
            stderr=subprocess.PIPE,
            check=False,
        )
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"Backup decryption failed ({result.returncode}): {detail}")
        decrypted.seek(0)
        with zipfile.ZipFile(decrypted, "r") as zf, tempfile.TemporaryDirectory(prefix="zimil-restore-test-") as staging:
            report = validate_archive(zf, extract_to=Path(staging))
    return report


def upload_encrypted_backup(archive_path: Path, remote: str) -> str:
    if not shutil.which("rclone"):
        raise RuntimeError("rclone is not installed.")
    if ":" not in remote:
        raise ValueError("DOOZ_RCLONE_REMOTE must be a configured rclone remote.")
    remote_name = remote.split(":", 1)[0]
    remotes = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, check=True).stdout.splitlines()
    if f"{remote_name}:" not in remotes:
        raise RuntimeError("Configured rclone remote was not found.")
    remote_type = subprocess.run(
        ["rclone", "config", "get", remote_name, "type"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if remote_type != "crypt":
        raise RuntimeError("Refusing upload: DOOZ_RCLONE_REMOTE must be an rclone crypt remote.")
    target = remote.rstrip("/") + "/" + archive_path.name
    subprocess.run(["rclone", "copyto", str(archive_path), target], check=True)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init-key", nargs="?", const=str(DEFAULT_IDENTITY), metavar="PATH")
    group.add_argument("--create", action="store_true")
    group.add_argument("--restore-test", type=Path, metavar="ARCHIVE")
    parser.add_argument("--upload", action="store_true", help="upload the newly created encrypted archive through an rclone crypt remote")
    args = parser.parse_args(argv)
    if args.upload and not args.create:
        parser.error("--upload can only be used with --create")
    try:
        if args.init_key:
            recipient = generate_identity(Path(args.init_key))
            print("[OK] Recovery identity created. Store the private identity offline; public recipient:", recipient)
            return 0
        if args.restore_test:
            identity = os.environ.get("DOOZ_BACKUP_IDENTITY", "").strip()
            if not identity:
                raise ValueError("Set DOOZ_BACKUP_IDENTITY to the separate recovery identity path.")
            report = restore_test(args.restore_test, Path(identity))
            print("[OK] Restore test passed:", json.dumps(report, ensure_ascii=False))
            return 0
        if os.environ.get("DOOZ_ENABLE_ENCRYPTED_PROJECT_BACKUP", "").strip() != "1":
            print("[BACKUP] Full encrypted project backup is prepared but disabled; owner opt-in is required.")
            return 2
        recipient = os.environ.get("DOOZ_BACKUP_RECIPIENT", "").strip()
        if not recipient:
            raise ValueError("Set DOOZ_BACKUP_RECIPIENT to the public age recipient.")
        output_dir = config.get_backups_dir() / "encrypted"
        archive = create_encrypted_backup(config.BASE_DIR, config.DATA_DIR, output_dir, recipient)
        print(f"[OK] Encrypted project archive created: {archive.name} ({archive.stat().st_size} bytes).")
        if args.upload:
            remote = os.environ.get("DOOZ_RCLONE_REMOTE", "").strip()
            if not remote:
                raise ValueError("Set DOOZ_RCLONE_REMOTE to an rclone crypt remote before upload.")
            target = upload_encrypted_backup(archive, remote)
            print("[OK] Encrypted archive uploaded through crypt remote:", target)
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        print(f"[BACKUP] {type(exc).__name__}: {str(exc)[:220]}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
