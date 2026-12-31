"""Record 52 (owner): the HUMANLIKE analyst — catching AI tells.

The owner's standing order: nothing ZiMiL makes should LOOK machine-made.
Designs that all look alike, uniform dashes-and-bullets writing, the same
connectors in every other sentence, reply templates — all of it reads as
"AI work" and must be caught and reworked until it reads human: varied,
specific, a little uneven the way people actually write and build.

This module is the deterministic first line of that defense:
- Known Arabic + English AI-writing tells (connectors, superlatives,
  filler phrases) with plain replacements.
- Structure tells: em-dash overload, bullet-only layout, suspiciously
  uniform sentence lengths, repeated sentence openings.
- Light code tells: comment flooding, generic-name monotony.
- A design checklist (the design reviewer agent works it visually —
  this text layer never pretends to see pixels).

`humanize` applies only safe textual fixes and reports honestly what it
changed and what still needs a human/agent rewrite. Scores are a
heuristic gauge for triage, not proof of anything.
"""

from __future__ import annotations

import re
from typing import Any

# (needle, tell_ar, replacement) — Arabic AI-writing tells.
_AR_TELLS: tuple[tuple[str, str, str], ...] = (
    ("بالإضافة إلى ذلك", "وصلة إضافية رسمية متكررة («بالإضافة إلى ذلك»)", "وكمان"),
    ("بالإضافه إلى ذلك", "وصلة إضافية رسمية متكررة («بالإضافة إلى ذلك»)", "وكمان"),
    ("علاوة على ذلك", "وصلة رسمية متكررة («علاوة على ذلك»)", "غير كده"),
    ("من المهم ملاحظة", "حشو رسمي («من المهم ملاحظة»)", ""),
    ("تجدر الإشارة إلى", "حشو رسمي («تجدر الإشارة إلى»)", ""),
    ("في الختام", "خاتمة قالبية («في الختام»)", "في الآخر"),
    ("في النهاية،", "خاتمة قالبية متكررة", "في الآخر،"),
    ("لا شك أن", "تأكيد قالبي («لا شك أن»)", ""),
    ("يُعدّ", "صياغة رسمية متكررة («يُعدّ»)", "بيبقى"),
    ("يُعتبر", "صياغة رسمية متكررة («يُعتبر»)", "بنعتبره"),
    ("مذهل", "مبالغة تسويقية («مذهل»)", "حلو فعلًا"),
    ("رائع", "مبالغة تسويقية («رائع»)", "كويس"),
    ("لا يُصدق", "مبالغة تسويقية («لا يُصدق»)", "مش طبيعي"),
    ("خارق", "مبالغة تسويقية («خارق»)", "سريع جدًا"),
    ("ثوري", "مبالغة تسويقية («ثوري»)", "جديد"),
    ("شاهدًا على", "استعارة قالبيّة («شاهدًا على»)", "دليل على"),
    ("في عالم اليوم", "افتتاحية قالبيّة («في عالم اليوم»)", "دلوقتي"),
    ("عندما يتعلق الأمر بـ", "افتتاحية قالبيّة («عندما يتعلق الأمر»)", "لو جينا لـ"),
    ("من ناحية أخرى", "وصلة قالبية («من ناحية أخرى»)", "بس برضو"),
)

# (needle_lower, tell_ar, replacement)
_EN_TELLS: tuple[tuple[str, str, str], ...] = (
    ("delve", "English AI favorite («delve»)", "look at"),
    ("tapestry", "metaphor cliché («tapestry»)", "mix"),
    ("moreover", "English connector tell («moreover»)", "also"),
    ("furthermore", "English connector tell («furthermore»)", "also"),
    ("in conclusion", "template ending («in conclusion»)", "in short"),
    ("it's important to note", "filler («it's important to note»)", ""),
    ("it is important to note", "filler («it is important to note»)", ""),
    ("plays a crucial role", "filler («plays a crucial role»)", "matters"),
    ("plays a pivotal role", "filler («plays a pivotal role»)", "matters"),
    ("testament to", "metaphor cliché («testament to»)", "proof of"),
    ("ever-evolving", "buzzword («ever-evolving»)", "changing"),
    ("cutting-edge", "buzzword («cutting-edge»)", "new"),
    ("leverage", "corporate buzzword («leverage»)", "use"),
    ("unlock", "marketing verb («unlock»)", "get"),
)

_GENERIC_CODE_NAMES = ("data", "result", "temp", "value", "item", "thing", "stuff")

DESIGN_CHECKLIST_AR: tuple[str, ...] = (
    "هل التصميم شبه قوالب جاهزة منتشرة (نفس التدرّج البنفسجي ونفس ترتيب العناصر)؟ غيّر الباليتة والترتيب حسب نوع المشروع.",
    "هل الألوان والخطوط مختارة لسبب واضح للمشروع ده بعينه، ولا هي الافتراضي المتكرر؟",
    "هل في عنصر واحد على الأقل مميز وشخصي للمشروع (شكل/أيقونة/حركة) بدل نسخ عامة؟",
    "هل المسافات والأحجام متنوعة وطبيعية، ولا كل حاجة على شبكة واحدة مملة؟",
    "هل الكلام في الواجهة مكتوب بصوت بشري مشخص (مش فقرات إعلانية قالبية)؟",
    "قارن بمشروع سابق: لو التصميمين يتبدلوا من غير ما حد يلاحظ، التصميم لسه قالبي.",
)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"[.!?؟\n]+", str(text or ""))
    return [p.strip() for p in parts if p and p.strip()]


def analyze_humanlike(text: str, *, kind: str = "writing") -> dict[str, Any]:
    """Score how human the text reads (100 = clean) + the tells found."""
    t = str(text or "")
    kind = str(kind or "writing").strip().lower()
    tells: list[dict[str, Any]] = []

    def _add(tell_ar: str, count: int, fix_ar: str) -> None:
        tells.append({"tell_ar": tell_ar, "count": int(count), "fix_ar": fix_ar})

    low = t.lower()
    for needle, tell_ar, repl in _AR_TELLS:
        c = t.count(needle)
        if c:
            _add(tell_ar, c, f"استبدلها بـ«{repl}»" if repl else "احذفها وابدأ الجملة بالمقصود على طول")
    for needle, tell_ar, repl in _EN_TELLS:
        c = low.count(needle)
        if c:
            _add(tell_ar, c, f"استبدلها بـ«{repl}»" if repl else "احذفها وابدأ بالمقصود على طول")

    # Structure tells.
    em_dashes = t.count("—")
    if em_dashes > 3:
        _add("شرطات طويلة (—) كتير أوي في النص كله", em_dashes,
             "حوّل أغلبها لفاصلات أو عدّل الصياغة؛ خلي الشرطة الطويلة لحالات قليلة بس")
    lines = [ln for ln in t.splitlines() if ln.strip()]
    bullet_lines = [ln for ln in lines if ln.strip().startswith(("- ", "* ", "• "))]
    if len(lines) >= 6 and len(bullet_lines) >= max(4, int(len(lines) * 0.6)):
        _add("النص كله نقط وبنود بشكل موحّد", len(bullet_lines),
             "حوّل جزءًا لفقرة طبيعية، وسيب النقط للحاجات اللي فعلًا قائمة")
    sents = _sentences(t)
    if len(sents) >= 5:
        lens = [len(s.split()) for s in sents]
        mean = sum(lens) / len(lens)
        if mean > 0:
            var = (sum((x - mean) ** 2 for x in lens) / len(lens)) ** 0.5
            if (var / mean) < 0.22:
                _add("أطوال الجمل شبه متطابقة — إيقاع آلة مش إنسان", len(sents),
                     "قصّر جملة وطوّل التانية؛ الإنسان بيكتب بإيقاع متفاوت")
        openings: dict[str, int] = {}
        for s in sents:
            first = s.split()[0].strip("،.:") if s.split() else ""
            if first:
                openings[first] = openings.get(first, 0) + 1
        repeated = {k: v for k, v in openings.items() if v >= 3}
        if repeated:
            top = max(repeated.items(), key=lambda kv: kv[1])
            _add(f"جمل كتير بتبدأ بنفس الكلمة («{top[0]}» ×{top[1]})", top[1],
                 "نوّع بدايات الجمل زي ما الإنسان بيعمل")

    if kind == "code":
        code_lines = [ln for ln in lines if not ln.strip().startswith(("#", "//", "/*", "*"))]
        comment_lines = [ln for ln in lines if ln.strip().startswith(("#", "//"))]
        if lines and len(comment_lines) > max(3, int(len(lines) * 0.35)):
            _add("تعليقات الكود أكتر من اللازم — طابع مولّد آلي", len(comment_lines),
                 "سيب التعليقات للي فعلًا محتاج شرح، وشيل اللي بيشرح البديهي")
        words = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", t)
        generic = sum(1 for w in words if w.lower() in _GENERIC_CODE_NAMES)
        if words and generic / len(words) > 0.18:
            _add("أسماء عامة متكررة (data/result/temp…) بدل أسماء من معنى الكود", generic,
                 "سمّي المتغيرات على معناها الحقيقي في المشروع ده")

    score = 100
    for tl in tells:
        score -= 9 if tl["count"] >= 3 else 6
    score = max(0, min(100, score))
    verdict = ("شكله بشري ونضيف" if score >= 85 else
               "فيه علامات آلة ملحوظة — محتاج تعديل" if score >= 55 else
               "باين أوي إنه شغل آلة — محتاج إعادة صياغة بشرية")
    out: dict[str, Any] = {
        "ok": True,
        "kind": kind,
        "human_score": score,
        "verdict_ar": verdict,
        "tells": tells,
    }
    if kind == "design":
        out["design_checklist_ar"] = list(DESIGN_CHECKLIST_AR)
        out["note_ar"] = ("الطبقة النصية دي بتفحص الكلام المرافق للتصميم؛ فحص الشكل نفسه "
                          "بيتعمل بلقطات الشاشة من أداة فحص التصميم ومراجعه.")
    return out


def humanize(text: str, *, kind: str = "writing") -> dict[str, Any]:
    """Apply the safe textual fixes and report before/after honestly."""
    t = str(text or "")
    before = analyze_humanlike(t, kind=kind)
    revised = t
    for needle, _tell, repl in _AR_TELLS:
        if needle in revised:
            revised = revised.replace(needle, repl)
    low_map = {n: r for n, _t, r in _EN_TELLS}
    for needle in sorted(low_map, key=len, reverse=True):
        repl = low_map[needle]
        revised = re.sub(re.escape(needle), repl if repl else "", revised, flags=re.I)
    if revised.count("—") > 3:
        revised = revised.replace(" — ", "، ")
    revised = re.sub(r"([ًٌٍ])اا", r"\1ا", revised)  # tanween + leftover alif
    revised = re.sub(r"[ \t]{2,}", " ", revised)
    revised = re.sub(r"\n{3,}", "\n\n", revised).strip()
    # Re-attach a capital after sentence starts broken by filler removal.
    revised = re.sub(r"(^|\.\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), revised)
    after = analyze_humanlike(revised, kind=kind)
    applied = [tl["tell_ar"] for tl in before["tells"]
               if any(tl["tell_ar"] == ot["tell_ar"] and ot["count"] < tl["count"]
                      for ot in after["tells"]) or
               not any(tl["tell_ar"] == ot["tell_ar"] for ot in after["tells"])]
    return {
        "ok": True,
        "kind": kind,
        "score_before": before["human_score"],
        "score_after": after["human_score"],
        "verdict_before_ar": before["verdict_ar"],
        "verdict_after_ar": after["verdict_ar"],
        "tells_before": before["tells"],
        "tells_remaining": after["tells"],
        "applied_ar": applied,
        "revised_text": revised,
        "note_ar": ("التصحيحات النصية الآمنة اتطبّقت؛ العلامات الباقية (إيقاع/بنية) "
                    "محتاجة إعادة صياغة من الوكيل نفسه مش استبدالات جاهزة."),
    }
