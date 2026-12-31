"""Record 57 (owner): NO leftover comments on the project. ZiMiL
inspects, alerts the owner, PROPOSES deletion and reports — it never
deletes silently (owner decision first, per his own rule: «لو ما
قلتلهوش، قلّي أمسح كل تعليق في ملفات المشروع»). Counts comment
lines by kind: record-tagged (# Record NN — change-history markers)
vs plain explanatory. Heuristic line scan (not a full parser):
python `#` at line start (after indent), JS/TS `//` and `/*...*/`,
HTML `<!-- ... -->`, CSS `/*...*/`. URLs/strings containing those
tokens mid-line may over-count slightly — reported honestly.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_SKIP_DIRS = {".git", "node_modules", "data", "__pycache__", ".venv", "venv", "build", "dist"}
_EXTS = {".py", ".js", ".html", ".css"}


def _scan_file(p: Path) -> dict[str, int]:
    counts = {"total": 0, "record_tagged": 0, "plain": 0}
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return counts
    suf = p.suffix.lower()
    in_block = False
    for raw in text.split("\n"):
        line = raw.strip()
        is_c = False
        body = ""
        if suf == ".py":
            if line.startswith("#"):
                is_c, body = True, line
        elif suf in (".js", ".css"):
            if in_block:
                is_c, body = True, line
                if "*/" in line:
                    in_block = False
            elif line.startswith("//"):
                is_c, body = True, line
            elif line.startswith("/*"):
                is_c, body = True, line
                if "*/" not in line[2:]:
                    in_block = True
        elif suf == ".html":
            if "<!--" in raw:
                is_c, body = True, line
        if is_c:
            counts["total"] += 1
            if re.search(r"record\s*\d+", body, re.I):
                counts["record_tagged"] += 1
            else:
                counts["plain"] += 1
    return counts


def audit(root: Path | str | None = None, *, top_n: int = 25) -> dict[str, Any]:
    base = Path(root) if root else Path(__file__).resolve().parents[2]
    files: list[dict[str, Any]] = []
    scanned = 0
    tot = tag = plain = 0
    for p in sorted(base.rglob("*")):
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.is_dir() or p.suffix.lower() not in _EXTS:
            continue
        scanned += 1
        c = _scan_file(p)
        if c["total"]:
            try:
                rel = str(p.relative_to(base))
            except Exception:
                rel = p.name
            files.append({"file": rel, **c})
            tot += c["total"]
            tag += c["record_tagged"]
            plain += c["plain"]
    files.sort(key=lambda f: -f["total"])
    worst = files[:top_n]
    lines = [f"🔍 فحص التعليقات في المشروع (ملفات مفحوصة: {scanned}):",
             f"• إجمالي أسطر تعليقات: {tot} (موسومة بسجل Record: {tag} — عادية: {plain}) في {len(files)} ملف.",
             "• أثقل الملفات:"]
    for f in worst:
        lines.append(f"  - {f['file']}: {f['total']} تعليق (Record: {f['record_tagged']}، عادي: {f['plain']})")
    return {"ok": True, "files_scanned": scanned, "files_with_comments": len(files),
            "total": tot, "record_tagged": tag, "plain": plain, "worst": worst,
            "report_ar": "\n".join(lines)}


def propose_cleanup(root: Path | str | None = None) -> dict[str, Any]:
    """Owner flow: report + propose. Deletion happens ONLY after the
    owner's explicit go-ahead (a separate, careful pass — code must
    keep running; comments inside strings/docstrings are NOT touched
    by the naive scan above and need the real parser pass)."""
    res = audit(root)
    res["proposal_ar"] = (
        "📋 الاقتراح: حذف كل أسطر التعليقات من ملفات المشروع (باستثناء docstrings "
        "وبداخل النصوص) في تمريرة منفصلة بموافقتك الصريحة، مع تشغيل الاختبارات "
        "بعدها للتأكد إن مفيش حاجة انكسرت. لحد موافقتك: ما اتمسحش ولا سطر.")
    res["report_ar"] = res["report_ar"] + "\n\n" + res["proposal_ar"]
    return res
