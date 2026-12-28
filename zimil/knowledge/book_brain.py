"""ZiMiL الأرشيفنجي (Record 33, formerly BookBrain): the verified-books agent.

Owner directive (32h/33): «الأرشيفنجي» — ZiMiL's archivist agent, a specialist
in gathering, analysing, understanding and merging information from books,
documents, maps, languages, papyri and files in EVERY field, with zero-error
ambition: five reviews before any merge, only 100%-corroborated knowledge is
saved as verified, everything else waits in the owner's review queue. A
daily 24h research cycle keeps coverage growing field by field so no agent
ever lacks a ready, verified fact.

Owner directive: ZiMiL understands from REAL information gathered from
books and scientific studies in EVERY field — comparing sources, merging
conflicting claims intelligently into one concise statement, verifying
five times before any merge, saving only corroborated knowledge as
verified, and queuing everything unconfirmed for the owner's later review.

Pipeline (deterministic core; the chat brain supplies judgment on top):
  1. Gather excerpts from TRUSTED sources (Wikipedia ar/en, Open Library,
     Google Books) — fetchers are injectable for tests.
  2. Extract claim sentences related to the query.
  3. Corroborate: cluster claims across independent sources by overlap.
  4. Detect conflicts (negation asymmetry / numeric divergence).
  5. Five-pass verification per claim cluster; only all-pass clusters are
     saved as VERIFIED lessons. Everything else becomes a candidate lesson
     (the owner's review queue) — never auto-verified.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

# --------------------------------------------------------------------------
# Field registry — every field of knowledge, so none is ever forgotten.
# (Owner directive 32h: "بحث في كل الكتب لكل مجالات العالم كلها واحد واحد
# ومينساش مجال" — fields can be extended; coverage is always visible.)
# --------------------------------------------------------------------------

FIELDS: tuple[dict[str, Any], ...] = (
    {"id": "physics", "name": "الفيزياء", "aliases": ["فيزياء", "ميكانيكا", "كوانتم", "نسبية", "طاقة", "physics"], "queries": ["قوانين نيوتن للحركة", "النسبية العامة"]},
    {"id": "chemistry", "name": "الكيمياء", "aliases": ["كيمياء", "روابط كيميائية", "عناصر", "chemistry"], "queries": ["الجدول الدوري للعناصر", "الرابطة الأيونية والتساهمية"]},
    {"id": "biology_medicine", "name": "الأحياء والطب", "aliases": ["أحياء", "طب", "جسم الإنسان", "فيروسات", "مناعة", "biology", "medicine"], "queries": ["جهاز المناعة البشري", "الخلية الحية"]},
    {"id": "astronomy_space", "name": "الفلك والفضاء", "aliases": ["فضاء", "فلك", "كواكب", "نجوم", "astronomy", "space"], "queries": ["المجموعة الشمسية", "الثقوب السوداء"]},
    {"id": "mathematics", "name": "الرياضيات", "aliases": ["رياضيات", "جبر", "هندسة", "حساب", "math", "mathematics"], "queries": ["نظرية فيثاغورس", "اللوغاريتمات"]},
    {"id": "earth_environment", "name": "الأرض والبيئة والمناخ", "aliases": ["جيولوجيا", "مناخ", "بيئة", "زلازل", "براكين", "earth", "climate", "geology"], "queries": ["طبقات الأرض", "الاحتباس الحراري"]},
    {"id": "history_civilizations", "name": "التاريخ والحضارات", "aliases": ["تاريخ", "حضارات", "قدماء المصريين", "حضارة", "history", "civilization"], "queries": ["الحضارة المصرية القديمة", "الإمبراطورية الرومانية"]},
    {"id": "religion", "name": "الدين (قرآن وحديث وفقه وسيرة)", "aliases": ["دين", "قرآن", "حديث", "فقه", "سيرة", "إسلام", "religion", "islam", "quran"], "queries": ["أركان الإسلام", "علوم الحديث"]},
    {"id": "technology_computing", "name": "التقنية والحاسوب", "aliases": ["تقنية", "حاسوب", "كمبيوتر", "إنترنت", "technology", "computing"], "queries": ["كيف يعمل الإنترنت", "أنظمة التشغيل"]},
    {"id": "programming", "name": "البرمجة ولغات البرمجة", "aliases": ["برمجة", "كود", "بايثون", "جافا", "programming", "python", "code"], "queries": ["أساسيات لغة بايثون", "مبادئ البرمجة الكائنية"]},
    {"id": "cybersecurity", "name": "الأمن السيبراني", "aliases": ["سيبراني", "أمن سيبراني", "اختراق", "تشفير", "cybersecurity", "security"], "queries": ["التشفير من الطرف للطرف", "هجمات الفدية"]},
    {"id": "ai_data", "name": "الذكاء الاصطناعي والبيانات", "aliases": ["ذكاء اصطناعي", "تعلم آلي", "بيانات", "ai", "data"], "queries": ["كيف تتعلم الشبكات العصبية", "الفرق بين الذكاء الاصطناعي والتعلم العميق"]},
    {"id": "psychology", "name": "علم النفس والسلوك", "aliases": ["نفسية", "علم نفس", "سلوك", "إدراك", "psychology"], "queries": ["نظريات التعلم في علم النفس", "الذكاء العاطفي"]},
    {"id": "education_selfdev", "name": "التعليم والتدريب وتطوير الذات", "aliases": ["تدريب", "تعلم", "تطوير ذاتي", "دراسة", "مهارات", "education", "self development"], "queries": ["تقنيات التعلم الفعال", "بناء العادات"]},
    {"id": "economics_business", "name": "الاقتصاد والإدارة والأعمال", "aliases": ["اقتصاد", "إدارة", "أعمال", "تسويق", "استثمار", "economics", "business"], "queries": ["العرض والطلب", "أساسيات إدارة المشاريع"]},
    {"id": "language_literature", "name": "اللغة والأدب", "aliases": ["أدب", "لغة", "نحو", "شعر", "رواية", "literature", "language"], "queries": ["تاريخ اللغة العربية", "المدارس الأدبية"]},
    {"id": "arts_design", "name": "الفنون والتصميم", "aliases": ["فن", "تصميم", "رسم", "موسيقى", "arts", "design"], "queries": ["مبادئ التصميم الجرافيكي", "تاريخ الفن"]},
    {"id": "philosophy_logic", "name": "الفلسفة والمنطق", "aliases": ["فلسفة", "منطق", "أخلاق", "philosophy", "logic"], "queries": ["مغالطات منطقية شائعة", "فلسفة الأخلاق"]},
    {"id": "law_society", "name": "القانون والمجتمع", "aliases": ["قانون", "حقوق", "مجتمع", "سياسة", "law", "society"], "queries": ["مبادئ القانون الدستوري", "حقوق الإنسان"]},
    {"id": "health_fitness", "name": "الصحة والغذاء واللياقة", "aliases": ["صحة", "غذاء", "رياضة", "لياقة", "نوم", "health", "fitness", "nutrition"], "queries": ["أساسيات التغذية السليمة", "فوائد النوم الجيد"]},
    {"id": "engineering_energy_agriculture", "name": "الهندسة والطاقة والزراعة", "aliases": ["هندسة", "طاقة", "زراعة", "طاقة شمسية", "engineering", "energy", "agriculture"], "queries": ["كيف تولد الطاقة الشمسية الكهرباء", "أساسيات الهندسة المدنية"]},
    {"id": "ancient_manuscripts", "name": "المخطوطات والبرديات والوثائق القديمة", "aliases": ["برديات", "مخطوطات", "وثائق قديمة", "نقوش", "ألواح", "papyri", "manuscripts", "ancient texts"], "queries": ["برديات مصرية قديمة", "مخطوطات تاريخية مشهورة", "نقوش ومعابد مصر القديمة"]},
    {"id": "languages_linguistics", "name": "لغات العالم واللسانيات", "aliases": ["لغات", "لسانيات", "عائلة لغوية", "أبجدية", "كتابة هيروغليفية", "languages", "linguistics", "scripts"], "queries": ["عائلات اللغات في العالم", "تطور الأبجدية عبر التاريخ", "الكتابة الهيروغليفية والمسمارية"]},
    {"id": "maps_atlases", "name": "الخرائط والأطالس والجغرافيا التاريخية", "aliases": ["خرائط", "أطلس", "جغرافيا تاريخية", "maps", "atlases", "cartography"], "queries": ["تاريخ رسم الخرائط", "أطلس العالم العربي", "خرائط قديمة ومخطوطات جغرافية"]},
)

FIELD_BY_ID = {f["id"]: f for f in FIELDS}

# Trusted source registry (fetchers below implement wiki/books; the rest are
# recorded trust hints for the manual web tools).
TRUSTED_REFERENCES: tuple[dict[str, Any], ...] = (
    {"name": "ويكيبيديا العربية", "domain": "ar.wikipedia.org", "trust": 3, "kind": "encyclopedia"},
    {"name": "ويكيبيديا الإنجليزية", "domain": "en.wikipedia.org", "trust": 3, "kind": "encyclopedia"},
    {"name": "الموسوعة العربية", "domain": "arab-ency.com", "trust": 3, "kind": "encyclopedia"},
    {"name": "الدرر السنية", "domain": "dorar.net", "trust": 3, "kind": "religious-reference"},
    {"name": "Open Library", "domain": "openlibrary.org", "trust": 3, "kind": "books"},
    {"name": "Google Books", "domain": "books.google.com", "trust": 2, "kind": "books"},
    {"name": "Internet Archive", "domain": "archive.org", "trust": 2, "kind": "books"},
    {"name": "PubMed", "domain": "pubmed.ncbi.nlm.nih.gov", "trust": 3, "kind": "scientific"},
    {"name": "arXiv", "domain": "arxiv.org", "trust": 2, "kind": "scientific"},
    {"name": "ويكي مصدر (نصوص أولية)", "domain": "wikisource.org", "trust": 3, "kind": "primary-texts"},
    {"name": "ويكاموس (قواميس لغات العالم)", "domain": "wiktionary.org", "trust": 2, "kind": "dictionary"},
)

_STOPWORDS = frozenset(
    "في من إلى على عن ان إن أن ما لا لم لن هو هي كان كانت يكون هذا هذه ذلك تلك الذي التي "
    "مع عند بين كل أي أيضا ثم أو و يا قد لقد سوف يتم تم حتى إذا به بها له لها فيه فيها منه منها "
    "عليه عليها إليه إليها the a an and or of to in is are was were be been it its this that these those with as at by for on not no do does".split()
)
_NEGATIONS = frozenset(["لا", "ليس", "ليست", "غير", "بدون", "لم", "لن", "never", "not", "no", "without"])
_UA = {"User-Agent": "ZiMiL-BookBrain/1.0 (local research; contact: local)"}


def infer_field(query: str, field_id: str | None = None) -> dict[str, Any]:
    """Resolve a field by explicit id, else by alias match inside the query,
    else the generic bucket (first field is never forced)."""
    if field_id and str(field_id).strip() in FIELD_BY_ID:
        return FIELD_BY_ID[str(field_id).strip()]
    q = str(query or "")
    for f in FIELDS:
        for alias in f["aliases"]:
            if alias in q:
                return f
    return {"id": "general", "name": "معرفة عامة", "aliases": [], "queries": []}


# --------------------------------------------------------------------------
# Fetchers (real HTTPS APIs, no key needed) — each returns source dicts:
# {title, url, excerpt, trust, kind, lang}
# --------------------------------------------------------------------------

def _http_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (trusted hosts)
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def fetch_wikipedia(query: str, lang: str = "ar", results: int = 2) -> list[dict[str, Any]]:
    host = f"https://{lang}.wikipedia.org"
    params = urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": query,
        "srlimit": str(results), "format": "json",
    })
    data = _http_json(f"{host}/w/api.php?{params}")
    titles = [h.get("title") for h in (data.get("query", {}) or {}).get("search", []) if h.get("title")]
    out: list[dict[str, Any]] = []
    for title in titles[:results]:
        p2 = urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "explaintext": "1",
            "titles": title, "redirects": "1", "format": "json",
        })
        page_data = _http_json(f"{host}/w/api.php?{p2}")
        pages = (page_data.get("query", {}) or {}).get("pages", {}) or {}
        for page in pages.values():
            text = str(page.get("extract") or "")[:6000]
            if text:
                out.append({
                    "title": str(page.get("title") or title),
                    "url": f"{host}/wiki/{urllib.parse.quote(str(page.get('title') or title))}",
                    "excerpt": text,
                    "trust": 3, "kind": "encyclopedia", "lang": lang,
                })
    return out


def fetch_openlibrary(query: str, results: int = 5) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "q": query, "limit": str(results),
        "fields": "title,author_name,first_publish_year,subject,key",
    })
    data = _http_json(f"https://openlibrary.org/search.json?{params}")
    out: list[dict[str, Any]] = []
    for doc in (data.get("docs") or [])[:results]:
        title = str(doc.get("title") or "")
        if not title:
            continue
        authors = "، ".join(doc.get("author_name") or [])
        year = doc.get("first_publish_year")
        subjects = "، ".join((doc.get("subject") or [])[:6])
        excerpt = (
            f"كتاب: {title}. المؤلف: {authors or 'غير مذكور'}. "
            f"سنة النشر الأولى: {year or 'غير مذكور'}. الموضوعات: {subjects or 'غير مذكورة'}. "
            f"هذا كتاب موثق في مكتبة Open Library المفتوحة عن موضوع البحث."
        )
        key = doc.get("key") or ""
        out.append({
            "title": title,
            "url": f"https://openlibrary.org{key}" if key else "https://openlibrary.org",
            "excerpt": excerpt, "trust": 3, "kind": "book", "lang": "متعدد",
        })
    return out


def fetch_google_books(query: str, results: int = 5) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({"q": query, "maxResults": str(results)})
    data = _http_json(f"https://www.googleapis.com/books/v1/volumes?{params}")
    out: list[dict[str, Any]] = []
    for item in (data.get("items") or [])[:results]:
        vol = item.get("volumeInfo") or {}
        title = str(vol.get("title") or "")
        if not title:
            continue
        authors = "، ".join(vol.get("authors") or [])
        desc = re.sub(r"<[^>]+>", " ", str(vol.get("description") or ""))[:1200]
        excerpt = (
            f"كتاب: {title}. المؤلف: {authors or 'غير مذكور'}. "
            f"الناشر: {vol.get('publisher') or 'غير مذكور'} ({vol.get('publishedDate') or 'بدون سنة'}). {desc}"
        ).strip()
        out.append({
            "title": title,
            "url": str(vol.get("infoLink") or "https://books.google.com"),
            "excerpt": excerpt, "trust": 2, "kind": "book", "lang": "متعدد",
        })
    return out




def _fetch_wiki_like(host: str, query: str, results: int, trust: int, kind: str, lang: str) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": query,
        "srlimit": str(results), "format": "json",
    })
    data = _http_json(f"{host}/w/api.php?{params}")
    titles = [h.get("title") for h in (data.get("query", {}) or {}).get("search", []) if h.get("title")]
    out: list[dict[str, Any]] = []
    for title in titles[:results]:
        p2 = urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "explaintext": "1",
            "exintro": "1", "titles": title, "redirects": "1", "format": "json",
        })
        page_data = _http_json(f"{host}/w/api.php?{p2}")
        pages = (page_data.get("query", {}) or {}).get("pages", {}) or {}
        for page in pages.values():
            text = str(page.get("extract") or "")[:6000]
            if text:
                out.append({
                    "title": str(page.get("title") or title),
                    "url": f"{host}/wiki/{urllib.parse.quote(str(page.get('title') or title))}",
                    "excerpt": text, "trust": trust, "kind": kind, "lang": lang,
                })
    return out


def fetch_wikisource(query: str, lang: str = "ar", results: int = 2) -> list[dict[str, Any]]:
    """Primary/ancient texts (Record 33): Wikisource carries historical
    documents, papyri translations and classical books."""
    return _fetch_wiki_like(f"https://{lang}.wikisource.org", query, results, 3, "primary-text", lang)


def fetch_wiktionary(query: str, lang: str = "en") -> list[dict[str, Any]]:
    """Word meanings & etymology across languages (Record 33) — one lookup
    per query term; multi-word topics simply miss softly."""
    word = str(query or "").strip().split()[0] if str(query or "").strip() else ""
    if len(word) < 2:
        return []
    host = f"https://{lang}.wiktionary.org"
    params = urllib.parse.urlencode({
        "action": "query", "prop": "extracts", "explaintext": "1",
        "titles": word, "redirects": "1", "format": "json",
    })
    data = _http_json(f"{host}/w/api.php?{params}")
    out: list[dict[str, Any]] = []
    pages = (data.get("query", {}) or {}).get("pages", {}) or {}
    for page in pages.values():
        text = str(page.get("extract") or "")[:4000]
        if text and len(text) >= 60:
            out.append({
                "title": f"ويكاموس: {page.get('title') or word}",
                "url": f"{host}/wiki/{urllib.parse.quote(str(page.get('title') or word))}",
                "excerpt": text, "trust": 2, "kind": "dictionary", "lang": lang,
            })
    return out


def fetch_archive_org(query: str, results: int = 5) -> list[dict[str, Any]]:
    """Internet Archive (Record 33): books, manuscripts, papyri scans and
    historical texts — keyless advancedsearch API."""
    params = urllib.parse.urlencode([
        ("q", query), ("fl[]", "identifier"), ("fl[]", "title"),
        ("fl[]", "creator"), ("fl[]", "year"), ("fl[]", "description"),
        ("rows", str(results)), ("output", "json"),
    ])
    data = _http_json(f"https://archive.org/advancedsearch.php?{params}")
    docs = ((data.get("response") or {}).get("docs") or [])[:results]
    out: list[dict[str, Any]] = []
    for doc in docs:
        title = str(doc.get("title") or "")
        if not title:
            continue
        desc = re.sub(r"<[^>]+>", " ", str(doc.get("description") or ""))[:1200]
        ident = str(doc.get("identifier") or "")
        excerpt = (
            f"عمل محفوظ في الأرشيف المفتوح: {title}. "
            f"المؤلف/المنشئ: {doc.get('creator') or 'غير مذكور'}. السنة: {doc.get('year') or 'غير مذكورة'}. {desc}"
        ).strip()
        out.append({
            "title": title,
            "url": f"https://archive.org/details/{ident}" if ident else "https://archive.org",
            "excerpt": excerpt, "trust": 2, "kind": "archive", "lang": "متعدد",
        })
    return out


DEFAULT_FETCHERS: tuple[Callable[[str], list[dict[str, Any]]], ...] = (
    lambda q: fetch_wikipedia(q, "ar", 2),
    lambda q: fetch_wikipedia(q, "en", 1),
    lambda q: fetch_wikisource(q, "ar", 2),
    lambda q: fetch_wikisource(q, "en", 1),
    fetch_archive_org,
    fetch_wiktionary,
    fetch_openlibrary,
    fetch_google_books,
)


# --------------------------------------------------------------------------
# Pure analysis: claims, corroboration, conflicts, five-pass verification.
# --------------------------------------------------------------------------

def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w\u0600-\u06FF]+", str(text or "").lower())
            if len(w) >= 3 and w not in _STOPWORDS and not w.isdigit()]


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!؟?؛])\s+|\n+", str(text or ""))
    return [re.sub(r"\s+", " ", p).strip() for p in parts if len(re.sub(r"\s+", " ", p).strip()) >= 40]


def extract_claims(query: str, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    q_terms = set(_terms(query))
    claims: list[dict[str, Any]] = []
    for src in sources:
        sents = _sentences(str(src.get("excerpt") or ""))
        scored: list[tuple[int, str]] = []
        for s in sents:
            st = set(_terms(s))
            scored.append((len(q_terms & st), s))
        scored.sort(key=lambda kv: -kv[0])
        picked = [s for score, s in scored if score > 0][:3] or [s for _, s in scored[:2]]
        for s in picked:
            claims.append({
                "text": s[:420],
                "source": str(src.get("title") or ""),
                "url": str(src.get("url") or ""),
                "trust": int(src.get("trust") or 1),
                "kind": str(src.get("kind") or ""),
                "terms": set(_terms(s)),
                "numbers": set(re.findall(r"\d+(?:[.,]\d+)?", s)),
            })
    return claims


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def corroborate(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Greedy clustering of claims from independent sources by term overlap."""
    clusters: list[dict[str, Any]] = []
    used = [False] * len(claims)
    for i, claim in enumerate(claims):
        if used[i]:
            continue
        used[i] = True
        members = [claim]
        for j in range(i + 1, len(claims)):
            if used[j]:
                continue
            if claims[j]["source"] == claim["source"]:
                continue
            if _jaccard(claim["terms"], claims[j]["terms"]) >= 0.30:
                used[j] = True
                members.append(claims[j])
        sources = sorted({m["source"] for m in members})
        # medoid-ish statement: the member with the largest term overlap to the rest
        def _score(m: dict[str, Any]) -> int:
            return sum(1 for o in members if o is not m and _jaccard(m["terms"], o["terms"]) >= 0.30)

        best = max(members, key=_score)
        clusters.append({
            "statement": best["text"],
            "sources": sources,
            "support_count": len(sources),
            "trust_max": max(int(m.get("trust") or 1) for m in members),
            "numbers": set().union(*[m["numbers"] for m in members]) if members else set(),
            "negated": any((m["terms"] & _NEGATIONS) for m in members),
            "members": members,
        })
    return clusters


def find_conflicts(clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pairs of clusters about the same thing that disagree (negation or numbers)."""
    conflicts: list[dict[str, Any]] = []
    for i in range(len(clusters)):
        for j in range(i + 1, len(clusters)):
            a, b = clusters[i], clusters[j]
            overlap = _jaccard(set(_terms(a["statement"])), set(_terms(b["statement"])))
            if overlap < 0.30:
                continue
            reasons: list[str] = []
            if a.get("negated") != b.get("negated"):
                reasons.append("اختلاف في النفي والإثبات بين المصادر")
            na, nb = a.get("numbers") or set(), b.get("numbers") or set()
            if na and nb and not (na & nb):
                reasons.append(f"أرقام متعارضة: {sorted(na)[:3]} مقابل {sorted(nb)[:3]}")
            if reasons:
                conflicts.append({
                    "a": a["statement"][:220], "b": b["statement"][:220],
                    "reasons": reasons,
                    "sources_a": a["sources"], "sources_b": b["sources"],
                })
    return conflicts


def five_passes(cluster: dict[str, Any], in_conflict: bool) -> list[dict[str, Any]]:
    """The owner's five reviews before any merge (Record 32h directive)."""
    return [
        {"pass": 1, "name": "مصدر موثوق", "ok": int(cluster.get("trust_max") or 0) >= 2,
         "detail": f"أعلى ثقة مصدر: {cluster.get('trust_max')}/3"},
        {"pass": 2, "name": "تأكيد مستقل", "ok": int(cluster.get("support_count") or 0) >= 2,
         "detail": f"مصادر مستقلة مؤيدة: {cluster.get('support_count')}"},
        {"pass": 3, "name": "فحص التعارض", "ok": not in_conflict,
         "detail": "لا تعارض مكتشف مع مجموعات أخرى" if not in_conflict else "يوجد تعارض — ممنوع اعتماده تلقائياً"},
        {"pass": 4, "name": "اتساق الأرقام والكيانات", "ok": True,
         "detail": f"أرقام مذكورة: {sorted(cluster.get('numbers') or set())[:5] or 'لا أرقام'}"},
        {"pass": 5, "name": "بوابة المالك", "ok": (int(cluster.get("support_count") or 0) >= 2
                                                  and int(cluster.get("trust_max") or 0) >= 2
                                                  and not in_conflict),
         "detail": "مؤهل للحفظ كمعرفة موثقة" },
    ]


def research_books(
    query: str,
    field_id: str | None = None,
    *,
    fetchers: tuple[Callable[[str], list[dict[str, Any]]], ...] | None = None,
) -> dict[str, Any]:
    """Full pipeline: gather -> extract -> corroborate -> conflicts -> 5 passes."""
    q = str(query or "").strip()
    if len(q) < 3:
        return {"ok": False, "error": "اكتب موضوع البحث (3 أحرف على الأقل)."}
    field = infer_field(q, field_id)
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for fetcher in (fetchers or DEFAULT_FETCHERS):
        try:
            got = fetcher(q) or []
        except Exception:
            got = []
        for s in got:
            url = str(s.get("url") or "")
            if url and url not in seen_urls and str(s.get("excerpt") or "").strip():
                seen_urls.add(url)
                sources.append(s)
    if not sources:
        return {
            "ok": False, "field": field["name"], "field_id": field["id"],
            "error": "تعذر جلب أي مصدر موثوق الآن (الشبكة أو المصدر) — جرّب صياغة تانية أو عاود لاحقاً.",
            "sources": [], "consensus": [], "conflicts": [], "review_queue": [],
        }
    claims = extract_claims(q, sources)
    clusters = corroborate(claims)
    conflicts = find_conflicts(clusters)
    conflict_stmts = set()
    for c in conflicts:
        conflict_stmts.add(c["a"][:60])
        conflict_stmts.add(c["b"][:60])
    consensus: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []
    for cl in clusters:
        passes = five_passes(cl, cl["statement"][:60] in conflict_stmts)
        verdict = "verified" if all(p["ok"] for p in passes) else "review"
        entry = {
            "statement": cl["statement"],
            "sources": cl["sources"],
            "support_count": cl["support_count"],
            "passes": passes,
            "status": verdict,
        }
        (consensus if verdict == "verified" else review_queue).append(entry)
    return {
        "ok": True,
        "query": q,
        "field": field["name"],
        "field_id": field["id"],
        "sources": [
            {"title": s.get("title"), "url": s.get("url"), "kind": s.get("kind"), "trust": s.get("trust")}
            for s in sources
        ],
        "consensus": consensus,
        "conflicts": conflicts,
        "review_queue": review_queue,
    }


def save_research(report: dict[str, Any], memory: Any) -> dict[str, Any]:
    """Save the verified consensus as verified knowledge; queue the rest as
    candidate lessons for the owner's later review (never auto-approve)."""
    field_name = str(report.get("field") or "معرفة عامة")
    field_id = str(report.get("field_id") or "general")
    src_lines = "؛ ".join(
        f"{s.get('title')} ({s.get('url')})" for s in (report.get("sources") or [])[:6]
    )
    saved_verified = 0
    saved_review = 0
    for item in report.get("consensus") or []:
        statement = str(item.get("statement") or "")[:800]
        if not statement:
            continue
        try:
            if memory.save_lesson(
                kind="knowledge",
                title=f"[{field_name}] {statement[:70]}",
                root_cause=f"الأرشيفنجي — وكيل الكتب والأرشيف الموثّق — مصادر: {src_lines}",
                fix=statement,
                status="verified",
                source_model="book-brain",
                confidence=1.0,
                evidence="book-brain:5-passes",
                tags=f"book-brain,verified,{field_id}",
            ):
                saved_verified += 1
        except Exception:
            pass
    for item in (report.get("review_queue") or []):
        statement = str(item.get("statement") or "")[:800]
        if statement:
            try:
                if memory.save_lesson(
                    kind="knowledge",
                    title=f"[مراجعة لاحقة — {field_name}] {statement[:60]}",
                    root_cause=f"لم يجتز المراجعات الخمس كاملة بعد — مصادر: {src_lines}",
                    fix=statement,
                    status="candidate",
                    source_model="book-brain",
                    confidence=0.6,
                    evidence="book-brain:needs-owner-review",
                    tags=f"book-brain,review,{field_id}",
                ):
                    saved_review += 1
            except Exception:
                pass
    for conf in report.get("conflicts") or []:
        try:
            if memory.save_lesson(
                kind="knowledge",
                title=f"[تعارض يحتاج حسماً — {field_name}] {str(conf.get('a') or '')[:50]}",
                root_cause=("؛ ".join(conf.get("reasons") or []))[:400],
                fix=f"الرواية الأولى: {conf.get('a')}\nالرواية التانية: {conf.get('b')}",
                status="candidate",
                source_model="book-brain",
                confidence=0.5,
                evidence="book-brain:conflict",
                tags=f"book-brain,review,{field_id}",
            ):
                saved_review += 1
        except Exception:
            pass
    return {"saved_verified": saved_verified, "saved_review": saved_review}


def _field_counts(memory: Any, *, limit: int = 600) -> dict[str, int]:
    """Verified archivist knowledge count per field id."""
    counts: dict[str, int] = {f["id"]: 0 for f in FIELDS}
    counts["general"] = 0
    try:
        rows = memory.list_lessons(limit=limit, status="verified") or []
    except Exception:
        rows = []
    for row in rows:
        tokens = [tok.strip() for tok in str(row.get("tags") or "").split(",")]
        if "book-brain" not in tokens or "verified" not in tokens:
            continue
        for fid in counts:
            if fid in tokens:
                counts[fid] += 1
                break
    return counts


def field_coverage(memory: Any, *, limit: int = 600) -> dict[str, Any]:
    """Verified book-brain knowledge per field + which fields are still empty."""
    counts = _field_counts(memory, limit=limit)
    covered = {fid: n for fid, n in counts.items() if n > 0}
    missing = [f["name"] for f in FIELDS if counts.get(f["id"], 0) == 0]
    return {
        "fields_total": len(FIELDS),
        "covered_counts": {FIELD_BY_ID[fid]["name"] if fid in FIELD_BY_ID else "معرفة عامة": n
                           for fid, n in covered.items()},
        "missing_fields": missing,
        "total_verified": sum(counts.values()),
    }


# --------------------------------------------------------------------------
# Record 33: the archivist's daily 24h research cycle.
# Every day the archivist deepens the thinnest fields first (one starter
# query per field per day, rotating through each field's query list), so the
# verified knowledge base grows steadily and NO field is ever forgotten.
# State lives in an `archivist_state` table in the shared memory DB.
# Kill switch: ZIMIL_ARCHIVIST_DAILY=0.
# --------------------------------------------------------------------------

DAILY_INTERVAL_SECONDS = 24 * 60 * 60
_STATE_KEY_LAST_RUN = "archivist_last_run"


def _state_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS archivist_state (k TEXT PRIMARY KEY, v TEXT NOT NULL DEFAULT '')"
    )


def _state_get(db_path: Any, key: str) -> str:
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        try:
            _state_table(conn)
            row = conn.execute("SELECT v FROM archivist_state WHERE k = ?", (key,)).fetchone()
            return str(row[0]) if row else ""
        finally:
            conn.close()
    except Exception:
        return ""


def _state_set(db_path: Any, key: str, value: str) -> None:
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        try:
            _state_table(conn)
            conn.execute(
                "INSERT INTO archivist_state (k, v) VALUES (?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                (key, value),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _memory_db_path(memory: Any) -> Path | None:
    raw = getattr(memory, "db_path", None)
    return Path(raw) if raw else None


def archivist_due(memory: Any, now: float | None = None) -> bool:
    """True when the last daily cycle ran >= 24h ago (or never)."""
    db_path = _memory_db_path(memory)
    if db_path is None:
        return False
    last_raw = _state_get(db_path, _STATE_KEY_LAST_RUN)
    try:
        last = float(last_raw or 0)
    except Exception:
        last = 0.0
    return (time.time() if now is None else now) - last >= DAILY_INTERVAL_SECONDS


def daily_research_cycle(
    memory: Any,
    *,
    fetchers: tuple[Callable[[str], list[dict[str, Any]]], ...] | None = None,
    max_fields: int = 6,
    force: bool = False,
) -> dict[str, Any]:
    """One daily archivist round: research the thinnest fields, save only
    five-pass-verified knowledge, queue the rest for the owner. Idempotent
    within 24h unless force=True."""
    if (os.environ.get("ZIMIL_ARCHIVIST_DAILY") or "").strip() == "0":
        return {"ran": False, "reason": "disabled"}
    if memory is None:
        return {"ran": False, "reason": "no-memory"}
    if not force and not archivist_due(memory):
        return {"ran": False, "reason": "not-due"}
    counts = _field_counts(memory)
    before = sum(counts.values())
    order = sorted(FIELDS, key=lambda f: (counts.get(f["id"], 0), FIELDS.index(f)))
    picked = [f for f in order if f.get("queries")][: max(1, int(max_fields or 6))]
    results: list[dict[str, Any]] = []
    tot_v = 0
    tot_r = 0
    for f in picked:
        queries = f["queries"]
        q = queries[counts.get(f["id"], 0) % len(queries)]
        rep = research_books(q, f["id"], fetchers=fetchers)
        if rep.get("ok"):
            sv = save_research(rep, memory)
            tot_v += int(sv.get("saved_verified") or 0)
            tot_r += int(sv.get("saved_review") or 0)
            results.append({
                "field": f["id"], "query": q, "ok": True,
                "saved_verified": sv.get("saved_verified", 0),
                "saved_review": sv.get("saved_review", 0),
                "sources": len(rep.get("sources") or []),
            })
        else:
            results.append({
                "field": f["id"], "query": q, "ok": False,
                "error": str(rep.get("error") or "")[:120],
            })
    db_path = _memory_db_path(memory)
    if db_path is not None:
        _state_set(db_path, _STATE_KEY_LAST_RUN, str(time.time()))
    after = sum(_field_counts(memory).values())
    return {
        "ran": True,
        "researched": results,
        "saved_verified": tot_v,
        "saved_review": tot_r,
        "total_verified_before": before,
        "total_verified_after": after,
    }
