"""ZiMiL v2.4.3 Supercharged Deep Thinking & Local-First Reasoning Engine (`deep_thinker.py`).

Makes ZiMiL genuinely smarter at **thinking, analysis, learning, recall & problem-solving**:
1) **Local-Vault-First (0 API!)**: checks `knowledge_autopilot.py` verified memory BEFORE calling
   any external model — faster, private, offline-ready & saves quota!
2) **Structured Decomposition**: breaks any complex question into clear analytical angles:
   - Core Question & Goal
   - Verified Local Facts vs. Assumptions to Check
   - Risks / Edge Cases / Trade-offs
   - 2–3 Actionable Paths (fastest / safest / strongest)
3) **Optional Live LLM Deep Pass** (when `router` is supplied & online) + **Honest Confidence**
   (capped <= 0.95 — never fakes 100% certainty!).
4) **Self-Learning Loop**: verified high-value findings stay eligible for `knowledge_autopilot.py`
   (strict `>= 90%` auto-save / `< 90%` owner approval).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from zimil.memory.knowledge_autopilot import lookup_local_knowledge

_RISK_HINTS = {
    "كود": ("حالات حدية (فارغ/سالب/تكرار)", "اختبارات آلية قبل التسليم"),
    "مشروع": ("التكلفة والاستضافة والصيانة", "ابدأ بنسخة MVP صغيرة ثم طوّر"),
    "قانون": ("مراجعة محامٍ مرخّص قبل التوقيع", "التوعية هنا إرشادية وليست استشارة قضائية"),
    "فلوس": ("التدفق النقدي والمخاطرة", "قسّم الميزانية وجرّب بمبلغ صغير أولاً"),
    "موبايل": ("البطارية والرام وأذونات Android", "اختبر الوضع الخفيف على أجهزة أضعف"),
    "أمان": ("تسريب المفاتيح أو الهندسة الاجتماعية", "طبّق أقل صلاحية (least privilege) وموافقة صريحة"),
}


def _extract_subquestions(question: str) -> list[str]:
    q = str(question or "").strip()
    parts = [p.strip() for p in re.split(r"[؟?،,؛;]+", q) if len(p.strip()) >= 4]
    base = [f"ما الهدف الحقيقي والمقياس الواضح للنجاح في: «{q[:90]}»؟"]
    if len(parts) > 1:
        base.extend(f"تفصيلة فرعية: {p[:80]}" for p in parts[:3])
    else:
        base.extend([
            "ما الحقائق المؤكدة لدينا الآن وما الافتراضات اللي محتاجين نتأكد منها؟",
            "إيه أسرع حل آمن وإيه الحل الأقوى على المدى الطويل؟",
        ])
    return base[:4]


def deep_analyze(
    question: str,
    *,
    db_path: Path,
    router: Any = None,
    ctx: Any = None,
) -> dict[str, Any]:
    """Run structured local-first deep thinking (+ optional LLM synthesis when connected)."""
    q = str(question or "").strip()
    if not q:
        raise ValueError("اكتب السؤال أو المشكلة اللي عايز ZiMiL يفكّر فيها بعمق.")

    # 1) Check verified local vault FIRST (0 API cost!)
    local = lookup_local_knowledge(db_path, q, limit=5)
    hits = local.get("hits") or []

    # 2) Decompose into sub-questions + risks/edge cases
    subqs = _extract_subquestions(q)
    q_low = q.lower()
    risks: list[str] = []
    for kw, (risk, mit) in _RISK_HINTS.items():
        if kw in q_low:
            risks.append(f"مخاطرة ({kw}): {risk} — الحل: {mit}")
    if not risks:
        risks.append("مخاطرة عامة: افتراض صحة أول فكرة بدون تحقق — الحل: قارن خيارين على الأقل وجرّب عملياً.")

    paths = [
        {"name": "أسرع مسار آمن", "desc": "ابدأ بأبسط نسخة عملية تحل أصل المشكلة بدون تعقيد أو تكلفة."},
        {"name": "أقوى مسار مستدام", "desc": "صمّم وحدات منفصلة مع توثيق واختبار وتحديث تدريجي للمعرفة."},
    ]

    # 3) Optional live LLM synthesis when router & context are provided
    synthesis = ""
    used_llm = False
    if router is not None and ctx is not None:
        vault_ctx = "\n".join(f"- [{h['topic']}] {h['claim']} ({h['source']})" for h in hits) or "لا توجد حقائق محلية مطابقة."
        prompt = (
            "حلّل السؤال التالي بمنهجية عميقة ومختصرة في 4 نقاط: "
            "(1) الخلاصة المباشرة، (2) الحقائق vs الافتراضات، (3) المخاطر والحالات الحدية، (4) خطوة عملية واحدة الآن.\n"
            f"ذاكرة محلية موثّقة (اعتمد عليها أولاً):\n{vault_ctx}\n\n"
            f"السؤال: {q}"
        )
        try:
            res = router.generate([{"role": "user", "content": prompt}], prompt, ctx, allow_cache=True)
            synthesis = str(res.get("reply") or "").strip()
            used_llm = bool(synthesis and res.get("source") != "demo-local")
        except Exception:
            synthesis = ""

    # Honest confidence (capped <= 0.95 — never fakes 100%!)
    conf = 0.58 + (0.18 if hits else 0.0) + (0.14 if used_llm else 0.0)
    conf = round(min(0.95, conf), 2)

    return {
        "ok": True,
        "question": q,
        "thinker": "القبطان + المِستر + مرصاد (تحليل متعدد الزوايا)",
        "api_saved": bool(hits and not used_llm),
        "used_llm": used_llm,
        "local_facts": hits,
        "sub_questions": subqs,
        "risks_and_checks": risks,
        "paths": paths,
        "synthesis": synthesis,
        "confidence": conf,
        "honest_note": "نسبة الثقة مبنية فعلياً على توفر حقائق موثّقة محلياً ونتيجة التحليل (لا ندّعي 100% وهمية).",
    }
