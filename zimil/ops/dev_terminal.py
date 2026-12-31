"""Record 61 (owner): read-only developer terminal.

Structured, allowlisted answers only — fixed argv lists (never a
shell), capped output, short timeouts, and not a single write path.
The HQ panel offers the same chips; anything else is rejected with
the allowed list. This is inspection/reporting, not control: the
owner's standing rule (read-only + reports) is enforced by design,
not by a prompt.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent

_MAX_CHARS = 4000
_TIMEOUT = 10

# Fixed argv per alias — no shell anywhere, no user-supplied arguments.
_GIT_COMMANDS: dict[str, list[str]] = {
    "status": ["git", "status", "--short"],
    "log": ["git", "log", "--oneline", "-8"],
}

ALIASES = ("status", "log", "check", "disk", "version", "drive")
LABELS_AR = {
    "status": "حالة Git",
    "log": "آخر التعديلات",
    "check": "آخر فحص ذاتي",
    "disk": "مساحة الجهاز",
    "version": "الإصدار والبيئة",
    "drive": "حالة Drive",
}


def _run_git(argv: list[str]) -> str:
    try:
        proc = subprocess.run(
            argv, cwd=str(ROOT), capture_output=True, text=True,
            timeout=_TIMEOUT, shell=False,
        )
    except FileNotFoundError:
        return "git مش موجود على الجهاز ده."
    except subprocess.TimeoutExpired:
        return "الأمر أخد وقت أطول من اللازم — اتوقف بأمان."
    out = (proc.stdout or "").strip()
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()[:400]
        return out or f"رجع بكود {proc.returncode}: {err}"
    return out or "(فاضي)"


def _check_summary() -> str:
    from zimil.core.config import DATA_DIR

    report_path = DATA_DIR / "selfcheck_report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except Exception:
        return "لسه ما فيش تقرير فحص ذاتي — بيشتغل تلقائيًا عند كل تشغيل للسيرفر ورجوع الشبكة."
    lines = [f"آخر فحص: {report.get('at')} — {report.get('summary_ar') or ''}"]
    for row in report.get("results") or []:
        lines.append(f"[{row.get('level')}] {row.get('name_ar')}: {row.get('detail_ar')}")
    return "\n".join(lines)


def _disk_summary() -> str:
    usage = shutil.disk_usage(str(ROOT))
    total_mb = usage.total / (1024 * 1024)
    free_mb = usage.free / (1024 * 1024)
    used_pct = round(usage.used / usage.total * 100, 1) if usage.total else 0
    return (
        f"المساحة الكلية: {total_mb:.0f}MB | الفاضي: {free_mb:.0f}MB | "
        f"المستخدم: {used_pct}%\nالمشروع في: {ROOT}"
    )


def _version_summary() -> str:
    from zimil.core import config

    return (
        f"ZiMiL v{config.APP_VERSION} | Python {platform.python_version()} | "
        f"{sys.platform} | {platform.machine()}"
    )


def _drive_summary() -> str:
    from zimil.ops.backup import drive_status, project_backup_status, weekly_restore_test_state

    lines = [f"Drive مضبوط: {drive_status()}", str(project_backup_status().get("summary_ar") or "")]
    weekly = weekly_restore_test_state()
    lines.append(f"آخر اختبار استعادة أسبوعي: {weekly.get('summary_ar') if weekly else 'لسه ما اشتغلش'}")
    return "\n".join(x for x in lines if x)


def run_terminal_command(cmd: str) -> dict[str, Any]:
    """Run one allowlisted read-only command; ValueError for anything else."""
    key = (cmd or "").strip().lower()
    if key in _GIT_COMMANDS:
        output = _run_git(_GIT_COMMANDS[key])
    elif key == "check":
        output = _check_summary()
    elif key == "disk":
        output = _disk_summary()
    elif key == "version":
        output = _version_summary()
    elif key == "drive":
        output = _drive_summary()
    else:
        raise ValueError(
            "أمر غير معروف — المسموح بس: " + "، ".join(ALIASES) + " (طرفية للقراءة بس)."
        )
    return {
        "cmd": key,
        "label_ar": LABELS_AR.get(key, key),
        "output": output[:_MAX_CHARS],
        "aliases": list(ALIASES),
        "labels_ar": LABELS_AR,
    }
