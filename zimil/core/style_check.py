"""Record 38: AI-pattern analysis for texts (writing style audit).

ZiMiL analyzes any text (its own replies, user drafts, prompts, translations)
for the statistical fingerprints typical of machine writing — filler
transitions, uniform sentence length, list over-density, repetitive openers,
generic praise phrases — and returns a naturalness score with concrete,
actionable fixes in Arabic. It only ANALYZES and suggests; the rewrite is
done by the model/human using those suggestions (honest, no fake promise of
"undetectable")."""

from __future__ import annotations

import re
from typing import Any

_CLICHES_AR = (
    "في الختام", "من الجدير بالذكر", "تجدر الإشارة", "علاوة على ذلك", "بالإضافة إلى ذلك",
    "من ناحية أخرى", "على الجانب الآخر", "في هذا السياق", "يُعدّ", "يعتبر من",
    "ولا شك", "بكل تأكيد", "من المهم ملاحظة", "في عالم اليوم", "مع تطور",
    "لا يقتصر على", "بل يمتد", "وفي الختام",
)
_CLICHES_EN = (
    "in conclusion", "it's important to note", "it is worth noting", "furthermore",
    "moreover", "additionally", "on the other hand", "in today's world", "delve",
    "furthermore,", "nevertheless", "in summary", "as mentioned earlier",
    "plays a crucial role", "a wide range of", "in the realm of",
)
_ROBOT_OPENERS = ("وفي البداية", "أولاً", "ثانياً", "ثالثاً", "أخيراً", "first,", "second,", "finally,")


def _sentences(text: str) -> list[str]:
    parts = re.split(r"[.!?؟\n]+", str(text or ""))
    return [p.strip() for p in parts if len(p.strip()) >= 3]


def analyze_ai_patterns(text: str) -> dict[str, Any]:
    """Deterministic style audit: naturalness 0-100 + signals + fixes."""
    s = str(text or "")
    low = s.lower()
    signals: list[dict[str, str]] = []
    fixes: list[str] = []

    hits_ar = [c for c in _CLICHES_AR if c in s]
    hits_en = [c for c in _CLICHES_EN if c in low]
    # Count OCCURRENCES (repetition is the real machine tell), not just kinds.
    occ_ar = sum(s.count(c) for c in _CLICHES_AR)
    occ_en = sum(low.count(c) for c in _CLICHES_EN)
    total_cliches = occ_ar + occ_en
    if total_cliches:
        signals.append({"signal": f"عبارات حشو آلية ({total_cliches} مرة)", "detail": "، ".join((hits_ar + hits_en)[:6])})
        fixes.append("احذف عبارات الحشو (في الختام/من الجدير بالذكر/in conclusion…) وابدأ بالمعلومة مباشرة.")

    sents = _sentences(s)
    if len(sents) >= 4:
        lens = [len(x.split()) for x in sents]
        mean = sum(lens) / len(lens)
        var = (sum((x - mean) ** 2 for x in lens) / len(lens)) ** 0.5 if lens else 0
        cv = (var / mean) if mean else 0
        if cv < 0.35:
            signals.append({"signal": "جمل موحدة الطول بشكل آلي", "detail": f"متوسط {mean:.0f} كلمة بانحراف قليل جداً ({var:.1f})."})
            fixes.append("نوّع طول الجمل: جملة قصيرة قوية، وبعدها جملة أطول تشرح — الإيقاع البشري مش منتظم.")
        openers = [x.split()[0] for x in sents if x.split()]
        repeated = [o for o in set(openers) if openers.count(o) >= 3]
        if repeated:
            signals.append({"signal": "بدايات جمل مكررة", "detail": "، ".join(repeated[:4])})
            fixes.append("غيّر بداية بعض الجمل (ضمير، ظرف، سؤال) بدل تكرار نفس الافتتاحية.")
    robot_openers = [o for o in _ROBOT_OPENERS if o in low]
    if len(robot_openers) >= 3:
        signals.append({"signal": "ترقيم آلي صريح (أولاً/ثانياً/أخيراً)", "detail": "، ".join(robot_openers)})
        fixes.append("سيّح الترقيم في فقرات طبيعية، أو خلّيه لو القائمة فعلاً إجرائية.")

    bullet_lines = sum(1 for ln in s.splitlines() if re.match(r"\s*([-*•]|\d+[.)])\s", ln))
    total_lines = max(1, len([ln for ln in s.splitlines() if ln.strip()]))
    if bullet_lines >= 4 and bullet_lines / total_lines > 0.5:
        signals.append({"signal": "قوائم كثيفة", "detail": f"{bullet_lines} سطر قائمة من {total_lines} سطر."})
        fixes.append("حوّل جزءاً من القوائم لفقرة حوارية — البشر بيخلطوا، والآلات بتعدّد بس.")

    emoji = len(re.findall(r"[\U0001F300-\U0001FAFF☀-➿]", s))
    if emoji >= 6:
        signals.append({"signal": "إيموجي زائد", "detail": f"{emoji} إيموجي."})
        fixes.append("Let the words carry it: قلّل الإيموجي للي له وظيفة فعلاً.")

    adverbs = len(re.findall(r"\b(جداً|للغاية|بشكل كبير|really|very|extremely|incredibly)\b", low))
    if adverbs >= 4:
        signals.append({"signal": "مبالغات لفظية متكررة", "detail": f"{adverbs} مرة."})
        fixes.append("بدّل المبالغة بدليل: رقم أو مثال بدل «جداً» و«للغاية».")

    penalty = min(50, total_cliches * 7) + (18 if any(x["signal"].startswith("جمل موحدة") for x in signals) else 0) \
        + (10 if any(x["signal"].startswith("بدايات") for x in signals) else 0) \
        + (8 if any(x["signal"].startswith("ترقيم آلي") for x in signals) else 0) \
        + (10 if any(x["signal"].startswith("قوائم") for x in signals) else 0) \
        + (6 if any(x["signal"].startswith("إيموجي") for x in signals) else 0) \
        + (8 if any(x["signal"].startswith("مبالغات") for x in signals) else 0)
    naturalness = int(max(0, min(100, 100 - penalty)))

    if naturalness >= 85:
        verdict = "النص طبيعي الإيقاع — لمحات آلية قليلة جداً."
    elif naturalness >= 65:
        verdict = "طبيعي في الغالب مع لمسات آلية بسيطة — الإصلاحات بالأعلى هتكفي."
    elif naturalness >= 40:
        verdict = "بصمة آلية واضحة في الإيقاع والعبارات — محتاج إعادة صياغة بشرية الأسلوب."
    else:
        verdict = "بصمة آلية قوية جداً — أعد الكتابة بجمل متنوعة وحذف حشو كامل."

    return {
        "ok": True,
        "naturalness_pct": naturalness,
        "word_count": len(re.findall(r"\S+", s)),
        "sentence_count": len(sents),
        "signals": signals,
        "fixes": fixes,
        "verdict": verdict,
        "note": "التحليل إحصائي للأسلوب (إيقاع وعبارات وبنية) — مش حكم على المؤلف. إعادة الصياغة الطبيعية بتتم بنفس المعنى بأسلوب بشري متنوع.",
    }
