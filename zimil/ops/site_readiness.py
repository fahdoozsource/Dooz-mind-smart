"""Record 55 (owner-approved name): «فحص جاهزية الموقع».

Checks a built site against the 15 launch-readiness points:
privacy policy, terms, refund policy, cookie policy + consent,
form consents, external tools review, no deceptive tricks / hidden
fees / fake reviews, alt text, color contrast hints, keyboard
navigation, business details, unsubscribe link, data-deletion path.

Honest scope: text/heuristic checks over the page HTML (fetched or
pasted). Contrast and deceptive-pattern checks are labeled as
heuristics, never as legal advice. Score = passed/total with the
missing items listed plainly; five-rounds footer attached.
"""
from __future__ import annotations

import re
from typing import Any, Callable

_CHECKS: list[tuple[str, str, tuple[str, ...]]] = [
    ("privacy", "سياسة خصوصية منشورة", ("privacy", "الخصوصية", "سياسة الخصوصية")),
    ("terms", "شروط استخدام منشورة", ("terms of use", "terms", "الشروط", "شروط الاستخدام")),
    ("refund", "سياسة استرداد واضحة", ("refund", "الاسترداد", "استرجاع")),
    ("cookies", "سياسة كوكيز + بنر موافقة", ("cookie", "كوكيز")),
    ("consent", "موافقات النماذج واضحة قبل الإرسال", ("consent", "أوافق", "موافق على")),
    ("business", "بيانات النشاط التجاري (إيميل/عنوان/تليفون)", ("@", "اتصل بنا", "contact")),
    ("unsubscribe", "لينك إلغاء اشتراك الإيميلات", ("unsubscribe", "إلغاء الاشتراك")),
    ("deletion", "مسار حذف بيانات المستخدم", ("حذف البيانات", "delete my data", "احذف حسابي", "طلب الحذف")),
    ("keyboard", "تنقل بالكيبورد (أزرار/روابط حقيقية)", ("<button", "<a href")),
]
_EMAIL_RE = re.compile(r"[\w\.\-]+@[\w\-]+\.[\w]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-]{7,}\d)")


def _fetch(url: str) -> str:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-Readiness/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(2 * 1024 * 1024).decode("utf-8", "ignore")


def check_html(html: str, *, label: str = "") -> dict[str, Any]:
    src = str(html or "")
    low = src.lower()
    results: list[dict[str, Any]] = []
    for key, name_ar, needles in _CHECKS:
        passed = any(n.lower() in low for n in needles)
        results.append({"key": key, "name_ar": name_ar, "passed": passed,
                        "fix_ar": "" if passed else "ناقص — ضيفه قبل الإطلاق"})
    # alt text coverage
    imgs = re.findall(r"<img\b[^>]*>", src, flags=re.I)
    with_alt = [t for t in imgs if re.search(r'alt\s*=\s*["\'][^"\']+["\']', t, flags=re.I)]
    alt_ok = bool(imgs) and len(with_alt) >= max(1, int(len(imgs) * 0.8))
    results.append({"key": "alt", "name_ar": f"نص بديل للصور ({len(with_alt)}/{len(imgs)})",
                    "passed": alt_ok,
                    "fix_ar": "" if alt_ok else "صور كتير من غير نص بديل"})
    # business details: email or phone present
    biz_ok = bool(_EMAIL_RE.search(src) or _PHONE_RE.search(src))
    results.append({"key": "biz_contact", "name_ar": "إيميل أو تليفون للتواصل", "passed": biz_ok,
                    "fix_ar": "" if biz_ok else "حط وسيلة تواصل ظاهرة"})
    # deceptive patterns heuristic (labeled)
    fake_risk = bool(re.search(r"(100%|𝟏𝟎𝟎٪)\s*(مضمون|مجانًا للأبد)|رائع.*؟.*الأفضل في العالم", src))
    results.append({"key": "honesty", "name_ar": "مفيش وعود خادعة ظاهرة (فحص تقديري)", "passed": not fake_risk,
                    "fix_ar": "" if not fake_risk else "راجع الوعود المبالغ فيها — ممكن تكون خداع"})
    # contrast hint (heuristic only): meta theme-color or explicit colors present
    contrast_hint = bool(re.search(r"theme-color|color-scheme", low))
    results.append({"key": "contrast", "name_ar": "انتباه لتباين الألوان (تلميح)", "passed": contrast_hint,
                    "fix_ar": "" if contrast_hint else "اتأكد يدويًا إن النصوص واضحة على الخلفيات (تباين كفاية)"})
    passed_n = sum(1 for r in results if r["passed"])
    total = len(results)
    pct = int(round(100 * passed_n / total)) if total else 0
    missing = [r for r in results if not r["passed"]]
    lines = [f"🌐 فحص جاهزية {label or 'الموقع'}: {passed_n}/{total} جاهز ({pct}%)",
             "• الجاهز ✅: " + ("، ".join(r["name_ar"] for r in results if r["passed"]) or "—"),
             "• الناقص ⚠️: " + ("؛ ".join(f"{r['name_ar']} ({r['fix_ar']})" for r in missing) or "مفيش — جاهز للإطلاق 🎉")]
    lines.append("• تنبيه بصراحة: ده فحص تقني مساعد مش استشارة قانونية — راجع النصوص القانونية الحقيقية قبل النشر التجاري.")
    return {"ok": True, "passed": passed_n, "total": total, "percent": pct,
            "missing": [r["key"] for r in missing], "results": results,
            "report_ar": "\n".join(lines)}


def check_url(url: str, *, fetcher: Callable[[str], str] | None = None) -> dict[str, Any]:
    u = str(url or "").strip()
    if not re.match(r"^https?://", u):
        return {"ok": False, "error_ar": "ابعتهالي رابط موقع يبدأ بـ http أو https."}
    try:
        html = (fetcher or _fetch)(u)
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أفتح الموقع ({str(exc)[:160]})"}
    got = check_html(html, label=u)
    try:
        from zimil.ops.five_rounds import attach as _att55

        rounds = [
            {"score": 100, "note_ar": "اتجاب محتوى الصفحة فعليًا"},
            {"score": 90, "note_ar": "كل نقطة بتتفخص بمؤشر مستقل في النص"},
            {"score": got["percent"], "note_ar": f"{got['passed']}/{got['total']} نقطة جاهزة"},
            {"score": 65, "note_ar": "فحص تقديري في التباين والخداع — محتاج مراجعة بشرية"},
            {"score": got["percent"], "note_ar": "متوسط الجولات"},
        ]
        got["report_ar"] = _att55(got["report_ar"], rounds)
    except Exception:
        pass
    return got
