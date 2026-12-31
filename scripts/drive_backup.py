#!/usr/bin/env python3
"""ZiMiL project backup to Google Drive (record 25, the owner's standing rule).

Zips the whole project (code, UI, scripts, Android templates, tests, docs —
never .env, vault secrets, databases, signing keystores or .git) and uploads it to Google Drive
with a clear dated Arabic name, then trashes older project backups keeping
the newest three. Runs automatically at the end of `dooz update` (quietly
skips when GOOGLE_DRIVE_* keys are not configured) and on demand via
`dooz backup-drive`. Secrets are read only from the local .env / environment
and are never printed.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zimil.core import config as config  # noqa: E402
from zimil.ops.backup import _drive_get_access_token, drive_status  # noqa: E402

_SKIP_DIRS = {".git", "__pycache__", ".ruff_cache", "node_modules", ".venv", "venv",
              "data", "dist", "build", "out", "target", ".cache", ".pytest_cache",
              "allowed_external", ".arena-reports"}
_SKIP_SUFFIXES = (".pyc", ".sqlite3", ".db", ".apk", ".jks", ".keystore", ".pem", ".key", ".p12", ".pfx", ".sqlite3-wal", ".sqlite3-shm", ".db-wal", ".db-shm", ".log", ".tmp", ".bak")
_NAME_PREFIX = "ZiMiL — نسخة المشروع الكاملة — "


def _collect_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        rel = Path(dirpath)
        try:
            parts = rel.relative_to(root).parts
        except ValueError:
            parts = ()
        if parts[:2] == ("android", "android"):
            dirnames[:] = []
            continue
        for fn in filenames:
            low = fn.lower()
            if (
                low == ".env"
                or (low.startswith(".env.") and low != ".env.example")
                or low.endswith(".env")
                or low == ".envrc"
                or low in {"chats_history.json", "dooz_runtime_config.json", ".server.pid"}
                or ".bak" in low
                or low == "keystore.b64.txt"
                or (low.startswith("credentials") and low.endswith(".json"))
                or (("service-account" in low or "service_account" in low) and low.endswith(".json"))
            ):
                continue
            if Path(fn).suffix in _SKIP_SUFFIXES:
                continue
            files.append(rel / fn)
    return sorted(files)


def _build_zip(root: Path, out: Path) -> tuple[int, int]:
    files = _collect_files(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, f.relative_to(root).as_posix())
    return len(files), out.stat().st_size


def _api(token: str, method: str, url: str, data: bytes | None = None, ctype: str | None = None, timeout: int = 60):
    headers = {"Authorization": f"Bearer {token}"}
    if ctype:
        headers["Content-Type"] = ctype
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw else {}


def _upload(token: str, folder_id: str, name: str, content: bytes) -> dict:
    meta: dict = {"name": name, "mimeType": "application/zip"}
    if folder_id:
        meta["parents"] = [folder_id]
    boundary = f"zimil_{secrets.token_hex(12)}"
    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta, ensure_ascii=False)}\r\n"
        f"--{boundary}\r\n"
        "Content-Type: application/zip\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return _api(
        token, "POST",
        "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,size",
        data=body, ctype=f"multipart/related; boundary={boundary}", timeout=120,
    )


def _cleanup_old(token: str, folder_id: str, keep: int = 3) -> None:
    q = "name contains 'ZiMiL — نسخة المشروع' and trashed = false"
    if folder_id:
        q = f"'{folder_id}' in parents and " + q
    url = "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(
        {"q": q, "fields": "files(id,name,createdTime)", "orderBy": "createdTime desc", "pageSize": 20}
    )
    try:
        listing = _api(token, "GET", url, timeout=30)
    except Exception:
        return
    for stale in (listing.get("files") or [])[keep:]:
        try:
            _api(token, "PATCH", f"https://www.googleapis.com/drive/v3/files/{stale['id']}",
                 data=json.dumps({"trashed": True}).encode("utf-8"), ctype="application/json", timeout=30)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Upload a fresh ZiMiL project backup zip to Google Drive.")
    ap.add_argument("--quiet", action="store_true", help="stay silent when Drive keys are not configured")
    args = ap.parse_args(argv)

    config.load_env()  # standalone script: .env keys are not in os.environ otherwise
    status = drive_status()
    if not status.get("configured"):
        if not args.quiet:
            print("[DRIVE] Google Drive مش مضبوط بعد — ضيف GOOGLE_DRIVE_CLIENT_ID/SECRET/REFRESH_TOKEN في .env (من dooz key أو تحرير .env على جهازك) عشان النسخ التلقائي يشتغل.")
        return 0

    root = Path(__file__).resolve().parent.parent
    stamp = datetime.date.today().isoformat()
    zip_path = config.get_backups_dir() / f"zimil-project-{stamp}.zip"
    try:
        count, size = _build_zip(root, zip_path)
        token = _drive_get_access_token(timeout=30)
        folder_id = str(config.get_google_drive_config().get("folder_id") or "")
        created = _upload(token, folder_id, f"{_NAME_PREFIX}{stamp}.zip", zip_path.read_bytes())
        _cleanup_old(token, folder_id)
        print(f"[DRIVE] ✅ اترفعت نسخة المشروع على Drive ({count} ملف، {size} بايت) — {created.get('name') or ''}")
        return 0
    except Exception as exc:  # never break `dooz update` because of the backup
        print(f"[DRIVE] ⚠️ النسخ الاحتياطي على Drive فشل: {type(exc).__name__}: {str(exc)[:160]}")
        return 0
    finally:
        try:
            zip_path.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
