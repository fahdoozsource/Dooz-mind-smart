"""ZiMiL v2.4.4 Cross-Model Dual Verification (`cross_verify.py`).

For hard or high-stakes questions, asks Provider A for a draft answer and Provider B
(an independent free model!) to critically audit facts, gaps, and logic — then reports
an HONEST agreement score (capped <= 0.95 — never fakes 100% certainty!).
"""

from __future__ import annotations

import re
from typing import Any, Callable


def _token_overlap(a: str, b: str) -> float:
    ta = {w for w in re.findall(r"[\w\u0600-\u06FF]{3,}", a.lower())}
    tb = {w for w in re.findall(r"[\w\u0600-\u06FF]{3,}", b.lower())}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, min(len(ta), len(tb)))


def verify_with_two_models(
    question: str,
    draft_reply: str,
    *,
    draft_source: str = "primary",
    reviewer_fn: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare a draft answer against an independent second-model audit honestly."""
    q = str(question or "").strip()
    d = str(draft_reply or "").strip()
    if not q or not d:
        return {"ok": False, "error": "مطلوب سؤال وإجابة أولية للمراجعة المزدوجة."}

    audit_prompt = (
        "أنت مدقّق مستقل. راجع الإجابة التالية على السؤال بحثاً عن أي خطأ علمي أو افتراض غير موثّق "
        "أو خطوة ناقصة. أعطني: (1) هل توافق أم تعترض جزئياً؟ (2) أهم تصحيح أو تحذير إن وجد.\n"
        f"السؤال: {q}\n"
        f"الإجابة الأولية ({draft_source}): {d[:1200]}"
    )

    if reviewer_fn is None:
        # Honest offline structural check (clearly labeled single-engine!)
        has_hedges = any(w in d for w in ("قد", "ممكن", "غالباً", "مبدئياً", "اختبار", "تحقق"))
        has_digits = bool(re.search(r"\d", d))
        conf = round(min(0.72, 0.56 + (0.08 if has_hedges else 0.0) + (0.06 if has_digits else 0.0)), 2)
        return {
            "ok": True,
            "dual_model": False,
            "draft_source": draft_source,
            "reviewer_source": "offline-heuristic",
            "agreement_score": conf,
            "verdict": "single-pass",
            "review_note": "فحص منطقي أوفلاين فقط (لا يوجد مزود ثانٍ متصل الآن) — اربط مزودين مجانيين مثل Gemini وGroq للتدقيق المزدوج الحقيقي.",
        }

    try:
        rev = reviewer_fn(audit_prompt) or {}
    except Exception as exc:
        return {
            "ok": True,
            "dual_model": False,
            "draft_source": draft_source,
            "reviewer_source": "error",
            "agreement_score": 0.55,
            "verdict": "reviewer-unavailable",
            "review_note": f"تعذر تشغيل المراجع المستقل مؤقتاً: {str(exc)[:120]}",
        }

    rev_text = str(rev.get("reply") or "").strip()
    rev_src = str(rev.get("source") or "secondary")
    if not rev_text:
        return {
            "ok": True,
            "dual_model": False,
            "draft_source": draft_source,
            "reviewer_source": rev_src,
            "agreement_score": 0.58,
            "verdict": "empty-review",
            "review_note": "المراجع لم يُرجع نصاً — اعتمد على التحقق اليدوي.",
        }

    disagreement_cues = ("خطأ", "غير صحيح", "اعترض", "انتبه", "تحذير", "ناقص", "wrong", "incorrect", "disagree")
    flagged = any(c in rev_text.lower() for c in disagreement_cues)
    overlap = _token_overlap(d, rev_text)
    raw = (0.70 if not flagged else 0.48) + 0.25 * overlap
    score = round(min(0.95, max(0.30, raw)), 2)

    return {
        "ok": True,
        "dual_model": True,
        "draft_source": draft_source,
        "reviewer_source": rev_src,
        "agreement_score": score,
        "verdict": "conflict-flagged" if flagged else "aligned",
        "review_note": rev_text[:900],
        "honest_note": "النسبة مبنية فعلياً على مقارنة رد نموذجين مستقلين (لا ندّعي 100% أبداً).",
    }
