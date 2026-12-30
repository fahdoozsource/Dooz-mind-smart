"""Record 52 (owner): the sandboxed browser eye — open, look, judge.

A limited browser visit: no cookies, no credentials, short timeouts,
ad-filtered first. It fetches the page, takes real screenshots when a
headless Chromium exists on the device (same honest capture path as
the design reviewer), runs a structural mini-audit on the fetched
HTML, and reports in Arabic what a human eye would catch first
(title/viewport/alt texts/empty buttons). The fuller five-round design
audit still runs on ZiMiL's own UI; this is for arbitrary pages the
owner or an agent wants checked BEFORE delivering work.
"""

from __future__ import annotations

import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_CHECKS_DIR = DATA_DIR / "browser_checks"
_TIMEOUT = 15


def _mini_audit(html: str) -> dict[str, Any]:
    title_m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    imgs = re.findall(r"<img\b[^>]*>", html)
    problems: list[str] = []
    if not title_m or not title_m.group(1).strip():
        problems.append("الصفحة من غير عنوان واضح (<title>).")
    if not re.search(r"name=[\"']?viewport", html, re.I):
        problems.append("مفيش إعداد viewport — هتبوظ على الموبايل.")
    no_alt = [t for t in imgs if "alt=" not in t]
    if no_alt:
        problems.append(f"{len(no_alt)} صورة من غير نص بديل (alt).")
    empty_btns = len(re.findall(r"<button[^>]*>\s*</button>", html))
    if empty_btns:
        problems.append(f"{empty_btns} زرار فاضي النص — العين البشرية هتتلخبط.")
    if not re.search(r"lang=", html, re.I):
        problems.append("الصفحة مش محددة lang — قارئات الشاشة والمترجم هيتلخبطوا.")
    return {
        "title_ar": " ".join((title_m.group(1) if title_m else "").split())[:120],
        "images": len(imgs),
        "images_no_alt": len(no_alt),
        "problems_ar": problems,
        "score": max(0, 100 - 15 * len(problems)),
    }


def browser_check(
    url: str,
    *,
    fetcher: Callable[[str], str] | None = None,
    shots_runner: Callable[..., bool] | None = None,
) -> dict[str, Any]:
    """Visit one URL in the sandbox browser and report like a human eye."""
    from zimil.ops import adblock as _adblock

    raw = str(url or "").strip()
    if not raw:
        return {"ok": False, "error_ar": "ابعت رابط الصفحة اللي عايز أشوفها."}
    blocked, reason = _adblock.should_block(raw)
    if blocked:
        return {"ok": False, "blocked": True, "url": raw,
                "error_ar": f"الرابط ده اتمنع بفلتر الإعلانات ({reason}) — مانع الإعلانات شغّال."}
    target = raw if "://" in raw else "https://" + raw

    def _fetch(u: str) -> str:
        req = urllib.request.Request(u, headers={"User-Agent": "ZiMiL-BrowserCheck/1.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return resp.read().decode("utf-8", "ignore")[:400_000]

    try:
        html = (fetcher or _fetch)(target)
    except Exception as exc:
        return {"ok": False, "url": target,
                "error_ar": f"ما قدرتش أفتح الصفحة: {type(exc).__name__}"}
    if not html:
        return {"ok": False, "url": target, "error_ar": "الصفحة رجعت فاضية."}

    audit = _mini_audit(html)
    shots: dict[str, Any] = {"ok": False, "shots": [],
                             "note_ar": "لقطات الشاشة محتاجة كروم على الجهاز — الفحص البنيوي اتعمل من الكود المنزّل."}
    try:
        from zimil.ops.design_shots import capture_screenshots

        out_dir = _CHECKS_DIR / time.strftime("%Y%m%d-%H%M%S")
        shots = capture_screenshots(target, out_dir, runner_fn=shots_runner)
    except Exception:
        pass

    problems = list(audit["problems_ar"])
    if shots.get("shots"):
        problems.append(f"اتاخدت {len(shots['shots'])} لقطة حقيقية للمقارنة البصرية.")
    return {
        "ok": True,
        "url": target,
        "page_title_ar": audit["title_ar"],
        "score": audit["score"],
        "problems_ar": problems,
        "images": audit["images"],
        "shots": shots.get("shots", []),
        "shots_note_ar": shots.get("note_ar", ""),
        "report_ar": (
            f"فتحت {target} في المتصفح المعزول. نتيجتي البشرية: {audit['score']}/100 — "
            + ("تمام، مفيش مشاكل بنيوية واضحة." if not audit["problems_ar"]
               else "المشاكل: " + " ".join(audit["problems_ar"]))
        ),
    }
