"""Record 43 (owner strict rule): after EVERY update/edit, ZiMiL verifies
the full project backup really landed. If it did not, he must (1) know
the exact reason, (2) fix it himself when he can, (3) tell the owner the
reason + how it was solved (normal notification, and a voice note like
the agreed urgent pattern), and (4) prevent recurrence — a recurring
watch every 6 hours plus a manual «تحقق من النسخ» endpoint, so an update
never passes silently without a backup.

Checks: a fresh LOCAL snapshot exists (data/backups) and the Drive upload
is not stale (>48h, the existing drive-health rule). Fixes attempted:
create the local snapshot / upload to Drive now. Anything that cannot be
fixed automatically (e.g. Drive not authorized on this device) is
reported with its real reason instead of being hidden.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

from zimil.ops.backup import (
    create_local_backup,
    drive_health_status,
    drive_upload_backup,
    list_local_backups,
)

_LOCAL_STALE_SECONDS = 7 * 24 * 3600
_REPORT_MIN_INTERVAL_SECONDS = 24 * 3600
_STATE: dict[str, Any] = {"key": "", "at": 0.0}


def diagnose(*, backups_dir: Path | None = None, now: float | None = None) -> dict[str, Any]:
    """Inspect backup state WITHOUT changing anything. Returns the honest
    problem list with Arabic reasons (owner language, no jargon hiding)."""
    current = float(time.time() if now is None else now)
    problems: list[dict[str, Any]] = []

    locals_list = list_local_backups(backups_dir)
    newest_local = float(locals_list[0]["created_at"]) if locals_list else None
    local_age_days = round((current - newest_local) / 86400.0, 1) if newest_local else None
    if not locals_list:
        problems.append({
            "code": "no_local_backup",
            "reason_ar": "مفيش أي نسخة احتياطية محلية محفوظة على الجهاز (المجلد فاضي أو النسخ ما اتعملتش أصلاً).",
        })
    elif newest_local is not None and (current - newest_local) >= _LOCAL_STALE_SECONDS:
        problems.append({
            "code": "local_backup_stale",
            "reason_ar": f"آخر نسخة محلية من {local_age_days} أيام — أقدم من حد الأمان (7 أيام).",
        })

    legacy_drive_enabled = os.environ.get("DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP", "").strip() == "1"
    if legacy_drive_enabled:
        health = drive_health_status(backups_dir, now=current)
        if health.get("due"):
            if health.get("last_upload_at") is None:
                problems.append({
                    "code": "no_drive_upload",
                    "reason_ar": "مفيش أي رفع على Google Drive مسجل من الجهاز ده قبل كده — يا إما Drive مش مضبوط/مش مصرح بيه، يا إما النسخ ما بدأتش خالص.",
                })
            else:
                problems.append({
                    "code": "drive_upload_stale",
                    "reason_ar": f"آخر رفع على Drive من {health.get('age_hours')} ساعة — عدّى حد الـ48 ساعة.",
                })
    else:
        health = {
            "configured": False,
            "disabled": True,
            "due": False,
            "summary_ar": "رفع واستعادة Drive القديمة غير المشفّرة متوقفة افتراضياً.",
        }

    return {
        "ok": not problems,
        "problems": problems,
        "local_count": len(locals_list),
        "newest_local_at": newest_local,
        "local_age_days": local_age_days,
        "drive": health,
    }


def attempt_fixes(memory: Any, *, backups_dir: Path | None = None) -> list[dict[str, Any]]:
    """Try to repair what diagnose() found: fresh local snapshot first,
    then a Drive upload. Every attempt reports honestly (done / failed +
    the real error)."""
    fixes: list[dict[str, Any]] = []
    if memory is None:
        return [{"action": "skip", "ok": False, "detail_ar": "مفيش ذاكرة متاحة للإصلاح التلقائي دلوقتي."}]

    try:
        made = create_local_backup(memory, backups_dir)
        fixes.append({
            "action": "local_backup", "ok": True,
            "detail_ar": f"عملت نسخة محلية جديدة: {made.get('filename')} ({made.get('verified_count')} درس موثق).",
        })
    except Exception as exc:
        fixes.append({
            "action": "local_backup", "ok": False,
            "detail_ar": f"النسخة المحلية فشلت: {exc.__class__.__name__} — {str(exc)[:160]}",
        })

    if os.environ.get("DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP", "").strip() == "1":
        try:
            up = drive_upload_backup(memory)
            fixes.append({
                "action": "drive_upload", "ok": bool(up.get("ok")),
                "detail_ar": f"رفعت نسخة على Drive: {up.get('name')} (نسخة رقم {up.get('version')})." if up.get("ok")
                              else "رفع Drive رجع بنتيجة غير ناجحة.",
            })
        except Exception as exc:
            fixes.append({
                "action": "drive_upload", "ok": False,
                "detail_ar": f"رفع Drive فشل بسبب: {str(exc)[:200]}",
            })
    return fixes


def _backup_codes(*, backups_dir: Path | None = None) -> list[str]:
    return [str(p.get("code")) for p in diagnose(backups_dir=backups_dir)["problems"]]


def _ledger_revisit(backups_dir: Path | None = None) -> dict[str, Any] | None:
    """Record 44: before anything else, RE-CHECK every backup problem we
    solved before (by name, from the solved ledger) — a «solved» backup
    fault that came back after a few tasks is flagged as a recurrence
    with its old cause+fix at hand, never forgotten."""
    try:
        from zimil.ops.solved_ledger import revisit_all

        return revisit_all({"backup": lambda: _backup_codes(backups_dir=backups_dir)})
    except Exception:
        return None


def _ledger_record_solved(problems: list[dict[str, Any]], fixes: list[dict[str, Any]]) -> None:
    """Remember each fixed backup fault BY NAME with cause+fix so every
    later check revisits it (Record 44 solved-problems rule)."""
    try:
        from zimil.ops.solved_ledger import record_solved

        fix_summary = "؛ ".join(str(f.get("detail_ar") or "") for f in fixes if f.get("ok")) or "أُعيد الفحص والإصلاح التلقائي."
        for p in problems:
            code = str(p.get("code") or "")
            if not code:
                continue
            record_solved(
                f"backup:{code}",
                kind="problem",
                cause_ar=str(p.get("reason_ar") or ""),
                fix_ar=fix_summary,
                check_id="backup",
                problem_codes=[code],
                location="zimil/ops/backup_watch.py (فحص النسخ الاحتياطي)",
            )
    except Exception:
        pass


def _report_text(problems: list[dict[str, Any]], fixes: list[dict[str, Any]], fixed_all: bool) -> str:
    lines = ["🛟 فحص النسخ الاحتياطي بعد التحديث/التعديل:"]
    for p in problems:
        lines.append(f"• المشكلة ({p.get('code')}): {p.get('reason_ar')}")
    for f in fixes:
        mark = "✅" if f.get("ok") else "⚠️"
        lines.append(f"{mark} الإصلاح [{f.get('action')}]: {f.get('detail_ar')}")
    lines.append(
        "✅ النسخ رجع سليم ومكتمل." if fixed_all
        else "لسه فيه حاجة محتاجة تدخلك — السبب مكتوب فوق بالحرف."
    )
    if os.environ.get("DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP", "").strip() == "1":
        lines.append(
            "🛡️ الوقاية: فحص النسخ القديمة مفعّل باختيار صريح، ويمكن إيقافه بإزالة متغير التفعيل."
        )
    else:
        lines.append(
            "🛡️ الوقاية: الفحص المحلي فقط؛ رفع واستعادة Drive القديمة غير المشفّرة متوقفة."
        )
    return "\n".join(lines)


def verify_and_report(
    app_state: Any = None,
    *,
    memory: Any = None,
    voice_fn: Callable[[str], None] | None = None,
    backups_dir: Path | None = None,
    force_report: bool = False,
) -> dict[str, Any]:
    """Full cycle: diagnose -> fix what we can -> re-diagnose -> tell the
    owner (normal notification + agreed voice note) ONLY when something
    was wrong, with the reason, the fix, and the prevention. Silent when
    everything is healthy. Repeat-identical incidents are deduped for
    24h so the owner is never spammed."""
    mem = memory if memory is not None else getattr(app_state, "memory", None)
    revisit_rep = _ledger_revisit(backups_dir)
    before = diagnose(backups_dir=backups_dir)
    fixes: list[dict[str, Any]] = []
    after = before
    if before["problems"]:
        fixes = attempt_fixes(mem, backups_dir=backups_dir)
        after = diagnose(backups_dir=backups_dir)

    fixed_all = not after["problems"]
    if fixed_all and before["problems"]:
        _ledger_record_solved(before["problems"], fixes)
    report_ar = _report_text(before["problems"], fixes, fixed_all) if before["problems"] else ""

    notified = False
    if before["problems"]:
        key = "|".join(sorted(p["code"] for p in after["problems"])) + f"|fixed={fixed_all}"
        now = time.time()
        if force_report or _STATE.get("key") != key or (now - float(_STATE.get("at") or 0)) >= _REPORT_MIN_INTERVAL_SECONDS:
            notify = getattr(app_state, "notify", None)
            if notify is not None:
                try:
                    notify.create(
                        title=(
                            "🛟 النسخ الاحتياطي: المشكلة اتصلحت تلقائيًا ✅"
                            if fixed_all else "🛟 النسخ الاحتياطي محتاج تدخّل — السبب والعلاج جوه"
                        ),
                        body=report_ar[:1500],
                        kind="backup",
                        chat_id="owner-backup",
                        action_url="#owner-device-card",
                    )
                    notified = True
                except Exception:
                    pass
            if voice_fn is not None:
                try:
                    voice_fn(report_ar)
                except Exception:
                    pass
            _STATE["key"] = key
            _STATE["at"] = now

    return {
        "ok": fixed_all,
        "problems_before": before["problems"],
        "problems_after": after["problems"],
        "fixes": fixes,
        "fixed_all": fixed_all,
        "notified": notified,
        "revisit": revisit_rep,
        "report_ar": report_ar or "✅ النسخة المحلية حديثة؛ رفع واستعادة Drive القديمة غير المشفّرة متوقفة.",
        "diagnosis": after,
    }
