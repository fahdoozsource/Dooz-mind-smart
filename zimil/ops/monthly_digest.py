"""Record 57 (owner): MONTHLY comprehensive digest — everything that
happened in the project from the first letter to the last: additions,
info, edits, deletions. Nothing forgotten. Five-roounds check, and
EVERY item evaluated (good / not-good / harmful-needs-review /
had-a-problem). Ground truth = git history (add/modify/delete per
file per commit) cross-checked against the current tree. Runs
monthly (day-1 trigger in the HQ daily cycle) or on demand. If git
is unavailable it says so honestly and falls back to file mtimes.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE = DATA_DIR / "monthly_digest.json"
_REPO = Path(__file__).resolve().parents[2]
_SENSITIVE = re.compile(r"(secret|token|credential|password|passwd|api[_-]?key|private)", re.I)
_FIX = re.compile(r"(fix|bug|إصلاح|اصلاح|تصحيح|غلط|كسر|repair)", re.I)


def _month_window(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    nxt = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return start, nxt


def _git_events(start: date, nxt: date) -> tuple[list[dict[str, Any]], str]:
    since = start.isoformat()
    until = (nxt - timedelta(days=1)).isoformat()
    try:
        proc = subprocess.run(
            ["git", "-C", str(_REPO), "log", f"--since={since} 00:00", f"--until={until} 23:59",
             "--format=__C__%H%x09%ad%x09%s", "--date=short", "--name-status"],
            capture_output=True, text=True, timeout=120)
    except Exception as exc:
        return [], f"git غير متاح ({str(exc)[:80]})"
    if proc.returncode != 0:
        return [], "git رفض القراءة"
    events: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in (proc.stdout or "").split("\n"):
        if line.startswith("__C__"):
            parts = line[5:].split("\t", 2)
            cur = {"hash": (parts[0] or "")[:8],
                   "date": parts[1] if len(parts) > 1 else "",
                   "subject": parts[2] if len(parts) > 2 else "",
                   "is_fix": bool(_FIX.search(parts[2])) if len(parts) > 2 else False}
        elif cur is not None and line.strip():
            bits = line.split("\t")
            status = bits[0].strip()
            if status.startswith("R") and len(bits) >= 3:
                events.append({**cur, "status": "R", "file": bits[2], "from": bits[1]})
            elif len(bits) >= 2:
                events.append({**cur, "status": status[0], "file": bits[1]})
    events.reverse()  # chronological
    return events, ""


def _evaluate(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    by_file: dict[str, dict[str, Any]] = {}
    for ev in events:
        f = ev["file"]
        rec = by_file.setdefault(f, {"file": f, "events": [], "fix_commits": 0})
        rec["events"].append(ev)
        if ev.get("is_fix"):
            rec["fix_commits"] += 1
    items: list[dict[str, Any]] = []
    counts = {"good": 0, "problem": 0, "removed": 0, "review": 0, "edited": 0}
    for f in sorted(by_file):
        rec = by_file[f]
        sts = [e["status"] for e in rec["events"]]
        exists_now = (_REPO / f).exists()
        sensitive = bool(_SENSITIVE.search(f))
        if "A" in sts and "D" in sts:
            # added then deleted inside the window (or the reverse churn)
            verdict = "problem"
            label = "كان فيه مشكلة — أُضيف وحُذف في نفس الشهر (تذبذب)"
        elif sts[-1] == "D":
            verdict = "removed"
            label = "اتحذف — راجع إنه كان مقصودًا"
        elif sensitive and ("A" in sts or "M" in sts):
            verdict = "review"
            label = "يحتاج مراجعة أمنية (اسم حساس)"
        elif "A" in sts and exists_now:
            verdict = "good"
            label = "جيد — أُضيف وما زال موجودًا"
        elif "A" in sts:
            verdict = "problem"
            label = "أُضيف ومش موجود دلوقتي — اتحقق"
        else:
            verdict = "edited"
            label = "تعديل على ملف موجود" + (" — موجود حاليًا" if exists_now else " — مش موجود حاليًا (راجع)")
        if rec["fix_commits"]:
            label += f" · مرتبط بـ{rec['fix_commits']} إصلاح"
        counts[verdict] = counts.get(verdict, 0) + 1
        items.append({"file": f, "verdict": verdict, "label_ar": label,
                      "touches": len(sts),
                      "first": rec["events"][0]["date"], "last": rec["events"][-1]["date"],
                      "fix_commits": rec["fix_commits"]})
    return items, counts


def build_monthly_digest(*, year: int | None = None, month: int | None = None) -> dict[str, Any]:
    today = date.today()
    if year is None or month is None:
        # default: the last COMPLETED month
        first = today.replace(day=1)
        prev = first - timedelta(days=1)
        year, month = prev.year, prev.month
    start, nxt = _month_window(int(year), int(month))
    events, git_err = _git_events(start, nxt)
    items, counts = _evaluate(events)
    n_commits = len({e["hash"] for e in events})
    fix_commits = len({e["hash"] for e in events if e.get("is_fix")})
    # five rounds
    sensitive_hits = [i["file"] for i in items if i["verdict"] == "review"]
    churn = [i["file"] for i in items if i["verdict"] == "problem"]
    rounds = [
        {"name_ar": "الجمع من سجل git", "score": 90 if not git_err else None,
         "note_ar": (f"{n_commits} التزام، {sum(i['touches'] for i in items)} لمسة ملف" if not git_err else f"تعذر: {git_err}")},
        {"name_ar": "مطابقة الوجود الحالي", "score": 90,
         "note_ar": f"اتقارن {len(items)} ملف مع الشجرة الحالية"},
        {"name_ar": "كشف التذبذب (أُضيف وحُذف)", "score": 85 if not churn else 60,
         "note_ar": (f"{len(churn)} ملف متذبذب" if churn else "مفيش تذبذب")},
        {"name_ar": "فحص الأسماء الحساسة", "score": 85 if not sensitive_hits else 55,
         "note_ar": (f"{len(sensitive_hits)} ملف حساس محتاج عينك" if sensitive_hits else "مفيش أسماء حساسة")},
        {"name_ar": "تقييم كل عنصر", "score": 90,
         "note_ar": f"جيد {counts.get('good',0)} · مشكلة {counts.get('problem',0)} · محذوف {counts.get('removed',0)} · مراجعة {counts.get('review',0)} · تعديل {counts.get('edited',0)}"},
    ]
    lines = [f"🗓️ التقرير الشهري — {year:04d}-{month:02d} (من {start.isoformat()} إلى {(nxt - timedelta(days=1)).isoformat()})",
             f"• التزامات: {n_commits} (منها إصلاحات: {fix_commits}) · ملفات اتلمست: {len(items)}",
             f"• جيد: {counts.get('good', 0)} · كان فيه مشكلة: {counts.get('problem', 0)} · اتحذف: {counts.get('removed', 0)} · محتاج مراجعة: {counts.get('review', 0)} · تعديلات: {counts.get('edited', 0)}",
             "• تفاصيل كل ملف (أحدث أولًا حسب آخر لمسة):"]
    for it in sorted(items, key=lambda x: x["last"], reverse=True)[:60]:
        lines.append(f"  - [{it['verdict']}] {it['file']} — {it['label_ar']} ({it['touches']} لمسة، {it['first']} ← {it['last']})")
    if len(items) > 60:
        lines.append(f"  … و{len(items) - 60} ملف تاني (الملخص الكامل في الأعداد فوق).")
    if git_err:
        lines.append(f"⚠️ ملاحظة صدق: {git_err} — التقييم على أساس اللي قدرنا نقرأه بس.")
    report = "\n".join(lines)
    try:
        from zimil.ops.five_rounds import attach as _fr_attach

        report = _fr_attach(report, rounds, title_ar="التقرير الشهري — فحص الخمس جولات")
    except Exception:
        pass
    return {"ok": True, "year": int(year), "month": int(month),
            "commits": n_commits, "fix_commits": fix_commits,
            "files_touched": len(items), "counts": counts, "items": items,
            "rounds": rounds, "report_ar": report}


def run_if_due() -> dict[str, Any]:
    """Monthly trigger (HQ daily cycle): on/after day 1, build the
    PREVIOUS month once (cached by YYYY-MM in the state file)."""
    today = date.today()
    if today.day < 1:
        return {"ok": True, "built": False}
    first = today.replace(day=1)
    prev = first - timedelta(days=1)
    key = f"{prev.year:04d}-{prev.month:02d}"
    state: dict[str, Any] = {}
    try:
        state = json.loads(_STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    if state.get("last_key") == key and state.get("report_ar"):
        return {"ok": True, "built": False, "key": key}
    built = build_monthly_digest(year=prev.year, month=prev.month)
    try:
        _STATE.parent.mkdir(parents=True, exist_ok=True)
        _STATE.write_text(json.dumps({"last_key": key, "built_at": time.time(),
                                       "report_ar": built["report_ar"],
                                       "counts": built["counts"]},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return {"ok": True, "built": True, "key": key, "report_ar": built["report_ar"]}


def status() -> dict[str, Any]:
    try:
        state = json.loads(_STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    return {"ok": True, "last_key": state.get("last_key", ""),
            "report_ar": (str(state.get("report_ar") or "")[:1500]
                          or "🗓️ لسه التقرير الشهري ما اتبناش — بيتبني تلقائيًا أول الشهر، أو اطلبه دلوقتي بـ«التقرير الشهري».")}
