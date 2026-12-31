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
import hashlib
import datetime
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import shutil
import subprocess
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zimil.core import config as config  # noqa: E402
from zimil.ops.backup import _drive_get_access_token, drive_status, project_fingerprint, record_project_backup  # noqa: E402

_SKIP_DIRS = {".git", "__pycache__", ".ruff_cache", "node_modules", ".venv", "venv",
              "data", "dist", "build", "out", "target", ".cache", ".pytest_cache"}
_SKIP_SUFFIXES = (".pyc", ".sqlite3", ".db", ".apk", ".jks", ".keystore", ".pem", ".key")
_NAME_PREFIX = "ZiMiL — نسخة المشروع الكاملة — "

# Record 60 (owner): every Drive project backup must be able to bring
# ZiMiL back on a brand-new phone / wiped Termux install by itself.
# The zip is a *snapshot* of files only (no data/, no .env), so the
# restore needs three baked-in helpers: an offline setup script that
# installs the runtime and unpacks the snapshot, a start script that
# boots the server (which auto-runs the self-check below), and a
# plain-language Arabic guide. The self-check itself ships in the
# snapshot as scripts/selfcheck.py, so a fresh install can verify
# itself end-to-end (Record 60: server-start + network self-checks).
RESTORE_DOC_NAME = "استعادة-زميل-على-تيرمكس-جديد.txt"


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
            if fn == ".env" or (fn.endswith(".env") and fn != ".env.example") or fn == "keystore.b64.txt":
                continue
            if Path(fn).suffix in _SKIP_SUFFIXES:
                continue
            files.append(rel / fn)
    return sorted(files)


def _setup_script() -> str:
    """One-command fresh-Termux bootstrap (Record 60, owner): installs
    the runtime, unpacks THIS backup next to the script when present,
    then installs the `dooz` launcher and starts the server."""
    return """#!/data/data/com.termux/files/usr/bin/bash
set -e
termux-setup-storage || true
pkg update -y || true
pkg install -y python nodejs git zip unzip ffmpeg || true
EXTRACT="$HOME"
if [ -f "$HOME/zimil-backup-restore.zip" ]; then EXTRACT="$HOME/zimil-project"; mkdir -p "$EXTRACT"; unzip -o "$HOME/zimil-backup-restore.zip" -d "$EXTRACT" >/dev/null 2>&1 || true;
elif [ -f "$HOME/storage/downloads/zimil-backup-restore.zip" ]; then EXTRACT="$HOME/zimil-project"; mkdir -p "$EXTRACT"; unzip -o "$HOME/storage/downloads/zimil-backup-restore.zip" -d "$EXTRACT" >/dev/null 2>&1 || true; fi
if [ ! -f "$EXTRACT/web_app.py" ]; then echo "⚠️ ملف zimil-backup-restore.zip مش موجود — نزّله من Google Drive وحطه في مساحة التخزين الداخلية الأول، بعدين شغّل السكربت ده تاني."; exit 1; fi
python3 -m pip install -q --upgrade pip || true
python3 -m pip install -q -r "$EXTRACT/requirements.txt" || true
cd "$EXTRACT"
mkdir -p data
chmod +x scripts/*.sh scripts/*.py 2>/dev/null || true
if [ ! -f ./dooz ]; then ln -sf "$(pwd)/scripts/dooz.sh" ./dooz || true; fi
if ! grep -q 'zimil-project/scripts' "$PREFIX/etc/bash.bashrc" 2>/dev/null; then echo 'export PATH="$HOME/zimil-project/scripts:$PATH"' >> "$PREFIX/etc/bash.bashrc" 2>/dev/null || true; fi
bash scripts/start.sh || true
echo "✅ تمت الاستعادة — افتح http://127.0.0.1:8080 وبعدين شغّل: python3 scripts/selfcheck.py"
"""


def _start_script() -> str:
    """Minimal boot that runs the self-check on every start (Record 60)."""
    return """#!/data/data/com.termux/files/usr/bin/bash
set -e
cd "$(dirname "$0")"
mkdir -p data
python3 scripts/selfcheck.py || true
HOST="${DOOZ_HOST:-127.0.0.1}"
PORT="${DOOZ_PORT:-8080}"
if [ -f .server.pid ] && kill -0 "$(cat .server.pid)" 2>/dev/null; then echo "السيرفر شغال أصلًا"; exit 0; fi
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true
nohup python3 web_app.py > data/server.log 2>&1 < /dev/null &
echo $! > .server.pid
sleep 2
curl -s --max-time 3 "http://${HOST}:${PORT}/health/mind" || true
echo "✅ ZiMiL شغال على http://${HOST}:${PORT}"
"""


def _restore_guide() -> str:
    return """استعادة زميل على تيرمكس جديد (Record 60)
==========================================

لو غيّرت موبايلك أو التيرمكس اتمسح، النسخة دي من Google Drive كفاية لوحدها ترجّع المشروع كله:

1) نزّل ملف «نسخة المشروع الكاملة» من Google Drive على الموبايل الجديد.
2) سمّيه zimil-backup-restore.zip وحطه في مساحة التخزين الداخلية (تنزيلات).
3) ثبّت Termux من F-Droid وافتحه وشغّل:
   pkg update -y && pkg install -y curl git zip unzip python nodejs ffmpeg
4) فك ضغط النسخة في مجلد جديد:
   termux-setup-storage
   mkdir -p ~/zimil-project && unzip -o ~/storage/downloads/zimil-backup-restore.zip -d ~/zimil-project
5) ادخل المجلد وثبّت المتطلبات وشغّل:
   cd ~/zimil-project && python3 -m pip install -r requirements.txt
   bash scripts/start.sh
6) تأكد إن كل حاجة شغالة:
   python3 scripts/selfcheck.py

ملاحظات:
- النسخة مافيهاش بيانات التشغيل (data/) ولا الأسرار (.env) عمدًا — دي بتتظبط تاني.
- لو عايز الأسرار من جديد: حطها في .env (شوف .env.example).
- الذاكرة القديمة (المحادثات والدروس) بتتصدر من الإعدادات أصلًا، ولو النسخة الاحتياطية للذاكرة موجودة على Drive تقدر ترجعها من زر الاستعادة من Drive.
- سكربت setup.sh جوه النسخة بيعمل الخطوات 3–5 تلقائيًا لو نزلت النسخة جنب مجلد البيت.
"""


def _fingerprint(root: Path, files: list[Path]) -> str:
    """Record 62: content fingerprint of the whole project snapshot
    (relative path + size + SHA-256 of every file). The nightly
    backup compares it with the last upload: unchanged = skip, so
    quiet days never pile up duplicate copies on Drive."""
    h = hashlib.sha256()
    for f in files:
        rel = f.relative_to(root).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        try:
            h.update(str(f.stat().st_size).encode("ascii"))
            with f.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
        except OSError:
            h.update(b"<unreadable>")
        h.update(b"\0")
    return h.hexdigest()


def _build_zip(root: Path, out: Path, files: list[Path] | None = None) -> tuple[int, int]:
    if files is None:
        files = _collect_files(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zimil-bootstrap/setup.sh", _setup_script())
        zf.writestr("zimil-bootstrap/start.sh", _start_script())
        zf.writestr(RESTORE_DOC_NAME, _restore_guide())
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
    ap.add_argument("--if-changed", action="store_true", help="skip the upload when the project fingerprint matches the last uploaded one (nightly smart backup)")
    args = ap.parse_args(argv)

    config.load_env()
    # Retire the legacy unencrypted archive path completely. The old opt-in
    # flag must never reactivate it; only a separately reviewed encrypted
    # implementation may replace this guard.
    if not args.quiet:
        print("[DRIVE] مسار النسخ الكامل القديم غير المشفر متوقف نهائياً. النسخة المشفرة لم تُنفّذ أو تُعتمد للتفعيل بعد.")
    return 2
    status = drive_status()
    if not status.get("configured"):
        if not args.quiet:
            print("[DRIVE] Google Drive مش مضبوط بعد — ضيف GOOGLE_DRIVE_CLIENT_ID/SECRET/REFRESH_TOKEN في .env (من dooz key أو تحرير .env على جهازك) عشان النسخ التلقائي يشتغل.")
        return 0

    root = Path(__file__).resolve().parent.parent
    stamp = datetime.date.today().isoformat()
    zip_path = config.get_backups_dir() / f"zimil-project-{stamp}.zip"
    try:
        files = _collect_files(root)
        fp = _fingerprint(root, files)
        if args.if_changed and fp and fp == project_fingerprint():
            record_project_backup(True, "", fingerprint=fp, result="skipped_unchanged")
            if not args.quiet:
                print("[DRIVE] النسخة الليلية: المشروع مفيش فيه تغيير من آخر نسخة على Drive — اتخطت (مفيش نسخة مكررة).")
            return 0
        count, size = _build_zip(root, zip_path, files)
        token = _drive_get_access_token(timeout=30)
        folder_id = str(config.get_google_drive_config().get("folder_id") or "")
        created = _upload(token, folder_id, f"{_NAME_PREFIX}{stamp}.zip", zip_path.read_bytes())
        _cleanup_old(token, folder_id)
        print(f"[DRIVE] ✅ اترفعت نسخة المشروع على Drive ({count} ملف، {size} بايت) — {created.get('name') or ''}")
        try:
            record_project_backup(True, str(created.get("name") or ""), fingerprint=fp)
        except Exception:
            pass
        return 0
    except Exception as exc:
        print(f"[DRIVE] ⚠️ النسخ الاحتياطي على Drive فشل: {type(exc).__name__}: {str(exc)[:160]}")
        try:
            record_project_backup(False, f"{type(exc).__name__}: {str(exc)[:160]}")
        except Exception:
            pass
        return 0
    finally:
        try:
            zip_path.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
