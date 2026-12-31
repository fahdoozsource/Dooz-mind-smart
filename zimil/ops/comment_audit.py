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


# Tool directives (noqa, type: ignore, fmt:, eslint, @ts-...) are kept — deleting
import io as _io
import tokenize as _tok

_DIRECTIVE = re.compile(
    r"(noqa|type:\s*ignore|fmt:|pylint|pyright|mypy|coding[:=]|pragma|eslint|@ts-|istanbul|prettier|swiftlint|region|endregion)",
    re.I)


def _py_strip_comments(text: str) -> tuple[str, int, int] | None:
    """(new_text, deleted, kept_directive) or None when unparsable."""
    try:
        toks = list(_tok.generate_tokens(_io.StringIO(text).readline))
    except Exception:
        return None
    lines = text.split("\n")
    deleted = kept = 0
    comments = [t for t in toks if t.type == _tok.COMMENT]
    for tok in reversed(comments):
        row, col = tok.start
        idx = row - 1
        if idx < 0 or idx >= len(lines):
            continue
        ctext = tok.string or ""
        if _DIRECTIVE.search(ctext) or ctext.startswith("#!"):
            kept += 1
            continue
        if lines[idx][:col].strip() == "":
            del lines[idx]
        else:
            lines[idx] = lines[idx][:col].rstrip()
        deleted += 1
    return "\n".join(lines), deleted, kept


def _line_strip_comments(text: str, kind: str) -> tuple[str, int, int, int]:
    """(new_text, deleted, kept_directive, kept_mixed) for js/css/html."""
    out: list[str] = []
    deleted = kept_dir = kept_mixed = 0
    in_block = False
    in_block_keep = False
    in_template = False
    for ln in text.split("\n"):
        stripped = ln.strip()
        if kind == "js":
            starts_in_template = in_template
            nb = 0
            j = 0
            while j < len(ln):
                if ln[j] == "`" and (j == 0 or ln[j - 1] != "\\"):
                    nb += 1
                j += 1
            if nb % 2 == 1:
                in_template = not in_template
            if starts_in_template:
                out.append(ln)
                continue
        if kind in ("js", "css"):
            if in_block:
                if "*/" in ln:
                    after = ln.split("*/", 1)[1]
                    in_block = False
                    was_keep = in_block_keep
                    in_block_keep = False
                    if was_keep:
                        out.append(ln)
                        continue
                    if after.strip() == "":
                        deleted += 1
                        continue
                    kept_mixed += 1
                    out.append(ln)
                    continue
                if in_block_keep:
                    out.append(ln)
                else:
                    deleted += 1
                continue
            if kind == "js" and stripped.startswith("//"):
                if _DIRECTIVE.search(stripped):
                    kept_dir += 1
                    out.append(ln)
                else:
                    deleted += 1
                continue
            if stripped.startswith("/*"):
                is_doc = stripped.startswith("/**")
                if _DIRECTIVE.search(stripped) or is_doc:
                    kept_dir += 1
                    out.append(ln)
                    if "*/" not in stripped[2:]:
                        in_block = True
                        in_block_keep = True
                    continue
                if "*/" in stripped[2:]:
                    after = stripped.split("*/", 1)[1]
                    if after.strip() == "":
                        deleted += 1
                    else:
                        kept_mixed += 1
                        out.append(ln)
                    continue
                in_block = True
                deleted += 1
                continue
        elif kind == "html":
            if "<!--" in ln:
                s = stripped
                if s.startswith("<!--") and s.endswith("-->") and s.count("<!--") == 1:
                    if _DIRECTIVE.search(s):
                        kept_dir += 1
                        out.append(ln)
                    else:
                        deleted += 1
                    continue
                kept_mixed += 1
        out.append(ln)
    return "\n".join(out), deleted, kept_dir, kept_mixed


def delete_comments(root: Path | str | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Record 58 (owner-approved, explain-first): remove Record-tagged
    and plain comments; KEEP directives + docstrings/JSDoc. Returns a
    full report (deleted / kept-directive / kept-mixed / skipped)."""
    base = Path(root) if root else Path(__file__).resolve().parents[2]
    per_file: list[dict[str, Any]] = []
    tot_del = tot_dir = tot_mixed = tot_skip = 0
    for p in sorted(base.rglob("*")):
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.is_dir() or p.suffix.lower() not in _EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        suf = p.suffix.lower()
        try:
            rel = str(p.relative_to(base))
        except Exception:
            rel = p.name
        if suf == ".py":
            res = _py_strip_comments(text)
            if res is None:
                tot_skip += 1
                per_file.append({"file": rel, "skipped": True})
                continue
            new_text, deleted, kept_dir = res
            kept_mixed = 0
        else:
            kind = {".js": "js", ".css": "css", ".html": "html"}[suf]
            new_text, deleted, kept_dir, kept_mixed = _line_strip_comments(text, kind)
        if deleted:
            tot_del += deleted
            tot_dir += kept_dir
            tot_mixed += kept_mixed
            per_file.append({"file": rel, "deleted": deleted,
                             "kept_directive": kept_dir, "kept_mixed": kept_mixed})
            if not dry_run:
                p.write_text(new_text, encoding="utf-8")
    per_file.sort(key=lambda f: -f.get("deleted", 0))
    mode = "معاينة (ما اتكتبش حاجة)" if dry_run else "اتمسح فعليًا"
    lines = [f"🧹 حذف التعليقات — {mode}:",
             f"• اتمسح: {tot_del} سطر تعليق في {len([f for f in per_file if f.get('deleted')])} ملف.",
             f"• اتساب عمدًا: توجيهات (noqa/eslint/type…) {tot_dir} · مختلط بكود {tot_mixed} · تخطّي (مش بيتحلل) {tot_skip}.",
             "• التوثيق (docstrings/JSDoc) ما اتلمسش. الخطوة الجاية: تشغيل الاختبارات للتأكد صفر كسر."]
    for f in per_file[:15]:
        if f.get("deleted"):
            lines.append(f"  - {f['file']}: مسح {f['deleted']} (توجيهات متسابة {f['kept_directive']}، مختلط {f['kept_mixed']})")
    return {"ok": True, "dry_run": dry_run, "deleted_total": tot_del,
            "kept_directive": tot_dir, "kept_mixed": tot_mixed, "skipped": tot_skip,
            "files": per_file, "report_ar": "\n".join(lines)}
