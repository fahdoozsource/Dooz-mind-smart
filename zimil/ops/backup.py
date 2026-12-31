"""Local JSON snapshot backups and optional Google Drive API v3 backup/restore."""

from __future__ import annotations

import io
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zimil.core import config
from zimil.memory.router_memory import MemoryStore, atomic_write_text

_BACKUP_FILENAME_RE = re.compile(r"^dooz-memory-[A-Za-z0-9_-]{4,64}\.json$")
_DRIVE_FILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_DRIVE_VERSION_RE = re.compile(r"^dooz-memory-(?:v(\d+)-)?(\d{8})-(\d{6})(?:-[A-Za-z0-9_-]+)?\.json$")
_DRIVE_META_NAME = "drive_meta.json"
HEALTH_MAX_AGE_SECONDS = 48 * 3600
_MAX_LOCAL_BACKUPS = 30


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def parse_drive_version(name: str) -> dict[str, Any]:
    """Record 36: parse the update number + date/time stamped into a Drive
    backup filename. Unversioned legacy names parse with version=None."""
    m = _DRIVE_VERSION_RE.match(str(name or ""))
    if not m:
        return {"version": None, "stamp": "", "date_text": "", "time_text": ""}
    ver, ymd, hms = m.group(1), m.group(2), m.group(3)
    return {
        "version": int(ver) if ver else None,
        "stamp": f"{ymd}-{hms}",
        "date_text": f"{ymd[0:4]}-{ymd[4:6]}-{ymd[6:8]}",
        "time_text": f"{hms[0:2]}:{hms[2:4]}:{hms[4:6]}",
    }


def format_drive_version_name(version: int, when: datetime | None = None) -> str:
    dt = when or datetime.now(timezone.utc)
    return f"dooz-memory-v{max(1, int(version)):03d}-{dt.strftime('%Y%m%d-%H%M%S')}.json"


def _drive_meta_path(backups_dir: Path | None = None) -> Path:
    return (backups_dir or config.get_backups_dir()) / _DRIVE_META_NAME


def read_drive_meta(backups_dir: Path | None = None) -> dict[str, Any]:
    try:
        raw = json.loads(_drive_meta_path(backups_dir).read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def record_drive_upload(info: dict[str, Any], backups_dir: Path | None = None) -> None:
    """Record 36: remember the last successful Drive upload (the health
    check reads this; failures to write meta never break an upload)."""
    try:
        parsed = parse_drive_version(str(info.get("name") or ""))
        meta = {
            "last_upload_at": float(info.get("uploaded_at") or time.time()),
            "last_name": str(info.get("name") or ""),
            "last_version": info.get("version", parsed.get("version")),
        }
        target_dir = backups_dir or config.get_backups_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(_drive_meta_path(backups_dir), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass


def next_drive_version(existing_names: Any, backups_dir: Path | None = None) -> int:
    """Record 36: the next update number = max seen on Drive/meta + 1."""
    top = 0
    for name in existing_names or []:
        v = parse_drive_version(str(name)).get("version")
        if isinstance(v, int) and v > top:
            top = v
    meta_v = read_drive_meta(backups_dir).get("last_version")
    if isinstance(meta_v, int) and meta_v > top:
        top = meta_v
    return top + 1


def drive_health_status(backups_dir: Path | None = None, now: float | None = None) -> dict[str, Any]:
    """Record 36: is the Drive sync still healthy (upload within 48h)?"""
    meta = read_drive_meta(backups_dir)
    last = meta.get("last_upload_at")
    last_ts = float(last) if isinstance(last, (int, float)) and last > 0 else None
    current = float(time.time() if now is None else now)
    age_hours = round((current - last_ts) / 3600.0, 1) if last_ts else None
    return {
        "last_upload_at": last_ts,
        "last_name": str(meta.get("last_name") or ""),
        "last_version": meta.get("last_version"),
        "age_hours": age_hours,
        "due": last_ts is None or (age_hours is not None and age_hours * 3600 >= HEALTH_MAX_AGE_SECONDS),
    }


def create_local_backup(memory: MemoryStore, backups_dir: Path | None = None) -> dict[str, Any]:
    """Save a timestamped JSON memory snapshot inside data/backups/."""
    target_dir = backups_dir or config.get_backups_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    payload = memory.export_memory()
    filename = f"dooz-memory-{_stamp()}-{secrets.token_hex(2)}.json"
    path = target_dir / filename
    raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path, raw)

    files = sorted(
        (p for p in target_dir.iterdir() if p.is_file() and _BACKUP_FILENAME_RE.match(p.name)),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in files[_MAX_LOCAL_BACKUPS:]:
        try:
            old.unlink()
        except OSError as exc:
            logging.getLogger(__name__).warning("النسخ الاحتياطي: تعذّر حذف نسخة قديمة (%s)", type(exc).__name__)

    return {
        "filename": filename,
        "size": path.stat().st_size,
        "created_at": path.stat().st_mtime,
        "verified_count": len(payload.get("verified") or []),
        "candidate_count": len(payload.get("candidates") or []),
    }


def list_local_backups(backups_dir: Path | None = None) -> list[dict[str, Any]]:
    """List local JSON memory snapshots newest-first."""
    target_dir = backups_dir or config.get_backups_dir()
    if not target_dir.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(target_dir.iterdir(), key=lambda f: f.stat().st_mtime if f.exists() else 0, reverse=True):
        if not p.is_file() or not _BACKUP_FILENAME_RE.match(p.name):
            continue
        verified_count = None
        candidate_count = None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                verified_count = len(data.get("verified") or [])
                candidate_count = len(data.get("candidates") or [])
        except (OSError, json.JSONDecodeError) as exc:
            logging.getLogger(__name__).warning("النسخ الاحتياطي: قراءة بيانات نسخة فشلت (%s)", type(exc).__name__)
        st = p.stat()
        out.append(
            {
                "filename": p.name,
                "size": st.st_size,
                "created_at": st.st_mtime,
                "verified_count": verified_count,
                "candidate_count": candidate_count,
            }
        )
    return out


def read_local_backup_bytes(filename: str, backups_dir: Path | None = None) -> bytes:
    """Safely read a validated local backup file (blocks path traversal)."""
    clean = (filename or "").strip()
    if not _BACKUP_FILENAME_RE.match(clean):
        raise ValueError("اسم ملف النسخة الاحتياطية غير صالح.")
    target_dir = (backups_dir or config.get_backups_dir()).resolve()
    target = (target_dir / clean).resolve()
    if target.parent != target_dir or not target.exists() or not target.is_file():
        raise FileNotFoundError("النسخة الاحتياطية غير موجودة.")
    return target.read_bytes()


def restore_local_backup(memory: MemoryStore, filename: str, backups_dir: Path | None = None) -> dict[str, Any]:
    """Restore a local snapshot strictly into the candidate review queue."""
    raw = read_local_backup_bytes(filename, backups_dir=backups_dir)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("ملف النسخة الاحتياطية تالف.") from exc
    result = memory.import_memory(payload, max_items=200)
    return {"filename": filename, **result}


def drive_status() -> dict[str, Any]:
    """Report Google Drive backup readiness without revealing secrets."""
    cfg = config.get_google_drive_config()
    has_refresh = bool(cfg["client_id"] and cfg["client_secret"] and cfg["refresh_token"])
    has_access = bool(cfg["access_token"])
    mode = "refresh_token" if has_refresh else ("access_token" if has_access else "none")
    return {
        "configured": has_refresh or has_access,
        "auth_mode": mode,
        "folder_id_set": bool(cfg["folder_id"]),
    }


def _drive_get_access_token(timeout: int = 15) -> str:
    cfg = config.get_google_drive_config()
    if cfg["client_id"] and cfg["client_secret"] and cfg["refresh_token"]:
        form = urllib.parse.urlencode(
            {
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "refresh_token": cfg["refresh_token"],
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            err_text = exc.read().decode("utf-8", errors="replace")[:240]
            raise RuntimeError(f"فشل تجديد توكن Google Drive: HTTP {exc.code} {err_text}") from exc
        token = str(data.get("access_token") or "").strip()
        if not token:
            raise RuntimeError("لم يُرجع Google OAuth رمز وصول صالحاً.")
        return token
    if cfg["access_token"]:
        return cfg["access_token"]
    raise ValueError(
        "Google Drive غير مضبوط بعد. أضف GOOGLE_DRIVE_REFRESH_TOKEN مع CLIENT_ID وCLIENT_SECRET (أو GOOGLE_DRIVE_ACCESS_TOKEN) في ملف .env."
    )


def drive_upload_backup(memory: MemoryStore, timeout: int = 25) -> dict[str, Any]:
    """Upload a JSON memory backup snapshot to Google Drive API v3."""
    token = _drive_get_access_token(timeout=timeout)
    cfg = config.get_google_drive_config()
    payload = memory.export_memory()
    existing_names: list[str] = []
    try:
        existing_names = [str(x.get("name") or "") for x in drive_list_backups(limit=50, timeout=timeout)]
    except Exception:
        existing_names = []
    version = next_drive_version(existing_names)
    filename = format_drive_version_name(version)
    content_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    meta: dict[str, Any] = {"name": filename, "mimeType": "application/json"}
    if cfg["folder_id"]:
        meta["parents"] = [cfg["folder_id"]]

    boundary = f"dooz_{secrets.token_hex(12)}"
    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta, ensure_ascii=False)}\r\n"
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime,size",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            created = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")[:240]
        raise RuntimeError(f"فشل رفع النسخة إلى Google Drive: HTTP {exc.code} {err_text}") from exc
    result = {
        "ok": True,
        "file_id": created.get("id") or "",
        "name": created.get("name") or filename,
        "version": version,
        "modified_time": created.get("modifiedTime") or "",
        "size": int(created.get("size") or len(content_bytes)),
        "verified_count": len(payload.get("verified") or []),
        "candidate_count": len(payload.get("candidates") or []),
        "uploaded_at": time.time(),
    }
    record_drive_upload(result)
    return result


def drive_list_backups(limit: int = 15, timeout: int = 20) -> list[dict[str, Any]]:
    """List recent Dooz memory backups stored on Google Drive."""
    token = _drive_get_access_token(timeout=timeout)
    cfg = config.get_google_drive_config()
    clauses = ["name contains 'dooz-memory-'", "mimeType = 'application/json'", "trashed = false"]
    if cfg["folder_id"]:
        safe_folder = cfg["folder_id"].replace("'", "")
        clauses.append(f"'{safe_folder}' in parents")
    params = urllib.parse.urlencode(
        {
            "q": " and ".join(clauses),
            "pageSize": str(max(1, min(50, int(limit)))),
            "orderBy": "modifiedTime desc",
            "fields": "files(id,name,modifiedTime,size)",
        }
    )
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files?{params}",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")[:240]
        raise RuntimeError(f"فشل قراءة نسخ Google Drive: HTTP {exc.code} {err_text}") from exc
    out: list[dict[str, Any]] = []
    for idx, f in enumerate(data.get("files") or []):
        parsed = parse_drive_version(str(f.get("name") or ""))
        out.append(
            {
                "id": f.get("id") or "",
                "name": f.get("name") or "",
                "version": parsed.get("version"),
                "date_text": parsed.get("date_text") or "",
                "time_text": parsed.get("time_text") or "",
                "is_latest": idx == 0,
                "modified_time": f.get("modifiedTime") or "",
                "size": int(f.get("size") or 0),
            }
        )
    return out


def _drive_download_payload(file_id: str, timeout: int = 25) -> tuple[str, Any]:
    """Record 35: shared Drive download+parse for restore/replace paths."""
    clean_id = (file_id or "").strip()
    if not _DRIVE_FILE_ID_RE.match(clean_id):
        raise ValueError("معرّف ملف Google Drive غير صالح.")
    token = _drive_get_access_token(timeout=timeout)
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files/{urllib.parse.quote(clean_id, safe='')}?alt=media",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")[:240]
        raise RuntimeError(f"فشل تحميل النسخة من Google Drive: HTTP {exc.code} {err_text}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("ملف النسخة الاحتياطية على Google Drive ليس JSON صالحاً.") from exc
    return clean_id, payload


def drive_restore_backup(memory: MemoryStore, file_id: str, timeout: int = 25) -> dict[str, Any]:
    """Download a backup JSON from Google Drive and import strictly into candidate queue."""
    clean_id, payload = _drive_download_payload(file_id, timeout=timeout)
    result = memory.import_memory(payload, max_items=200)
    return {"file_id": clean_id, **result}


def drive_replace_latest(memory: MemoryStore, timeout: int = 30) -> dict[str, Any]:
    """Record 35 (owner two-button rule): pull the NEWEST Drive backup and
    FULLY replace ZiMiL's memory with it (old<->new both ways). A local
    safety snapshot of the current copy is taken first so the owner can
    always roll back. Owner-only is enforced by the route."""
    items = drive_list_backups(limit=1, timeout=timeout)
    if not items:
        raise ValueError("مفيش أي نسخة على Drive لسه — ارفع نسخة السيرفر الحالي الأول.")
    latest = items[0]
    safety = create_local_backup(memory)
    clean_id, payload = _drive_download_payload(str(latest.get("id") or ""), timeout=timeout)
    counts = memory.replace_memory(payload)
    return {
        "ok": True,
        "file_id": clean_id,
        "name": latest.get("name") or "",
        "modified_time": latest.get("modified_time") or "",
        "safety_file": safety.get("filename") or "",
        "replaced": counts,
    }


def drive_replace_version(memory: MemoryStore, file_id: str, timeout: int = 30) -> dict[str, Any]:
    """Record 36 (owner Drive versions): FULLY replace memory with one
    specific numbered Drive version. Memory lives server-side, so a pull
    from any device changes the server copy — safety therefore comes
    first: a local snapshot always, plus (when the chosen version is NOT
    the newest) the current server copy is uploaded to Drive as a brand
    new numbered version before replacing, so the owner can test an old
    copy and roll straight back to the newest afterwards."""
    clean = (file_id or "").strip()
    if not _DRIVE_FILE_ID_RE.match(clean):
        raise ValueError("معرّف نسخة Drive غير صالح.")
    items = drive_list_backups(limit=50, timeout=timeout)
    chosen = next((x for x in items if str(x.get("id") or "") == clean), None)
    if chosen is None:
        raise ValueError("النسخة المطلوبة مش موجودة في قائمة Drive الحالية — حدّث القائمة وجرّب تاني.")
    newest_id = str((items[0] if items else {}).get("id") or "")
    parsed = parse_drive_version(str(chosen.get("name") or ""))
    safety = create_local_backup(memory)
    safety_upload: dict[str, Any] = {}
    if clean != newest_id:
        try:
            safety_upload = drive_upload_backup(memory, timeout=timeout)
        except Exception:
            safety_upload = {}
    _cid, payload = _drive_download_payload(clean, timeout=timeout)
    counts = memory.replace_memory(payload)
    return {
        "ok": True,
        "file_id": clean,
        "name": chosen.get("name") or "",
        "version": parsed.get("version"),
        "modified_time": chosen.get("modified_time") or "",
        "safety_file": safety.get("filename") or "",
        "safety_upload_name": safety_upload.get("name") or "",
        "safety_upload_version": safety_upload.get("version"),
        "replaced": counts,
    }


_BRANCH_ID_RE = re.compile(r"^branch-\d{8}-\d{6}-[a-f0-9]{6}$")


def memory_branches_dir(base_dir: Path | None = None) -> Path:
    root = Path(base_dir).resolve() if base_dir is not None else config.DATA_DIR
    return root / "memory_branches"


def branch_dir_path(branch_id: str, base_dir: Path | None = None) -> Path:
    clean = str(branch_id or "").strip()
    if not _BRANCH_ID_RE.match(clean):
        raise ValueError("معرّف فرع الذاكرة غير صالح.")
    target = (memory_branches_dir(base_dir) / clean).resolve()
    if target.parent != memory_branches_dir(base_dir).resolve():
        raise ValueError("معرّف فرع الذاكرة غير صالح.")
    return target


def create_memory_branch(
    payload: Any,
    *,
    name: str = "",
    file_id: str = "",
    version: Any = None,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Materialise a downloaded Drive payload into an isolated branch store."""
    branch_id = f"branch-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    bdir = memory_branches_dir(base_dir) / branch_id
    bdir.mkdir(parents=True, exist_ok=True)
    db_path = bdir / "memory.sqlite3"
    store = MemoryStore(db_path=db_path, md_log_path=bdir / "decisions_log.md")
    counts = store.replace_memory(payload)
    meta = {
        "branch_id": branch_id,
        "name": str(name or "")[:160],
        "file_id": str(file_id or "")[:128],
        "version": version,
        "created_at": time.time(),
        "counts": counts,
    }
    atomic_write_text(bdir / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return {"ok": True, "branch_id": branch_id, "db_path": str(db_path), "dir": str(bdir), "meta": meta, "counts": counts}


def list_memory_branches(base_dir: Path | None = None) -> list[dict[str, Any]]:
    root = memory_branches_dir(base_dir)
    out: list[dict[str, Any]] = []
    if not root.exists():
        return out
    for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
        if not d.is_dir() or not _BRANCH_ID_RE.match(d.name):
            continue
        meta: dict[str, Any] = {}
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        except Exception:
            meta = {}
        out.append({"branch_id": d.name, "dir": str(d), "db_path": str(d / "memory.sqlite3"), **(meta if isinstance(meta, dict) else {})})
    return out


def delete_memory_branch(branch_id: str, base_dir: Path | None = None) -> bool:
    """Permanently erase a branch (files + meta) — as if it never existed."""
    import shutil

    target = branch_dir_path(branch_id, base_dir)
    if not target.exists():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return not target.exists()


def drive_open_branch(file_id: str, timeout: int = 30, base_dir: Path | None = None) -> dict[str, Any]:
    """Record 38: download one Drive version into an ISOLATED branch store.
    The live server memory is not modified in any way."""
    clean = (file_id or "").strip()
    if not _DRIVE_FILE_ID_RE.match(clean):
        raise ValueError("معرّف نسخة Drive غير صالح.")
    items = drive_list_backups(limit=50, timeout=timeout)
    chosen = next((x for x in items if str(x.get("id") or "") == clean), None)
    if chosen is None:
        raise ValueError("النسخة المطلوبة مش موجودة في قائمة Drive الحالية — حدّث القائمة وجرّب تاني.")
    _cid, payload = _drive_download_payload(clean, timeout=timeout)
    created = create_memory_branch(
        payload,
        name=str(chosen.get("name") or ""),
        file_id=clean,
        version=chosen.get("version"),
        base_dir=base_dir,
    )
    return {**created, "name": created["meta"]["name"], "version": created["meta"]["version"]}


_ZIP_BACKUP_NAME_MARKER = "نسخة المشروع الكاملة"


def drive_project_restore_test(timeout: int = 60) -> dict[str, Any]:
    """Record 60 (owner): prove the newest Drive PROJECT backup can
    actually be restored — downloads it, parses the zip, CRC-checks
    every entry and confirms the bootstrap (setup/start/restore
    guide) and web_app.py are inside. Read-only: nothing is applied
    to the running server, so it is safe to run any time."""
    token = _drive_get_access_token(timeout=timeout)
    cfg = config.get_google_drive_config()
    clauses = [f"name contains '{_ZIP_BACKUP_NAME_MARKER}'", "trashed = false"]
    if cfg.get("folder_id"):
        clauses.append(f"'{str(cfg['folder_id']).replace(chr(39), '')}' in parents")
    params = urllib.parse.urlencode(
        {
            "q": " and ".join(clauses),
            "pageSize": "1",
            "orderBy": "modifiedTime desc",
            "fields": "files(id,name,modifiedTime,size)",
        }
    )
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files?{params}",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        listing = json.loads(resp.read().decode("utf-8", errors="replace"))
    files = listing.get("files") or []
    if not files:
        raise ValueError("مفيش أي نسخة مشروع كاملة على Drive لسه — ارفع واحدة الأول من «نسخ احتياطي كامل».")
    newest = files[0]
    file_id = str(newest.get("id") or "")
    if not _DRIVE_FILE_ID_RE.match(file_id):
        raise ValueError("معرّف ملف النسخة على Drive غير صالح.")
    dl = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files/{urllib.parse.quote(file_id, safe='')}?alt=media",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(dl, timeout=timeout) as resp:
        raw = resp.read(80 * 1024 * 1024)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
        bad = zf.testzip()
    required = {
        "web_app.py": "كود السيرفر الأساسي",
        "zimil-bootstrap/setup.sh": "سكربت الإعداد على تيرمكس جديد",
        "zimil-bootstrap/start.sh": "سكربت التشغيل",
        "requirements.txt": "قائمة المتطلبات",
    }
    missing = [label for entry, label in required.items() if entry not in names]
    has_guide = any(n.startswith("استعادة-زميل") for n in names)
    if has_guide:
        pass
    else:
        missing.append("دليل الاستعادة المكتوب")
    ok = bad is None and not missing
    return {
        "ok": ok,
        "file_name": str(newest.get("name") or ""),
        "modified_time": str(newest.get("modified_time") or newest.get("modifiedTime") or ""),
        "size_mb": round(len(raw) / (1024 * 1024), 2),
        "entries": len(names),
        "crc_bad_entry": bad,
        "missing": missing,
        "summary_ar": (
            "✅ الاختبار نجح — النسخة على Drive سليمة وقابلة للاستعادة على تيرمكس جديد."
            if ok
            else f"❌ الاختبار فشل — تالف: {bad or '—'} | ناقص: {'، '.join(missing) or '—'}"
        ),
    }


# ---------------------------------------------------------------------------
# Record 61 (owner suggestions): project-backup freshness, the weekly
# automatic Drive restore test, and the 7-day staleness alert. The
# project-zip upload (scripts/drive_backup.py) records its outcome
# here; the HQ "شامل" section reads it; a maintenance thread calls
# maybe_weekly_restore_test() + check_drive_backup_staleness().
# ---------------------------------------------------------------------------

_PROJECT_META_NAME = "drive_project_meta.json"
_WEEKLY_TEST_NAME = "drive_weekly_test.json"
_DRIVE_ALERT_NAME = "drive_alert_state.json"
_PROJECT_STALE_DAYS = 7.0
_WEEKLY_TEST_SECONDS = 7 * 86400


def _read_json_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json_file(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _project_meta_path(backups_dir: Path | None = None) -> Path:
    return (backups_dir or config.get_backups_dir()) / _PROJECT_META_NAME


def record_project_backup(
    ok: bool,
    detail: str = "",
    backups_dir: Path | None = None,
    fingerprint: str | None = None,
    result: str = "uploaded",
) -> dict[str, Any]:
    """Record the outcome of the latest full-project Drive upload.

    Record 62 (owner): the nightly backup is SMART — when the
    project fingerprint is unchanged since the last upload, the
    upload is skipped (result="skipped_unchanged") and the original
    upload time/name are preserved, so freshness stays honest: a
    skipped check means the Drive copy IS the current project.
    """
    path = _project_meta_path(backups_dir)
    prev = _read_json_file(path)
    now = time.time()
    rec: dict[str, Any] = {
        "at": float(prev.get("at") or now) if result == "skipped_unchanged" else now,
        "ok": bool(ok),
        "detail_ar": str(detail)[:200] or str(prev.get("detail_ar") or ""),
        "last_checked_at": now,
        "result": result,
    }
    fp = fingerprint if fingerprint is not None else str(prev.get("fingerprint") or "")
    if fp:
        rec["fingerprint"] = fp
    _write_json_file(path, rec)
    return rec


def project_fingerprint(backups_dir: Path | None = None) -> str:
    """Fingerprint stored with the last successful project upload."""
    return str(_read_json_file(_project_meta_path(backups_dir)).get("fingerprint") or "")


def project_backup_status(backups_dir: Path | None = None) -> dict[str, Any]:
    """Freshness of the newest full-project Drive backup (Record 61):
    stale when the last upload failed, never ran, or is >7 days old."""
    rec = _read_json_file(_project_meta_path(backups_dir))
    at = float(rec.get("at") or 0) if rec else 0.0
    age_days = round((time.time() - at) / 86400.0, 1) if at else None
    unchanged = bool(rec and rec.get("ok") and rec.get("result") == "skipped_unchanged")
    stale = bool((not rec) or (not rec.get("ok"))) or (
        not unchanged and age_days is not None and age_days > _PROJECT_STALE_DAYS
    )
    if not rec:
        summary = "لسه ما اترفعتش نسخة مشروع كاملة على Drive — ارفع واحدة من زر «نسخ احتياطي دلوقتي»."
    elif not rec.get("ok"):
        summary = f"آخر محاولة رفع نسخة مشروع فشلت: {rec.get('detail_ar') or '؟'}"
    elif unchanged:
        summary = "النسخة اللي على Drive هي أحدث نسخة من المشروع — الفحص الليلي لقاها من غير تغيير فاتخطّى الرفع (مفيش نسخة مكررة)."
    elif stale:
        summary = f"نسخة المشروع الأخيرة على Drive من {age_days} يوم — عدّى أسبوع، جدّدها."
    else:
        summary = f"نسخة المشروع على Drive حديثة (من {age_days} يوم)."
    return {"last": rec or None, "age_days": age_days, "stale": stale, "summary_ar": summary}


def _weekly_test_path(backups_dir: Path | None = None) -> Path:
    return (backups_dir or config.get_backups_dir()) / _WEEKLY_TEST_NAME


def weekly_restore_test_state(backups_dir: Path | None = None) -> dict[str, Any] | None:
    rec = _read_json_file(_weekly_test_path(backups_dir))
    return rec or None


def maybe_weekly_restore_test(backups_dir: Path | None = None) -> dict[str, Any]:
    """Once a week (Record 61 suggestion 5): prove the newest Drive
    project backup still restores; alert the owner only on failure."""
    state = weekly_restore_test_state(backups_dir)
    now = time.time()
    if state and float(state.get("at") or 0) and (now - float(state["at"])) < _WEEKLY_TEST_SECONDS:
        return {"skipped": True, "state": state}
    if not drive_status().get("configured"):
        return {"skipped": True, "reason_ar": "Google Drive مش مضبوط — الاختبار الأسبوعي متوقف."}
    result: dict[str, Any] = {"at": now, "ok": False, "summary_ar": "", "file_name": ""}
    try:
        res = drive_project_restore_test(timeout=60)
        result["ok"] = bool(res.get("ok"))
        result["summary_ar"] = str(res.get("summary_ar") or "")
        result["file_name"] = str(res.get("file_name") or "")
    except Exception as exc:
        result["summary_ar"] = f"فشل الاختبار: {type(exc).__name__}: {str(exc)[:160]}"
    _write_json_file(_weekly_test_path(backups_dir), result)
    if not result["ok"]:
        try:
            from zimil.ops.usage_watch import record_event

            record_event("owner", "", kind="drive_restore_test",
                         detail_ar=f"اختبار الاستعادة الأسبوعي من Drive فشل: {result['summary_ar'][:180]}")
        except Exception:
            pass
    return result


def check_drive_backup_staleness(backups_dir: Path | None = None) -> dict[str, Any]:
    """Record 61 suggestion 2: alert the owner (once per day) when the
    newest full-project Drive backup is missing/failed/older than a
    week — so there is never a silent gap if the phone is lost."""
    st = project_backup_status(backups_dir)
    if not st["stale"]:
        return st
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    alert_path = (backups_dir or config.get_backups_dir()) / _DRIVE_ALERT_NAME
    alert = _read_json_file(alert_path)
    if alert.get("last_stale_day") != today:
        _write_json_file(alert_path, {"last_stale_day": today})
        try:
            from zimil.ops.usage_watch import record_event

            record_event("owner", "", kind="drive_stale", detail_ar=str(st["summary_ar"]))
        except Exception:
            pass
        st["alerted_now"] = True
    return st


_NIGHTLY_STATE_NAME = "drive_nightly_state.json"


def maybe_nightly_project_backup(backups_dir: Path | None = None) -> dict[str, Any]:
    """Record 62 (owner): the before-bed nightly project backup.

    Runs once a day around 03:00 local time when the server is up.
    Smart-skip: drive_backup.main(--if-changed) hashes the project
    and uploads ONLY when something actually changed since the last
    upload — no duplicate copies on quiet days, and the usual
    keep-newest-3 cleanup still applies to real uploads.
    """
    import time as _time62

    lt = _time62.localtime()
    if lt.tm_hour != 3:
        return {"skipped": True, "reason_ar": "مش وقت النسخة الليلية (03:00)."}
    state_path = (backups_dir or config.get_backups_dir()) / _NIGHTLY_STATE_NAME
    state = _read_json_file(state_path)
    today = _time62.strftime("%Y-%m-%d", lt)
    if state.get("last_day") == today:
        return {"skipped": True, "reason_ar": "النسخة الليلية اشتغلت النهاردة خلاص."}
    _write_json_file(state_path, {"last_day": today, "at": time.time()})
    try:
        from scripts.drive_backup import main as _db_main62

        rc = _db_main62(["--quiet", "--if-changed"])
        return {"ran": True, "rc": rc}
    except Exception as exc:
        return {"ran": True, "ok": False, "error_ar": f"{type(exc).__name__}: {str(exc)[:160]}"}
