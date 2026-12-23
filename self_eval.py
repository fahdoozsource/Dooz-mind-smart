"""Zimil Ai v2.6.0 Local Self-Eval Rubric (`self_eval.py`):
Fast, zero-quota deterministic quality check on any (question, reply) pair:
- Coverage: did the reply address the key question words?
- Evidence/Honesty: flags fake/absolute certainty claims (e.g. "200%", "مضمون 100%").
- Actionability: checks for clear steps, structured guidance, or next action.
Returns a 0..100 score, Arabic grade, flags, and a 1-tap `fix_prompt`.
"""

from __future__ import annotations

import re
from typing import Any

_STOP = {
    "في", "من", "على", "إلى", "عن", "مع", "هو", "هي", "ده", "دي", "إيه", "ليه", "إزاي", "هل",
    "عايز", "عاوز", "ممكن", "قولي", "قول", "لي", "انا", "أنا", "the", "and", "for", "how", "what", "why", "can", "you",
}
_OVERCLAIM_RE = re.compile(r"(200\s*%|100\s*%\s*(?:مضمون|أكيد|مؤكد|guaranteed)|مضمون\s*تماماً\s*بدون\s*أي)", re.I)
_STEP_RE = re.compile(r"(?:^|\n)\s*(?:\d+[.)]|[-•*]|\*\*|أولاً|الخطوة|Step\s+\d+)", re.I)


def _tokens(text: str) -> list[str]:
    raw = re.findall(r"[\u0600-\u06ffa-zA-Z0-9]{3,}", str(text or "").lower())
    return [t for t in raw if t not in _STOP]


def evaluate_reply(question: str, reply: str) -> dict[str, Any]:
    q_toks = list(dict.fromkeys(_tokens(question)))[:12]
    r_text = str(reply or "").strip()
    r_low = r_text.lower()
    flags: list[str] = []

    if len(r_text) < 20:
        return {
            "score": 25,
            "grade": "محتاج تحسين",
            "coverage_pct": 0,
            "evidence_ok": True,
            "actionable": False,
            "flags": ["الرد قصير جداً ومش كافي."],
            "fix_prompt": f"اشرح إجابة أوضح وأكثر تفصيلاً وخطوات عملية لسؤالي: {str(question or '')[:220]}",
        }

    # 1) Coverage
    if q_toks:
        hits = sum(1 for t in q_toks if t in r_low or t[:4] in r_low)
        cov = round(hits * 100.0 / len(q_toks))
    else:
        cov = 80
    if cov < 45:
        flags.append("في كلمات أساسية في السؤال متجاوبش عليها بوضوح.")

    # 2) Evidence / honesty
    overclaim = bool(_OVERCLAIM_RE.search(r_text))
    if overclaim:
        flags.append("الرد فيه جملة يقين مبالغ فيها (100% مضمون / 200%) — محتاج دقة أكثر.")

    # 3) Actionability / structure
    actionable = bool(_STEP_RE.search(r_text)) or len(r_text) >= 140
    if not actionable:
        flags.append("الرد ناقصه خطوات عملية مرقمة أو مثال واضح.")

    score = 0
    score += int(cov * 0.45)
    score += 30 if not overclaim else 10
    score += 25 if actionable else 10
    score = max(0, min(100, score))
    grade = "ممتاز" if score >= 80 else ("جيد" if score >= 60 else "محتاج تحسين")
    fix_prompt = ""
    if flags:
        fix_prompt = (
            f"راجع ردك السابق على: «{str(question or '')[:180]}» وأصلح النقاط دي فقط: "
            + " / ".join(flags)
            + " — مع خطوات عملية مرقمة وصادقة."
        )
    return {
        "score": score,
        "grade": grade,
        "coverage_pct": cov,
        "evidence_ok": not overclaim,
        "actionable": actionable,
        "flags": flags,
        "fix_prompt": fix_prompt,
    }
