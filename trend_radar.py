"""ZiMiL v2.4.2 Trends & Search-Intent Radar (`trend_radar.py`).

Owned by: **فتّاش (`bahthangy`)** — Office of Search, Trends & Evidence (reviewed by `مرصاد`).
Uses FREE zero-API-key public feeds (Google Trends Daily RSS + Hacker News Top JSON)
with pure Python stdlib XML/JSON parsing, 5s network timeouts, and local offline cache.
Never invents fake live trends when offline — always reports honest source status.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

import config

_CACHE_FILE = config.DATA_DIR / "trends_cache.json"
_STOP_WORDS = {
    "في", "من", "على", "عن", "الي", "إلى", "هذا", "هذه", "ما", "هو", "هي", "مع", "كل",
    "او", "أو", "و", "ال", "the", "and", "for", "with", "from", "how", "what", "why", "is",
    "are", "to", "of", "in", "on", "a", "an", "new", "vs",
}

_INTENT_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("how_to", "تعليم وشرح (How-To)", ("ازاي", "إزاي", "كيف", "طريقة", "شرح", "تعلم", "how", "tutorial", "guide", "fix")),
    ("comparison", "مقارنة وأفضل خيار", ("أفضل", "افضل", "مقارنة", "الفرق", "احسن", "أحسن", "ضد", "vs", "best", "compare", "review")),
    ("shopping", "شراء وأسعار", ("سعر", "أسعار", "اسعار", "شراء", "عروض", "خصم", "price", "buy", "cost", "deal")),
    ("tool_tech", "تقنية وأدوات وAI", ("ai", "gpt", "gemini", "app", "api", "github", "python", "تطبيق", "ذكاء", "أداة", "موبايل", "تحديث", "برمجة", "llm", "open source")),
    ("news", "أخبار وعاجل", ("اليوم", "عاجل", "خبر", "أخبار", "مباراة", "موعد", "نتيجة", "نتايج", "news", "today", "live", "match", "breaking")),
    ("entertainment", "ترفيه ورياضة", ("فيلم", "مسلسل", "أغنية", "لعبة", "كورة", "ماتش", "movie", "game", "song", "football")),
]

_ACTION_TIPS: dict[str, str] = {
    "how_to": "محتوى شرح سريع خطوة بخطوة أو فيديو قصير بيجيب أعلى حفظ ومشاركة.",
    "comparison": "اعمل جدول مقارنة واضح ومحايد (مميزات/عيوب/السعر) لالتقاط قرار المستخدم.",
    "shopping": "ركز على تحديث السعر الحالي والبديل الأرخص المضمون.",
    "tool_tech": "اعمل تجربة عملية أو سكربت/دليل سريع يورّي النتيجة قبل وبعد.",
    "news": "لخّص الحدث في 3 نقط سريعة (إيه حصل / ليه مهم / تأثيره إيه).",
    "entertainment": "موجة تفاعل سريعة — اربطها بزاوية خفيفة أو معلومة غير متداولة.",
    "general": "افحص أول 5 نتائج لفهم السؤال الحقيقي وراء البحث.",
}

_SUPPORTED_GEOS = {"EG", "SA", "AE", "MA", "KW", "US", "GB"}


def classify_intent(query: str) -> dict[str, str]:
    low = str(query or "").lower()
    for code, label, cues in _INTENT_RULES:
        if any(c in low for c in cues):
            return {"intent": code, "label": label, "tip": _ACTION_TIPS[code]}
    return {"intent": "general", "label": "بحث عام / اكتشاف", "tip": _ACTION_TIPS["general"]}


def analyze_search_queries(queries: list[str]) -> dict[str, Any]:
    """Analyze what people search for: intent distribution, top keywords & opportunity angles."""
    cleaned = [str(q).strip() for q in queries if str(q).strip()]
    intents: Counter[str] = Counter()
    labels: dict[str, str] = {}
    keywords: Counter[str] = Counter()
    items: list[dict[str, Any]] = []

    for q in cleaned:
        info = classify_intent(q)
        intents[info["intent"]] += 1
        labels[info["intent"]] = info["label"]
        for tok in re.findall(r"[\w\u0600-\u06FF]{3,}", q.lower()):
            if tok not in _STOP_WORDS and not tok.isdigit():
                keywords[tok] += 1
        items.append({"query": q, "intent": info["intent"], "intent_label": info["label"]})

    total = max(1, len(cleaned))
    breakdown = [
        {
            "intent": code,
            "label": labels.get(code, code),
            "count": count,
            "percent": round(count * 100 / total, 1),
            "tip": _ACTION_TIPS.get(code, ""),
        }
        for code, count in intents.most_common()
    ]
    top_kw = [{"word": w, "count": c} for w, c in keywords.most_common(12)]
    dominant = breakdown[0]["label"] if breakdown else "لا توجد بيانات"
    return {
        "total_queries": len(cleaned),
        "dominant_intent": dominant,
        "intent_breakdown": breakdown,
        "top_keywords": top_kw,
        "items": items[:25],
    }


def _fetch_google_trends_rss(geo: str, limit: int = 12, timeout: int = 5) -> list[dict[str, Any]]:
    geo_c = geo.upper() if geo.upper() in _SUPPORTED_GEOS else "EG"
    url = f"https://trends.google.com/trending/rss?geo={geo_c}"
    req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-TrendRadar/2.4.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read(256_000)

    root = ET.fromstring(xml_bytes)
    out: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        traffic = ""
        for ch in item:
            if ch.tag.endswith("approx_traffic") and ch.text:
                traffic = ch.text.strip()
        link = (item.findtext("link") or "").strip()
        info = classify_intent(title)
        out.append({
            "title": title,
            "traffic": traffic or "رائج",
            "source": f"google-trends-{geo_c}",
            "url": link,
            "intent": info["intent"],
            "intent_label": info["label"],
        })
    return out


def _fetch_hn_tech_trends(limit: int = 10, timeout: int = 5) -> list[dict[str, Any]]:
    req = urllib.request.Request(
        "https://hacker-news.firebaseio.com/v0/topstories.json",
        headers={"User-Agent": "ZiMiL-TrendRadar/2.4.2"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ids = json.loads(resp.read(64_000).decode("utf-8"))[:limit]

    out: list[dict[str, Any]] = []
    for sid in ids[:limit]:
        try:
            ureq = urllib.request.Request(
                f"https://hacker-news.firebaseio.com/v0/item/{int(sid)}.json",
                headers={"User-Agent": "ZiMiL-TrendRadar/2.4.2"},
            )
            with urllib.request.urlopen(ureq, timeout=3) as r:
                obj = json.loads(r.read(16_000).decode("utf-8"))
            title = str(obj.get("title") or "").strip()
            if title:
                info = classify_intent(title)
                out.append({
                    "title": title,
                    "traffic": f"{obj.get('score', 0)} pts",
                    "source": "hacker-news",
                    "url": str(obj.get("url") or f"https://news.ycombinator.com/item?id={sid}"),
                    "intent": info["intent"],
                    "intent_label": info["label"],
                })
        except Exception:
            continue
    return out


def _load_cache() -> dict[str, Any]:
    if _CACHE_FILE.is_file():
        try:
            return json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(key: str, payload: dict[str, Any]) -> None:
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        cache = _load_cache()
        cache[key] = payload
        _CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def fetch_trends(geo: str = "EG", mode: str = "daily", limit: int = 12, allow_network: bool = True) -> dict[str, Any]:
    """Fetch live trending topics & analyze search intent, falling back honestly to cache."""
    geo_c = geo.upper() if geo.upper() in _SUPPORTED_GEOS else "EG"
    mode_c = "tech" if str(mode).lower() in ("tech", "hn", "ai", "dev") else "daily"
    cache_key = f"{mode_c}:{geo_c}"
    limit_c = max(3, min(20, int(limit)))

    trends: list[dict[str, Any]] = []
    source_status = "offline"
    note = ""

    if allow_network:
        try:
            trends = _fetch_hn_tech_trends(limit_c) if mode_c == "tech" else _fetch_google_trends_rss(geo_c, limit_c)
            if trends:
                source_status = "live"
                _save_cache(cache_key, {"ts": int(time.time()), "trends": trends})
        except Exception as exc:
            note = f"تعذر الوصول للمصدر الحي الآن ({type(exc).__name__})."

    if not trends:
        cached = _load_cache().get(cache_key)
        if cached and cached.get("trends"):
            trends = list(cached["trends"])[:limit_c]
            source_status = "cached"
            note = note or "تم عرض آخر نسخة محفوظة محلياً (أوفلاين)."
        else:
            note = note or "غير متصل بالإنترنت ولا توجد نسخة ترندات محفوظة محلياً بعد."

    analysis = analyze_search_queries([t["title"] for t in trends]) if trends else {
        "total_queries": 0, "dominant_intent": "غير متاح أوفلاين", "intent_breakdown": [], "top_keywords": [], "items": [],
    }
    return {
        "ok": True,
        "owner_agent": "فتّاش (bahthangy)",
        "reviewer_agent": "مرصاد (modakikko)",
        "geo": geo_c,
        "mode": mode_c,
        "source_status": source_status,
        "note": note,
        "trends": trends,
        "analysis": analysis,
        "free_tools_tip": "الأدوات المجانية المساعدة: Google Trends RSS (بدون مفتاح) + Hacker News API + feedparser (موجود في requirements.txt) + pytrends كخيار بديل.",
    }
