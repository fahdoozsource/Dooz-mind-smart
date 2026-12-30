"""Record 49 (owner): the design reviewer's five-round audit.

«مراجع التصميم» is ZiMiL's eye on its own shape: everything the owner
or a user SEES — sizes, buttons, pages, texts and titles, layout and
order — is checked in five rounds, and the findings come back as a
full Arabic report with a score per round. Suggested fixes are listed
in the report and wait for the owner's approval before anything is
changed (the strict design-preservation rule sits above every edit).

Honesty note: this audit is STRUCTURAL over the UI files (sizes,
wiring, texts, ids, integrity). Real screenshot-based visual review
on the device is a later stage — the report says so plainly instead
of pretending pixels were inspected.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
INDEX_MAX_LINES = 998  # the project's own pinned HTML budget (tests enforce it)
CORE_JS = ("app.js", "sw.js", "v250-hub.js", "zimil-v2.js", "zimil-avatar.js")


def _ui_dir(ui_dir: Path | str | None = None) -> Path:
    return Path(ui_dir) if ui_dir is not None else ROOT / "ui"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _round(name_ar: str, issues: list[str], warnings: list[str]) -> dict[str, Any]:
    score = max(0, 100 - 15 * len(issues))
    return {"name_ar": name_ar, "score": score, "issues": issues, "warnings": warnings}


def audit_design(ui_dir: Path | str | None = None,
                 shots_dir: Path | str | None = None) -> dict[str, Any]:
    """Run the five design-audit rounds over the UI files and return a
    full Arabic report (scores per round + concrete findings)."""
    base = _ui_dir(ui_dir)
    index_path = base / "index.html"
    html = _read(index_path)
    js_files = sorted(base.glob("*.js")) if base.exists() else []
    js_text = "\n".join(_read(p) for p in js_files)

    # ---- Round 1: sizes -------------------------------------------------
    issues1: list[str] = []
    warnings1: list[str] = []
    lines = len(html.splitlines()) if html else 0
    if not html:
        issues1.append("ui/index.html مش موجود أو فاضي.")
    elif lines > INDEX_MAX_LINES:
        issues1.append(f"ui/index.html طوله {lines} سطر — فوق حد الميزانية {INDEX_MAX_LINES} سطر.")
    js_sizes = []
    for p in js_files:
        try:
            js_sizes.append((p.name, p.stat().st_size))
        except Exception:
            continue
    for name, size in js_sizes:
        if size == 0:
            issues1.append(f"ملف ui/{name} فاضي تمامًا.")
        elif size > 600_000:
            warnings1.append(f"ملف ui/{name} كبير ({size // 1024} KB) — راقب سرعة التحميل على الموبايل.")
    if not js_files:
        issues1.append("مفيش ملفات JS في ui/ — الواجهة مش هتشتغل.")

    # ---- Round 2: buttons & links ---------------------------------------
    issues2: list[str] = []
    warnings2: list[str] = []
    button_ids = re.findall(r"<button[^>]*\bid=\"([^\"]+)\"", html)
    for bid in button_ids:
        if bid not in js_text and f"#{bid}" not in js_text and f"'{bid}'" not in js_text \
                and f'"{bid}"' not in js_text:
            warnings2.append(f"زرار #{bid} مش لاقي له ربط في ملفات JS — ممكن يكون مربوط ديناميكيًا أو ميت.")
    placeholder_links = len(re.findall(r'href="#"', html))
    if placeholder_links:
        warnings2.append(f"{placeholder_links} رابط لسه placeholder (href=\"#\") في الصفحة.")
    if not button_ids:
        warnings2.append("مفيش أزرار لها id في HTML الساكن (أغلب الأزرار ديناميكية من JS).")

    # ---- Round 3: texts & titles ----------------------------------------
    issues3: list[str] = []
    warnings3: list[str] = []
    title_m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    if not title_m or not title_m.group(1).strip():
        issues3.append("عنوان الصفحة <title> فاضي أو مش موجود.")
    empty_buttons = len(re.findall(r"<button[^>]*>\s*</button>", html))
    if empty_buttons:
        warnings3.append(f"{empty_buttons} زرار فاضي في HTML الساكن — أغلبهم أيقونات أو نص بيتحط من JS؛ تحقق بصريًا إنهم مش فاضيين فعليًا.")
    imgs = re.findall(r"<img\b[^>]*>", html)
    no_alt = [t for t in imgs if "alt=" not in t]
    if no_alt:
        warnings3.append(f"{len(no_alt)} صورة من غير نص بديل (alt) — الشاشات ممكن ما تعرضهاش.")
    if 'lang="ar"' not in html and "lang='ar'" not in html:
        warnings3.append("الصفحة مش معلّمة lang=ar — ترتيب RTL والقراءة الصوتية محتاجينها.")

    # ---- Round 4: order & ids -------------------------------------------
    issues4: list[str] = []
    warnings4: list[str] = []
    all_ids = re.findall(r'\bid="([^"]+)"', html)
    seen: set[str] = set()
    dups = sorted({i for i in all_ids if i in seen or seen.add(i)})
    if dups:
        issues4.append(f"معرّفات (id) مكررة في الصفحة: {', '.join('#' + d for d in dups[:8])}.")
    inline_onclick = len(re.findall(r"\sonclick=", html))
    if inline_onclick:
        warnings4.append(f"{inline_onclick} معالج inline (onclick) — الأفضل أحداث مربوطة من JS عشان التنظيم.")
    if html and 'dir="rtl"' not in html and "dir='rtl'" not in html:
        warnings4.append("اتجاه الصفحة مش معلّم rtl صراحة في HTML.")

    # ---- Round 5: file integrity ----------------------------------------
    issues5: list[str] = []
    warnings5: list[str] = []
    for name in CORE_JS:
        p = base / name
        if not p.exists():
            issues5.append(f"ملف أساسي ناقص: ui/{name} مش موجود.")
        elif p.stat().st_size == 0:
            issues5.append(f"ملف أساسي فاضي: ui/{name}.")
    open_scripts = len(re.findall(r"<script\b", html))
    close_scripts = len(re.findall(r"</script>", html))
    if open_scripts != close_scripts:
        issues5.append(f"وسوم <script> مش متوازنة في HTML ({open_scripts} فتح مقابل {close_scripts} قفل).")
    for p in js_files:
        txt = _read(p)
        if txt.count("{") != txt.count("}"):
            warnings5.append(f"أقواس {{}} في ui/{p.name} مش متوازنة ({txt.count('{')} مقابل {txt.count('}')}) — فحص node --check السيادي بيحسمها.")

    rounds = [
        _round("المقاسات والأحجام", issues1, warnings1),
        _round("الأزرار والروابط", issues2, warnings2),
        _round("النصوص والعناوين", issues3, warnings3),
        _round("الترتيب والتنظيم", issues4, warnings4),
        _round("سلامة الملفات", issues5, warnings5),
    ]
    overall = int(round(sum(r["score"] for r in rounds) / len(rounds))) if rounds else 100
    verdict = ("التصميم سليم ✅" if overall >= 90 else
               "محتاج إصلاحات بسيطة ⚠️" if overall >= 60 else "محتاج شغل حقيقي 🔍")

    def _fmt(r: dict[str, Any]) -> str:
        bits = [f"• جولة «{r['name_ar']}»: {r['score']}/100"]
        bits += [f"  ✗ {i}" for i in r["issues"]]
        bits += [f"  ⚠ {w}" for w in r["warnings"]]
        return "\n".join(bits)

    total_issues = sum(len(r["issues"]) for r in rounds)
    # Record 50: real screenshot captures (when the device has Chromium).
    shots_info: dict[str, Any] | None = None
    _shots_lines: list[str] = []
    if shots_dir is not None:
        try:
            from zimil.ops.design_shots import shot_inventory

            shots_info = shot_inventory(shots_dir)
            if shots_info["count"]:
                _shots_lines.append(f"📸 لقطات حقيقية مفحوصة: {shots_info['count']}")
                for _sh in shots_info["shots"]:
                    _shots_lines.append(
                        f"  • {_sh['name']}: {_sh['width']}x{_sh['height']} بكسل ({_sh['size_bytes'] // 1024} KB)")
            else:
                _shots_lines.append("📸 مفيش لقطات محفوظة بعد — شغّل التصوير من مراجعة التصميم على جهاز فيه كروم.")
        except Exception:
            shots_info = None
    report_ar = "\n".join([
        f"📐 تقرير مراجع التصميم (خمس جولات) — التقييم العام: {overall}/100 — {verdict}",
        *[ _fmt(r) for r in rounds ],
        *(_shots_lines),
        f"• الخلاصة: {total_issues} مشكلة مؤكدة محتاجة إصلاح، والملاحظات التحذيرية دي للعين البشرية أولًا.",
        "• الإصلاحات المقترحة بتعرض عليك قبل أي تعديل — قاعدة حفظ التصميم بدقة فوق الكل، وتصميم الموبايل وتصميم الكمبيوتر كلٌّ في مكانه.",
        "• ملحوظة صدق: الفحص بنيوي على ملفات الواجهة (مقاسات وربط ونصوص وسلامة) + أبعاد اللقطات الحقيقية لو اتاخدت؛ التحليل البصري العميق كعين بشر مبني على اللقطات دي وبيتطور بعدها.",
    ])
    return {"ok": True, "reviewer_ar": "مراجع التصميم", "overall_score": overall,
            "verdict_ar": verdict, "rounds": rounds,
            "index_lines": lines, "js_files": [n for n, _ in js_sizes],
            "screenshots": shots_info,
            "report_ar": report_ar, "at": time.time()}
