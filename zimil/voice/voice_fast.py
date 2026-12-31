"""Record 56 (owner STRICT rule): FAST VOICE — analyze WHILE he speaks.

The Live overlay sends interim (not-yet-final) transcript chunks to
POST /api/voice/primer. This module classifies the partial intent
LOCALly (keyword rules, zero model cost, milliseconds) and warms the
exact caches the final answer will need (study plan, hygiene status,
proposals, exams). When the owner stops talking, the final text hits
a warm server: deterministic intents answer instantly, and model
calls start with context already loaded — reply speed + accuracy,
no waiting for analysis to begin after he finishes.

Honest scope: this primes and predicts; it never answers on behalf
of the final text (the full pipeline still runs on the final words).
"""
from __future__ import annotations

from typing import Any

_RULES: list[tuple[tuple[str, ...], str, tuple[tuple[str, str], ...]]] = [
    (("الامتحان الأعمى", "امتحانات", "امتحن"), "الامتحانات العمياء والتقييمات",
     (("zimil.brain.blind_exams", "exam_status"),)),
    (("المذاكرة", "التدريب", "خطة النهارده", "المواد"), "خطة المذاكرة والتدريب",
     (("zimil.brain.study_cycle", "today_plan"),)),
    (("النظافة", "نضّف", "نظف"), "نظافة المشروع اليومية",
     (("zimil.ops.project_hygiene", "status"),)),
    (("يوتيوب", "قناتي", "فيديو", "شورتس", "ثامبنيل", "سكربت"), "استوديو يوتيوب وباقات الفيديو",
     (("zimil.ops.youtube_studio", "status"),)),
    (("اقتراح", "محتاج ايه", "محتاج إيه", "تقترح"), "اقتراحات زميل لنفسه",
     (("zimil.ops.self_proposals", "status"),)),
    (("جاهزية الموقع", "جاهزية"), "فحص جاهزية الموقع",
     ()),
    (("النماذج", "الموديل", "الأقوى", "المتاح"), "حالة النماذج والمفاتيح",
     (("zimil.ops.model_watch", "status"),)),
    (("التصميم", "الواجهة", "شكل", "لقطة", "قبل وبعد"), "مراجعة التصميم ولقطات قبل/بعد",
     (("zimil.ops.ui_snapshots", "status"),)),
    (("كائنتجي", "أصوات الكائنات", "العصافير", "القطط", "الكلاب"), "تحليلات كائنتجي للأصوات",
     (("zimil.ops.animal_sounds", "status"),)),
    (("المستخدمين", "الحسابات"), "قائمة المستخدمين",
     ()),
    (("تقرير الليل", "ملخص النهارده", "ملخص اليوم"), "تقرير الليل المجمع",
     (("zimil.ops.night_digest", "status"),)),
    (("المرفقات", "الملفات المرفوعة", "الخزنة"), "خزنة المرفقات وتنظيفها",
     (("zimil.ops.attachment_vault", "status"),)),
    (("البصمة", "صوتي", "بصمة الصوت"), "بصمة الصوت ومعالجها",
     ()),
    (("الأدوات", "دقق", "تدقيق"), "تدقيق الأدوات والقواعد",
     (("zimil.ops.catalog_audit", "status"),)),
    (("وضع التركيز", "التركيز"), "وضع التركيز (الساعات الهادية)",
     (("zimil.ops.night_digest", "focus_status"),)),
]


def classify_partial(text: str) -> dict[str, Any]:
    t = str(text or "")
    if len(t.strip()) < 3:
        return {"intent_ar": "", "predicted_ar": "", "warms": []}
    for needles, intent_ar, warms in _RULES:
        if any(n in t for n in needles):
            return {"intent_ar": intent_ar,
                    "predicted_ar": f"فهمت قصدك: {intent_ar} — بيجهّز وانت بتتكلم",
                    "warms": [f"{m}.{f}" for m, f in warms],
                    "_warm_calls": list(warms)}
    return {"intent_ar": "", "predicted_ar": "", "warms": [], "_warm_calls": []}


def prime(text: str) -> dict[str, Any]:
    """Classify + warm caches now, while he is still speaking."""
    got = classify_partial(text)
    warmed: list[str] = []
    for mod_name, fn_name in got.pop("_warm_calls", []):
        try:
            mod = __import__(mod_name, fromlist=[fn_name])
            getattr(mod, fn_name)()
            warmed.append(f"{mod_name.rsplit('.', 1)[-1]}.{fn_name}")
        except Exception:
            continue
    got["warmed"] = warmed
    got["ok"] = True
    return got
