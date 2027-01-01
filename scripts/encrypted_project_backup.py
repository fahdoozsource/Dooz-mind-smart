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
import stat
import sqlite3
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
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".gradle", "build", "dist", "backups",
    "allowed_external", ".uploads", ".ssh", "secrets", "secret", "vault", "credentials", "tokens", "keys",
}
EXCLUDED_SUFFIXES = {
    ".log", ".tmp", ".bak", ".pem", ".key", ".p12", ".pfx", ".jks",
    ".keystore", ".agekey", ".age", ".env", ".token", ".credentials", ".secret", ".p8", ".der", ".asc",
}
SQLITE_SUFFIXES = {".sqlite", ".sqlite3", ".db"}
SECRET_FILE_NAMES = {"platform_keys.json", "server.log", "api_keys.json", "provider_keys.json", "secrets.json", "private_key.json", "tokens.json", "token.json"}
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_FILES = 100_000
MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024 * 1024


def _within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _excluded(path: Path, root: Path, data_dir: Path) -> bool:
    parts = path.parts
    name = path.name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if name in SECRET_FILE_NAMES or name.startswith("credentials") or "service-account" in name.lower():
        return True
    if _within(path.resolve(), data_dir) and re.search(
        r"(?:^|[_-])(api[_-]?key|provider[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|secret)(?:$|[_-])",
        name,
        re.I,
    ):
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if name.endswith(("-wal", "-shm")):
        return True
    if any(part in EXCLUDED_DIRS for part in parts):
        return True
    if _within(path.resolve(), data_dir) and "backups" in path.relative_to(data_dir).parts:
        return True
    if name in {"keystore.b64.txt", "id_rsa", "id_ed25519", "id_ecdsa"}:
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
                if d not in EXCLUDED_DIRS and not (current_path == data_dir and d == "backups")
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
        zf.writestr(arcname, raw)
        return {"path": arcname, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "kind": "sqlite_snapshot"}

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
    return {"path": arcname, "size": size, "sha256": digest.hexdigest(), "kind": "file"}


def build_archive(target: BinaryIO, root: Path, data_dir: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for source, arcname in iter_backup_files(root, data_dir):
            files.append(_write_file(zf, source, arcname))
        manifest = {
            "format": "zimil-encrypted-project-backup",
            "format_version": 1,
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
        zf.writestr(
            "backup_manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )
    return manifest


def validate_archive(zf: zipfile.ZipFile, *, extract_to: Path | None = None) -> dict[str, Any]:
    infos = zf.infolist()
    names = [info.filename for info in infos]
    if len(infos) > MAX_ARCHIVE_FILES:
        raise ValueError("Backup contains too many files.")
    if len(names) != len(set(names)):
        raise ValueError("Backup contains duplicate archive paths.")
    total_declared = 0
    info_by_name: dict[str, zipfile.ZipInfo] = {}
    for info in infos:
        name = info.filename
        posix = PurePosixPath(name)
        mode = info.external_attr >> 16
        if (
            not name
            or name.endswith("/")
            or posix.as_posix() != name
            or posix.is_absolute()
            or not posix.parts
            or ".." in posix.parts
            or "\\" in name
            or info.is_dir()
            or stat.S_ISLNK(mode)
        ):
            raise ValueError("Backup contains an unsafe archive path or link.")
        if info.file_size < 0 or info.file_size > MAX_FILE_BYTES:
            raise ValueError(f"Backup file exceeds the safe size limit: {name}.")
        total_declared += info.file_size
        if total_declared > MAX_TOTAL_BYTES:
            raise ValueError("Backup exceeds the safe total uncompressed size limit.")
        info_by_name[name] = info
    manifest_info = info_by_name.get("backup_manifest.json")
    if manifest_info is None:
        raise ValueError("Backup manifest is missing.")
    if manifest_info.file_size > MAX_MANIFEST_BYTES:
        raise ValueError("Backup manifest is too large.")
    manifest_raw = zf.read(manifest_info)
    if len(manifest_raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Backup manifest is too large.")
    manifest = json.loads(manifest_raw.decode("utf-8"))
    if manifest.get("format") != "zimil-encrypted-project-backup" or manifest.get("format_version") != 1:
        raise ValueError("Unsupported backup format.")
    records = manifest.get("files")
    if not isinstance(records, list) or len(records) != int(manifest.get("file_count") or -1):
        raise ValueError("Backup manifest file list is invalid.")
    expected = {str(item.get("path") or "") for item in records if isinstance(item, dict)}
    if len(expected) != len(records) or expected != (set(names) - {"backup_manifest.json"}):
        raise ValueError("Backup contents do not match the manifest.")
    verified_databases = 0
    verified_bytes = 0
    extract_root: Path | None = None
    if extract_to is not None:
        extract_to.mkdir(parents=True, exist_ok=True)
        os.chmod(extract_to, 0o700)
        extract_root = extract_to.resolve()
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("Backup manifest entry is invalid.")
        name = str(item.get("path") or "")
        posix_name = PurePosixPath(name)
        if (
            posix_name.name in SECRET_FILE_NAMES
            or posix_name.name == ".env"
            or (posix_name.name.startswith(".env.") and posix_name.name != ".env.example")
            or posix_name.name.startswith("credentials")
            or posix_name.suffix.lower() in EXCLUDED_SUFFIXES
            or any(part in EXCLUDED_DIRS for part in posix_name.parts)
            or (
                bool(posix_name.parts)
                and posix_name.parts[0] in {"data", "runtime_data"}
                and re.search(
                    r"(?:^|[_-])(api[_-]?key|provider[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|secret)(?:$|[_-])",
                    posix_name.name,
                    re.I,
                )
            )
            or "backups" in posix_name.parts
        ):
            raise ValueError(f"Backup contains a prohibited secret or recursive-backup path: {name}.")
        digest = hashlib.sha256()
        size = 0
        is_database = str(item.get("kind")) == "sqlite_snapshot"
        target = extract_to.joinpath(*posix_name.parts) if extract_to is not None else None
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            if extract_root is None or not _within(target.parent.resolve(), extract_root):
                raise ValueError("Backup extraction path escapes the staging directory.")
            if target.exists() or target.is_symlink():
                raise ValueError(f"Refusing to overwrite an existing restore target: {name}.")
            output = target.open("xb")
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
        if digest.hexdigest() != item.get("sha256") or size != int(item.get("size") or -1):
            raise ValueError(f"Backup integrity check failed for {name}.")
        if target is not None:
            os.chmod(target, 0o600)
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


def _server_running(proc_root: Path = Path("/proc")) -> bool:
    """Fail closed unless the project web server is confirmed stopped."""
    pgrep = shutil.which("pgrep")
    if pgrep:
        try:
            result = subprocess.run(
                [pgrep, "-f", "[w]eb_app.py"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            if result.returncode == 0:
                return True
            if result.returncode == 1:
                return False
            return True
        except (OSError, subprocess.TimeoutExpired):
            return True
    if not proc_root.is_dir():
        return True
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ")
            except FileNotFoundError:
                continue
            except OSError:
                return True
            if b"web_app.py" in cmdline:
                return True
        return False
    except OSError:
        return True


def create_encrypted_backup(root: Path, data_dir: Path, output_dir: Path, recipient: str) -> Path:
    if _server_running():
        raise RuntimeError("Stop ZiMiL first with 'dooz stop' before creating a consistent project backup.")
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
            code = process.wait()
            if code != 0:
                raise RuntimeError(f"age encryption failed ({code}): {stderr[:200]}")
        except Exception:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            process.wait()
            output.unlink(missing_ok=True)
            raise
        finally:
            # Popen owns pipe wrappers in the parent too; explicitly close
            # both ends after success or failure to avoid descriptor leaks.
            for stream in (process.stdin, process.stderr):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass
    return output


def restore_test(archive_path: Path, identity_path: Path) -> dict[str, Any]:
    if not shutil.which("age"):
        raise RuntimeError("age is not installed.")
    identity = identity_path.expanduser().resolve()
    if not identity.is_file():
        raise FileNotFoundError("Recovery identity file was not found.")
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
