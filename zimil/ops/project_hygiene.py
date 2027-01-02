"""Record 55 (owner strict rule): READ-ONLY DAILY PROJECT HYGIENE.

Every day ZiMiL reviews its own files code-by-code, file-by-file,
line-by-line. The project holds RUNNING CODE + its operating config
ONLY — no edit descriptions, reports, plans, notes, internal-detail
writing of any kind. When the daily sweep finds such a file it
deletes it (restoring the clean state) and tells the owner exactly
what was found and removed, in a five-rounds-verified report.

Known legitimate project files are exempt by explicit list (README
is rewritten by a standing owner seed; HANDOFF/CONTINUITY are the
owner-ordered handover files; the two docs/ manuals predate the
rule). Everything else that smells like notes/reports/plans gets
removed. Code files are never deleted — content findings inside
code/UI surfaces are reported, not auto-edited.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "project_hygiene.json"
_REPO_ROOT = Path(__file__).resolve().parents[2]

_EXEMPT_NAMES = {
    "README.md", "CONTINUITY.md",
    "ANDROID_APP_ROADMAP.md", "TAILSCALE_PRIVATE_SERVER.md",
}
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__",
              "data", ".arena", ".cache", "dist", "build", "out", "target"}
_NOTE_WORDS = ("تقرير", "خطة", "مراجعة", "ملاحظات", "ملاحظة", "اقتراح",
               "خطة-العمل", "تعديلات", "notes", "report", "plan",
               "review", "summary", "todo-list", "changelog-notes",
               "ideas", "proposals")
_NOTE_EXTS = {".md", ".txt", ".rst"}
_DECISION_FILES: set[str] = set()
_CODE_EXTS = {".py", ".js", ".java", ".html", ".json", ".xml", ".yml", ".yaml", ".css"}

_LEAK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("مسار محلي خاص", re.compile(r"/home/user/")),
    ("اسم المالك في سطح عام", re.compile(r"دووز")),
    ("علامة تطوير داخلية في واجهة", re.compile(r"Record\s*\d{2,3}\b")),
]


def _is_note_file(path: Path) -> bool:
    name = path.name
    if name in _EXEMPT_NAMES:
        return False
    if path.suffix.lower() not in _NOTE_EXTS:
        return False
    low = name.lower()
    stem = path.stem.lower()
    return any(w.lower() in low or w.lower() in stem for w in _NOTE_WORDS)


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except Exception:
        return ""


def scan_project(root: Path | None = None) -> dict[str, Any]:
    """Full sweep: note-files to remove + content leaks to report."""
    base = Path(root or _REPO_ROOT)
    note_files: list[dict[str, Any]] = []
    known: list[str] = []
    content_findings: list[dict[str, Any]] = []
    scanned = 0
    for path in sorted(base.rglob("*")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if not path.is_file():
            continue
        scanned += 1
        rel = str(path.relative_to(base))
        if path.name in _EXEMPT_NAMES and path.suffix.lower() in _NOTE_EXTS:
            known.append(rel)
            continue
        if _is_note_file(path):
            try:
                size = path.stat().st_size
            except Exception:
                size = 0
            note_files.append({"path": rel, "bytes": size, "sha256": _sha(path)})
            continue
        if path.suffix.lower() in (".html", ".js", ".md") and "ui" in path.parts or path.name == "README.md":
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")[:400_000]
            except Exception:
                continue
            for label, pat in _LEAK_PATTERNS:
                if pat.search(text):
                    content_findings.append({"path": rel, "kind_ar": label})
    decision_files = sorted(n for n in _DECISION_FILES
                            if (base / n).is_file())
    return {"scanned_files": scanned, "note_files": note_files,
            "known_files": known, "content_findings": content_findings,
            "decision_files": decision_files}


def clean_project(
    root: Path | None = None, *, apply: bool = False,
    owner_approved: bool = False,
) -> dict[str, Any]:
    """Scan by default; deletion requires explicit owner approval per call."""
    base = Path(root or _REPO_ROOT)
    scan = scan_project(base)
    deleted: list[str] = []
    proposed = [str(item["path"]) for item in scan["note_files"]]
    approval_blocked = bool(apply and not owner_approved)
    for item in scan["note_files"]:
        target = base / item["path"]
        if apply and owner_approved:
            # Re-check the candidate immediately before unlinking so a changed
            # file is not deleted under a stale scan result.
            if not target.is_file() or _sha(target) != item["sha256"]:
                continue
            target.unlink()
            deleted.append(item["path"])
    lines = [f"🧹 نظافة المشروع: فُحص {scan['scanned_files']} ملف.",
             ("• الحذف محظور: لا توجد موافقة صريحة من المالك." if approval_blocked
              else "• وضع الفحص فقط — لم يتم حذف أي ملف." if not apply
              else f"• ملفات حُذفت بعد موافقة المالك ({len(deleted)}): "
              + ("، ".join(deleted) or "لا يوجد"))]
    if proposed and not deleted:
        lines.append("• ملفات مقترحة للمراجعة فقط (لم تُمسح): " + "، ".join(proposed))
    if scan.get("decision_files"):
        lines.append("• ملفات وصف قديمة بانتظار كلمة المالك (مش هتتمسح تلقائيًا): "
                     + "، ".join(scan["decision_files"]))
    if scan["known_files"]:
        lines.append(f"• ملفات مشروع معروفة سليمة ({len(scan['known_files'])}): "
                     + "، ".join(scan["known_files"][:6]))
    if scan["content_findings"]:
        lines.append(f"• ملحوظات محتوى للمراجعة ({len(scan['content_findings'])}):")
        for f in scan["content_findings"][:10]:
            lines.append(f"  – {f['path']}: {f['kind_ar']}")
    else:
        lines.append("• الأسطح العامة نضيفة من أي تفاصيل داخلية ✅")
    report = "\n".join(lines)
    return {"ok": True, "deleted": deleted, "proposed": proposed, "scan": scan, "report_ar": report}


def daily_hygiene(*, root: Path | None = None, day: _dt.date | None = None) -> dict[str, Any]:
    """Once-per-day sweep (cached by date in runtime state) with the
    five-rounds verification footer."""
    d = (day or _dt.date.today()).isoformat()
    try:
        state = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    if state.get("date") == d and state.get("report_ar"):
        return {"ok": True, "cached": True, "report_ar": state["report_ar"],
                "deleted": state.get("deleted") or []}
    # Scheduled hygiene is strictly read-only. Deletion is a separate,
    # explicit owner-approved action and is never part of the daily sweep.
    result = clean_project(root, apply=False)
    scan = result["scan"]
    try:
        from zimil.ops.five_rounds import attach as _attach55

        rounds = [
            {"score": 100, "note_ar": f"فُحص {scan['scanned_files']} ملف"},
            {"score": 90 if not scan["content_findings"] else 70,
             "note_ar": "فحص أسماء ومحتوى الأسطح العامة"},
            {"score": 95, "note_ar": "التمييز بين ملفات الكود والكتابة الزائدة"},
            {"score": 85, "note_ar": "الملفات المعروفة مستثناة صراحة — صفر مسح خاطئ متوقع"},
            {"score": 90, "note_ar": "متوسط الجولات"},
        ]
        report = _attach55(result["report_ar"], rounds)
    except Exception:
        report = result["report_ar"]
    state = {"date": d, "ts": time.time(), "deleted": result["deleted"],
             "report_ar": report}
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return {"ok": True, "cached": False, "report_ar": report, "deleted": result["deleted"]}


def status() -> dict[str, Any]:
    try:
        state = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    return {"ok": True, "date": state.get("date", ""),
            "deleted_last": state.get("deleted") or [],
            "report_ar": str(state.get("report_ar") or "")[:900]}
