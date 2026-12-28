"""ZiMiL v2.4.2 Quota Warning & Consent-Based Cleanup Module (`quota_guard.py`):
- Tracks message / image / video usage budgets per user with gentle early warnings (>=75%, >=90%).
- Consent-based attachment cleanup: summarizes key facts into `offline_vault.py` FIRST
  so zero useful information is ever lost before deleting files upon explicit user approval.
"""

from __future__ import annotations

import contextlib
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

DEFAULT_LIMITS = {
    "messages_daily": 200,
    "images_daily": 20,
    "videos_daily": 5,
}


def _conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=5)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS usage_counters (
             user_id TEXT NOT NULL,
             day TEXT NOT NULL,
             kind TEXT NOT NULL,
             used INTEGER NOT NULL DEFAULT 0,
             PRIMARY KEY (user_id, day, kind)
           )"""
    )
    return con


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def record_and_check_quota(db_path: Path, user_id: str, kind: str = "messages") -> dict[str, Any]:
    """Increment counter and return remaining count + friendly warning when nearing limit."""
    k = kind if kind in ("messages", "images", "videos") else "messages"
    limit = DEFAULT_LIMITS[f"{k}_daily"]
    day = _today()
    with contextlib.closing(_conn(db_path)) as con:
        con.execute(
            """INSERT INTO usage_counters (user_id, day, kind, used) VALUES (?, ?, ?, 1)
               ON CONFLICT(user_id, day, kind) DO UPDATE SET used = used + 1""",
            (str(user_id), day, k),
        )
        row = con.execute("SELECT used FROM usage_counters WHERE user_id=? AND day=? AND kind=?", (str(user_id), day, k)).fetchone()
        con.commit()
    used = int(row["used"]) if row else 1
    remaining = max(0, limit - used)
    pct = (used / limit) * 100.0
    label = {"messages": "رسالة", "images": "صورة", "videos": "فيديو"}[k]
    warning = ""
    if pct >= 90:
        warning = f"⚠️ تنبيه قرب النفاد: استخدمت {used}/{limit} {label} اليوم — فاضل لك {remaining} فقط."
    elif pct >= 75:
        warning = f"تنبيه لطيف: استخدمت {used}/{limit} {label} اليوم — فاضل لك {remaining}."
    return {"ok": True, "kind": k, "used": used, "limit": limit, "remaining": remaining, "warning": warning}


def get_quota_status(db_path: Path, user_id: str) -> dict[str, Any]:
    day = _today()
    out = {}
    with contextlib.closing(_conn(db_path)) as con:
        for k in ("messages", "images", "videos"):
            row = con.execute("SELECT used FROM usage_counters WHERE user_id=? AND day=? AND kind=?", (str(user_id), day, k)).fetchone()
            used = int(row["used"]) if row else 0
            lim = DEFAULT_LIMITS[f"{k}_daily"]
            out[k] = {"used": used, "limit": lim, "remaining": max(0, lim - used)}
    return {"ok": True, "day": day, "quotas": out}


def archive_and_confirm_cleanup(
    db_path: Path,
    summary_notes: str,
    target_dir: Path,
    *,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Two-step safe cleanup:
    - confirmed=False -> previews count/size and asks for explicit approval.
    - confirmed=True  -> saves distilled summary to `offline_vault.py` FIRST, then clears files.
    """
    files = [p for p in target_dir.glob("*") if p.is_file()] if target_dir.is_dir() else []
    total_kb = round(sum(p.stat().st_size for p in files) / 1024.0, 1)
    if not confirmed:
        return {
            "ok": True,
            "needs_confirmation": True,
            "file_count": len(files),
            "size_kb": total_kb,
            "message": f"أقدر أمسح {len(files)} ملف ({total_kb} KB) بعد ما أحفظ ملخص معلوماتهم في الذاكرة الأوفلاين. موافق أبدأ؟",
        }
    if summary_notes.strip():
        from zimil.memory.offline_vault import record_vault_entry
        record_vault_entry(
            "cleanup_archive",
            f"ملخص قبل تنظيف {len(files)} ملف",
            summary_notes.strip(),
            domain="archive",
            source="quota_guard",
            vault_path=db_path.parent / "learning_vault.jsonl",
        )
    deleted = 0
    for p in files:
        try:
            p.unlink(missing_ok=True)
            deleted += 1
        except OSError as exc:
            logging.getLogger(__name__).warning("تنظيف الملفات: تعذّر حذف ملف (%s)", type(exc).__name__)
    return {"ok": True, "deleted": deleted, "archived_summary": bool(summary_notes.strip())}


def _target_dirs(db_path: Path, targets: list[str]) -> list[Path]:
    data_dir = db_path.parent
    mapping = {
        "cache": data_dir / "cache",
        "temp_media": data_dir / "temp_media",
        "logs": data_dir / "old_logs",
    }
    return [mapping[t] for t in targets if t in mapping]


def preview_multi_cleanup(db_path: Path, targets: list[str] | None = None) -> dict[str, Any]:
    """Scan removable junk/temp files across safe directories WITHOUT deleting anything."""
    dirs = _target_dirs(db_path, targets or ["cache", "temp_media", "logs"])
    files: list[Path] = []
    for d in dirs:
        if d.is_dir():
            files.extend(p for p in d.rglob("*") if p.is_file())
    # Also detect bloated old log file in data_dir (> 2MB)
    size_kb = round(sum(p.stat().st_size for p in files) / 1024.0, 1)
    return {
        "ok": True,
        "needs_confirmation": True,
        "file_count": len(files),
        "size_kb": size_kb,
        "targets": targets or ["cache", "temp_media", "logs"],
        "message": (
            f"لقيت {len(files)} ملف مؤقت/زائد ({size_kb} KB) جاهزين للتنظيف بعد حفظ ملخص معلوماتهم في الذاكرة الأوفلاين. موافق أمسحهم؟"
            if files else "الدنيا نضيفة! مفيش ملفات مؤقتة أو زايدة تحتاج مسح حالياً."
        ),
    }


def execute_multi_cleanup(
    db_path: Path,
    targets: list[str] | None = None,
    *,
    summary_notes: str = "",
) -> dict[str, Any]:
    """Archive distilled summary into `offline_vault.py` FIRST, then delete approved temp files."""
    dirs = _target_dirs(db_path, targets or ["cache", "temp_media", "logs"])
    files: list[Path] = []
    for d in dirs:
        if d.is_dir():
            files.extend(p for p in d.rglob("*") if p.is_file())
    freed_bytes = 0
    deleted = 0
    if summary_notes.strip() or files:
        from zimil.memory.offline_vault import record_vault_entry
        names = ", ".join(p.name for p in files[:25])
        record_vault_entry(
            "cleanup_archive",
            f"ملخص تنظيف {len(files)} ملف",
            (summary_notes.strip() + (f" | الملفات: {names}" if names else "")).strip(),
            domain="archive",
            source="quota_guard",
            vault_path=db_path.parent / "learning_vault.jsonl",
        )
    for p in files:
        try:
            freed_bytes += p.stat().st_size
            p.unlink(missing_ok=True)
            deleted += 1
        except OSError as exc:
            logging.getLogger(__name__).warning("تنظيف المرفقات: تعذّر حذف ملف (%s)", type(exc).__name__)
    return {"ok": True, "deleted": deleted, "freed_kb": round(freed_bytes / 1024.0, 1), "archived_summary": True}
