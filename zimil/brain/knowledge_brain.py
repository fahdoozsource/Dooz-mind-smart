"""Record 50 (owner vision): ZiMiL's own mind, growing from its data.

The owner's long-term plan, said plainly: ZiMiL should increasingly
answer from ITS OWN verified knowledge — rules, lessons and saved
data — without needing an external model for everything. This module
is the first real step: ``answer_from_knowledge`` searches the
VERIFIED lessons (never candidates, never guesses) and, only on a
strong match, composes an answer purely from what ZiMiL itself has
stored and verified — citing the lesson it came from.

Honesty note (kept in code so nobody oversells it): this is a
knowledge-first expert layer, not a trained-from-scratch neural
model. Every verified lesson added makes it stronger; deep open
reasoning about brand-new topics still uses a model (cloud key, or a
local Qwen via Ollama). The direction is exactly the owner's: the
more verified data ZiMiL holds, the less it needs anyone else.
"""

from __future__ import annotations

import re
from typing import Any

_STOP = {
    "في", "من", "على", "الى", "إلى", "عن", "ما", "ماذا", "كيف", "لماذا",
    "هل", "هو", "هي", "كان", "يكون", "ايه", "إيه", "ليه", "ازاي", "عايز",
    "عاوز", "قول", "قولي", "قل", "يا", "زميل", "ذاكرتك", "عندك", "عندي",
    "اللي", "التي", "الذي", "ده", "دي", "دو", "كده", "كدا", "هو", "انا",
    "انت", "احنا", "مع", "بعد", "قبل", "لما", "لو", "ان", "إن", "أن",
}


def _norm(text: str) -> str:
    """Arabic-tolerant normalization (same spirit as the chat layer):
    diacritics/tatweel off, ة→ه, ى→ي — الياء والألف المقصورة واحد."""
    t = str(text or "")
    t = re.sub(r"[ً-ٰٟ]", "", t)
    t = t.replace("ـ", "")
    t = t.translate(str.maketrans("ةإأآٱ", "هاااا"))
    t = t.replace("ى", "ي")
    return " ".join(t.split()).lower()


def _tokens(text: str) -> set[str]:
    return {w for w in _norm(text).split() if len(w) >= 3 and w not in _STOP}


_SEARCH_CACHE: dict[tuple, tuple[Any, ...]] = {}


def _mem_stamp(mem: Any) -> tuple:
    """Fingerprint of the memory DB (path + mtime + size) so cached
    searches invalidate the moment a new lesson lands (Record 51:
    the owner's «بسرعة فائقة» — repeat questions answer instantly
    from the cache, fresh lessons always visible)."""
    path = getattr(mem, "_path", None) or getattr(mem, "db_path", None)
    try:
        from pathlib import Path as _P

        st = _P(str(path)).stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except Exception:
        return (id(mem),)


def search_verified(question: str, mem: Any, *, limit: int = 5) -> list[dict[str, Any]]:
    """Cached verified-lesson search (same results as mem.search_lessons
    filtered to verified, minus the repeated DB hit)."""
    if mem is None:
        return []
    key = (_mem_stamp(mem), _norm(question), limit)
    hit = _SEARCH_CACHE.get(key)
    if hit is not None:
        return list(hit)
    try:
        rows = list(mem.search_lessons(question, limit=limit) or [])
    except Exception:
        return []
    rows = [r for r in rows if str(r.get("status") or "verified") == "verified"]
    if len(_SEARCH_CACHE) > 256:
        _SEARCH_CACHE.clear()
    _SEARCH_CACHE[key] = tuple(rows)
    return rows


def answer_from_knowledge(question: str, mem: Any, *, min_overlap: float = 0.6,
                          limit: int = 5) -> dict[str, Any] | None:
    """Answer purely from ZiMiL's own VERIFIED lessons, or None.

    A lesson qualifies only on a strong token overlap with the
    question (or the lesson title appearing inside the question).
    Nothing is invented: no match → None, and the caller falls back
    to the normal model path (or says so honestly)."""
    q_norm = _norm(question)
    q_toks = _tokens(question)
    if not q_norm or not q_toks or mem is None:
        return None
    lessons = search_verified(question, mem, limit=limit)
    if not lessons:
        try:
            lessons = list(mem.search_lessons(question, limit=limit) or [])
        except Exception:
            return None
    best: dict[str, Any] | None = None
    best_score = 0.0
    for ls in lessons:
        if str(ls.get("status") or "verified") != "verified":
            continue
        title = str(ls.get("title") or ls.get("root_cause") or "")
        hay = _norm(f"{title} {ls.get('root_cause') or ''} "
                    f"{ls.get('fix') or ''} {ls.get('body') or ''}")
        overlap = len(q_toks & set(hay.split())) / max(1, len(q_toks))
        if title and _norm(title) in q_norm:
            overlap = max(overlap, 0.95)
        if overlap > best_score:
            best_score = overlap
            best = ls
    if best is None or best_score < min_overlap:
        return None
    title = str(best.get("title") or best.get("root_cause") or "درس موثّق")
    fix = " ".join(str(best.get("fix") or best.get("body") or "").split())[:600]
    cause = " ".join(str(best.get("root_cause") or "").split())[:300]
    payload = best.get("payload") if isinstance(best.get("payload"), dict) else {}
    source = str(best.get("source_url") or payload.get("source_url") or "").strip()
    parts = [f"📚 من ذاكرتي الموثّقة عندي (من غير أي نموذج — ده جوابي من اللي اتعلمته وحفظته):",
             f"• «{title}»"]
    if cause:
        parts.append(f"• السبب/الملخص: {cause}")
    if fix:
        parts.append(f"• التفاصيل: {fix}")
    if source:
        parts.append(f"• المصدر الموثّق: {source}")
    parts.append("• لو عايز أبحثلك في مصادر جديدة وأتعلمها قولي «ابحث واتعلّم عن ...».")
    return {"ok": True, "from_memory_only": True, "score": round(best_score, 2),
            "lesson_id": best.get("id"), "title": title,
            "answer_ar": "\n".join(parts)}
