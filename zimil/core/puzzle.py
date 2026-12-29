"""Record 38: puzzle breaker — decomposes any hard puzzle into typed pieces
(unknowns, constraints, strategy) so the model solves systematically instead
of guessing. Deterministic extraction only; the solving itself is done by
the reasoning model following the returned plan."""

from __future__ import annotations

import ast
import operator
import re
from typing import Any

from zimil.core.router_text_utils import normalize_digits

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_CONSTRAINT_WORDS = (
    "أكبر", "أصغر", "يساوي", "مجموع", "الفرق", "ضعف", "نصف", "ثلث", "ربع",
    "قبل", "بعد", "بين", "كل ", "دايماً", "أبداً", "ممنوع", "لازم",
    "greater", "less", "equal", "sum", "difference", "twice", "half", "must", "never", "before", "after",
)
_TYPE_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("أرقام وتسلسل", ("تسلسل", "العدد التالي", "sequence", "next number", "pattern", "نمط")),
    ("معادلة/جبر", ("معادلة", "equation", "س = ", "x=", "أوجد قيمة", "solve for")),
    ("منطق وقيود", ("لغز", "puzzle", "logic", "منطق", "صح أم خطأ", "كل الكاذبين", "knight")),
    ("كلمات وحروف", ("كلمة", "حروف", "word", "letters", "anagram", "مترادف")),
    ("هندسة وأشكال", ("مثلث", "مربع", "دائرة", "triangle", "circle", "مساحة", "محيط")),
    ("احتمالات", ("احتمال", "probability", "chance", "%", "نسبة")),
]


def _safe_eval_arith(expr: str) -> float | None:
    """Evaluate a pure arithmetic expression (no names/calls) safely."""
    expr = normalize_digits(str(expr or "")).strip()
    if not expr or not re.fullmatch(r"[\d\s.+\-*/()]+", expr):
        return None
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def _ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -_ev(node.operand)
        raise ValueError("unsupported")

    try:
        return _ev(ast.parse(expr, mode="eval"))
    except Exception:
        return None


def break_puzzle(puzzle: str, candidate: str | None = None) -> dict[str, Any]:
    """Decompose a puzzle: type, numbers, constraints, unknowns, strategy,
    and (when a candidate answer is given) its arithmetic value/check."""
    text = normalize_digits(str(puzzle or "")).strip()
    low = text.lower()
    ptype = "عام (تحليل بنيوي)"
    for name, hints in _TYPE_HINTS:
        if any(h.lower() in low for h in hints):
            ptype = name
            break
    numbers = _NUMBER_RE.findall(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    constraints = [ln[:200] for ln in lines if any(w.lower() in ln.lower() for w in _CONSTRAINT_WORDS)][:12]
    if not constraints and lines:
        constraints = lines[:6]

    steps = [
        "1) اقرأ اللغز بهدوء وحدّد المطلوب بالظبط (إيه السؤال النهائي؟).",
        "2) استخرج المجهولات (المتغيرات) والقيم المعطاة وحطها في جدول صغير.",
        "3) اكتب كل قيد كمعادلة/شرط صريح بصيغة رياضية أو منطقية.",
        "4) تحقق من الاتساق: هل القيود كافية؟ هل فيه قيد مكرر أو متناقض بصرياً؟",
        "5) اختر استراتيجية: تجربة ممنهجة (حالات صغيرة) / عمل عكسي من المطلوب / استنزاف منطقي / بحث شامل صغير (brute force) عند قلة الحالات.",
        "6) حل خطوة خطوة مع التحقق العددي بعد كل خطوة (عوّض الناتج في القيود الأصلية).",
        "7) لو الناتج غير منطقي (سالب حيث مستحيل، خارج النطاق) ارجع للخطوة 3 — غالباً قيد اتساب أو فهم غلط.",
    ]

    result: dict[str, Any] = {
        "ok": True,
        "type": ptype,
        "numbers_found": numbers[:24],
        "constraints": constraints,
        "decomposition_steps": steps,
        "note": "التفكيك بيتم آلياً هنا، والحل النهائي بيتعمل بالاستدلال المنظم على نفس القطع — تحقق دايماً من التعويض في القيود الأصلية قبل التسليم.",
    }
    if candidate:
        cand = normalize_digits(str(candidate)).strip()
        val = _safe_eval_arith(cand)
        result["candidate"] = cand[:120]
        result["candidate_value"] = val
        result["candidate_check"] = (
            f"القيمة المحسوبة بأمان: {val}" if val is not None
            else "الإجابة المرشحة ليست تعبيراً حسابياً صافياً — تحقق منها منطقياً في القيود."
        )
    return result
