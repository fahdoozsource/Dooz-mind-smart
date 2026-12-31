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
import re
import threading
import time


_RESEARCH_MARKERS = (
    "ابحثلي عن", "ابحث عن", "دورلي على", "دور لي على", "هاتلي مصادر",
    "هات مصادر", "آخر أخبار", "اخر اخبار", "search for", "research", "search",
)
_RESEARCH_LOCK = threading.Lock()
_RESEARCH_CACHE: list[dict[str, Any]] = []
_RESEARCH_PENDING: set[str] = set()
_RESEARCH_LAST_SUBMIT: dict[str, float] = {}
_RESEARCH_TTL_SECONDS = 75.0


def _extract_research_query(raw: str) -> str:
    """Extract only explicit, sufficiently formed search requests from interim speech."""
    text = re.sub(r"^\\s*بقولك\\s*يا\\s*زميل[\\s،:؛-]*", "", str(raw or "").strip(), flags=re.IGNORECASE)
    low = text.casefold()
    found = [(low.find(marker), marker) for marker in _RESEARCH_MARKERS if low.find(marker) >= 0]
    if not found:
        return ""
    at, marker = min(found, key=lambda item: item[0])
    query = text[at + len(marker):].strip(" \\t،:؛-—.!؟")
    words = [word for word in re.split(r"\\s+", query) if len(word) > 1]
    return query[:180] if len(words) >= 3 and len(query) >= 10 else ""


def _research_tokens(value: str) -> set[str]:
    cleaned = re.sub(r"[^\\w\\s]", " ", str(value or "").casefold())
    stop = {"من", "في", "على", "عن", "الى", "إلى", "مع", "و", "the", "for", "and"}
    return {word for word in cleaned.split() if len(word) > 1 and word not in stop}


def _run_research_prefetch(query: str, owner_id: str) -> None:
    """Run read-only search off the request thread and keep a short owner-scoped cache."""
    try:
        from zimil.providers.providers_extra import safe_web_search
        result = safe_web_search(query, max_results=5, timeout=4)
        if not isinstance(result, dict) or not result.get("ok") or not result.get("results"):
            return
        with _RESEARCH_LOCK:
            _RESEARCH_CACHE.append({
                "owner_id": owner_id, "query": query,
                "tokens": _research_tokens(query), "result": result,
                "expires": time.monotonic() + _RESEARCH_TTL_SECONDS,
            })
            del _RESEARCH_CACHE[:-8]
    except Exception:
        return
    finally:
        with _RESEARCH_LOCK:
            _RESEARCH_PENDING.discard(owner_id)


def _schedule_research_prefetch(query: str, owner_id: str) -> str:
    owner = str(owner_id or "").strip()
    if not owner:
        return "owner_required"
    now = time.monotonic()
    tokens = _research_tokens(query)
    with _RESEARCH_LOCK:
        _RESEARCH_CACHE[:] = [item for item in _RESEARCH_CACHE if item["expires"] > now]
        if any(item["owner_id"] == owner and item["tokens"] == tokens for item in _RESEARCH_CACHE):
            return "cached"
        if owner in _RESEARCH_PENDING:
            return "busy"
        if now - _RESEARCH_LAST_SUBMIT.get(owner, 0.0) < 1.2:
            return "throttled"
        _RESEARCH_PENDING.add(owner)
        _RESEARCH_LAST_SUBMIT[owner] = now
    threading.Thread(
        target=_run_research_prefetch, args=(query, owner),
        name="zimil-voice-research-prefetch", daemon=True,
    ).start()
    return "started"


def take_cached_research(query: str, owner_id: str) -> dict[str, Any] | None:
    """Consume only a high-overlap prefetch belonging to the same owner account."""
    owner = str(owner_id or "").strip()
    tokens = _research_tokens(query)
    if not owner or len(tokens) < 3:
        return None
    now = time.monotonic()
    with _RESEARCH_LOCK:
        _RESEARCH_CACHE[:] = [item for item in _RESEARCH_CACHE if item["expires"] > now]
        best = None
        best_score = 0.0
        for item in _RESEARCH_CACHE:
            if item["owner_id"] != owner:
                continue
            overlap = len(tokens & item["tokens"])
            score = overlap / max(1, len(tokens | item["tokens"]))
            if overlap >= 3 and score >= 0.72 and score > best_score:
                best, best_score = item, score
        if best is None:
            return None
        _RESEARCH_CACHE.remove(best)
    result = dict(best["result"])
    result["prefetched"] = True
    result["prefetch_query"] = best["query"]
    return result


def _clear_research_cache() -> None:
    """Test helper; clear only the in-process prefetch state."""
    with _RESEARCH_LOCK:
        _RESEARCH_CACHE.clear()
        _RESEARCH_PENDING.clear()
        _RESEARCH_LAST_SUBMIT.clear()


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


def prime(text: str, owner_id: str = "owner") -> dict[str, Any]:
    """Classify, warm safe local caches, and prefetch explicit read-only research."""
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
    research_query = _extract_research_query(text)
    if research_query:
        got["research_prefetch"] = {
            "status": _schedule_research_prefetch(research_query, owner_id),
            "query": research_query,
            "read_only": True,
        }
    got["ok"] = True
    return got
