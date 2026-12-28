"""ZiMiL v2.4.2 Smart Task Router (`smart_router.py`):
Classifies the user's request (`reasoning` | `voice` | `search` | `code` | `quick`)
and ranks healthy configured free providers using live local `provider_health.py`
metrics — ZERO extra API calls burned!
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zimil.providers.provider_health import get_provider_health_report

_TASK_PREFS: dict[str, list[str]] = {
    "voice": ["groq", "gemini", "mistral", "openrouter"],
    "search": ["cohere", "gemini", "groq", "mistral"],
    "code": ["mistral", "groq", "gemini", "openrouter"],
    "reasoning": ["gemini", "mistral", "openrouter", "cohere", "groq"],
    "quick": ["groq", "gemini", "cohere", "mistral", "openrouter"],
}

_TASK_LABELS = {
    "voice": "صوت / تفريغ / سرعة فائقة",
    "search": "بحث / مقارنة / ترتيب مصادر",
    "code": "برمجة / تقسيم معماري / إصلاح",
    "reasoning": "تفكير عميق / خطة / تحليل منطقي",
    "quick": "رد سريع يومي",
}


def classify_task(prompt: str) -> str:
    s = str(prompt or "").lower()
    if any(k in s for k in ("فويس", "صوت", "سجل", "audio", "voice", "whisper", "سمعني")):
        return "voice"
    if any(k in s for k in ("ابحث", "مصدر", "رابط", "مقال", "بحث", "search", "compare", "قارن")):
        return "search"
    if any(k in s for k in ("كود", "بايثون", "برمجة", "خطأ", "bug", "error", "python", "js", "api", "git", "termux")):
        return "code"
    if len(s) >= 85 or any(k in s for k in ("خطة", "استراتيجية", "حلل", "ليه", "توقع", "قرار", "مصفوفة", "فرضية", "plan", "analyze")):
        return "reasoning"
    return "quick"


def choose_provider_plan(db_path: Path, prompt: str) -> dict[str, Any]:
    task = classify_task(prompt)
    report = get_provider_health_report(db_path)
    pmap = {p["provider"]: p for p in report.get("providers", [])}

    preferred = _TASK_PREFS.get(task, _TASK_PREFS["quick"])
    healthy_rank: list[str] = []
    degraded_rank: list[str] = []
    for name in preferred:
        info = pmap.get(name)
        if not info or not info.get("configured"):
            continue
        if info.get("health") in ("rate_limited", "error"):
            degraded_rank.append(name)
        else:
            healthy_rank.append(name)

    chain = healthy_rank + degraded_rank
    primary = chain[0] if chain else "demo"
    return {
        "task_type": task,
        "task_label": _TASK_LABELS.get(task, task),
        "primary": primary,
        "fallback_chain": chain[1:],
        "skipped_unhealthy": degraded_rank,
        "reason": (
            f"اخترنا «{primary}» لأن المهمة ({_TASK_LABELS.get(task)}) والمزود متاح وصحي حالياً."
            if primary != "demo"
            else "مفيش مزود مهيأ حالياً — هيرد بالوضع المحلي (Demo)."
        ),
    }
