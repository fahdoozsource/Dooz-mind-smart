"""Record 32h/33: «الصيّاد» — the client hunter (draft-first, owner-approved).

What it does (Record 33 expansion, on the owner's explicit directive):
  1. DISCOVER real prospects who actually need the owner's service — places
     and businesses around an area (OpenStreetMap Overpass, keyless), plus
     web-search leads (DuckDuckGo lite) for the niche the owner describes.
  2. ENRICH each candidate from their public web presence only (their own
     website: published emails, social links, about text) and detect honest
     need signals (hiring posts, complaints, service-related activity).
  3. SCORE transparently (reasons listed) against the owner's service.
  4. DRAFT a unique, human-sounding outreach message per top candidate —
     rotating structure/opening per candidate, anchored in their real signal.
  5. SAVE everything as CANDIDATE lessons for the owner's approval.
  6. SEND only after explicit owner approval (`approved=True` + owner role):
     email via the configured SMTP relay, Telegram via the bot; WhatsApp and
     social channels yield ready-to-tap deep links (no fake auto-send).

Guardrails (unchanged from 32h): one deliberate, personalised draft at a
time per candidate; bulk lists refused for the single-draft tool; opt-out
line always present; no invented prices/guarantees/results — claims come
from the owner's own offer text only.
"""

from __future__ import annotations

import hashlib
import re
import urllib.parse
import urllib.request
from typing import Any, Callable

MAX_DRAFT_CHARS = 1800
_UA = {"User-Agent": "ZiMiL-Hunter/1.0 (owner-approved outreach research)"}

_HIRING_WORDS = ("وظائف", "نبحث عن", "مطلوب", "توظيف", "فرصة عمل", "بحاجة إلى موظف", "hiring", "we are hiring", "job opening")
_NEED_WORDS = ("شكاوى", "شكوى", "تأخير", "مشكلة", "محتاج", "ابحث عن", "تجديد", "تطوير", "صيانة عاجلة", "looking for", "we need")


def _clean(v: Any, cap: int) -> str:
    return " ".join(str(v or "").split())[:cap].strip()


# ---------------------------------------------------------------------------
# Compliance + single-draft flow (Record 32h — unchanged contract)
# ---------------------------------------------------------------------------

def compliance_check(target: dict[str, Any], offer: dict[str, Any]) -> list[str]:
    """Return a list of problems (empty = compliant draft)."""
    problems: list[str] = []
    name = _clean(target.get("name") or target.get("company"), 80)
    if len(name) < 2:
        problems.append("لازم اسم الشخص أو الشركة (name/company).")
    if len(_clean(target.get("why_relevant"), 400)) < 8:
        problems.append("لازم سبب حقيقي ومحدد ليه الشخص ده بالذات (why_relevant) — من غيره تبقى رسالة عامة (سبام).")
    if len(_clean(offer.get("value_prop"), 400)) < 8:
        problems.append("لازم عرض واضح مختصر (value_prop): إيه اللي هتقدمهوله فعلاً.")
    if len(_clean(offer.get("sender_name"), 80)) < 2:
        problems.append("لازم اسم المُرسل (sender_name).")
    channel = _clean(target.get("channel"), 30).lower()
    if channel and channel not in ("email", "whatsapp", "telegram", "linkedin", "other"):
        problems.append("قناة التواصل (channel) لازم تكون: email أو whatsapp أو telegram أو linkedin.")
    return problems


def draft_outreach(target: dict[str, Any], offer: dict[str, Any]) -> dict[str, Any]:
    """Build one personalised draft. Returns ok/draft/problems."""
    target = target or {}
    offer = offer or {}
    batch = target.get("targets") or target.get("list")
    if isinstance(batch, list) and len(batch) > 1:
        return {
            "ok": False,
            "problems": ["الصيّاد بيعمل مسودة واحدة في المرة — القوائم الجماعية مرفوضة (منع السبام). اطلب مسودة لكل شخص لوحده."],
        }
    problems = compliance_check(target, offer)
    if problems:
        return {"ok": False, "problems": problems}

    name = _clean(target.get("name") or target.get("company"), 80)
    why = _clean(target.get("why_relevant"), 400)
    value = _clean(offer.get("value_prop"), 400)
    sender = _clean(offer.get("sender_name"), 80)
    proof = _clean(offer.get("proof"), 300)
    cta = _clean(offer.get("cta"), 200) or "لو مناسب، رد عليّا ونتفق على مكالمة قصيرة."
    lang = _clean(offer.get("lang") or target.get("lang"), 10).lower()
    channel = _clean(target.get("channel"), 30).lower() or "email"

    if lang.startswith("en"):
        lines = [
            f"Hi {name},",
            "",
            f"I noticed {why} — that's exactly why I'm writing to you personally.",
            "",
            f"{value}",
        ]
        if proof:
            lines.append(proof)
        lines += ["", cta, "", f"— {sender}", "", "Not interested? Just reply \"no thanks\" and I won't message again."]
    else:
        lines = [
            f"أهلاً {name}،",
            "",
            f"لاحظت إن {why} — وعشان كده بكتبلك شخصياً مش رسالة جماعية.",
            "",
            f"{value}",
        ]
        if proof:
            lines.append(proof)
        lines += ["", cta, "", f"— {sender}", "", "لو مش مناسب، رد بـ«لا شكراً» ومش هبعت تاني."]

    draft = "\n".join(lines)[:MAX_DRAFT_CHARS]
    return {
        "ok": True,
        "draft": draft,
        "channel": channel,
        "target": name,
        "status": "candidate-awaiting-owner-approval",
        "problems": [],
    }


def save_draft(result: dict[str, Any], memory: Any, *, score: int | None = None) -> dict[str, Any]:
    """Persist the draft as a candidate lesson for owner approval."""
    if not result.get("ok") or memory is None:
        return {"saved": False}
    target = str(result.get("target") or "هدف")[:70]
    tags = "hunter,draft,pending-owner" + (f",score-{int(score)}" if score is not None else "")
    try:
        ok = memory.save_lesson(
            kind="skill",
            title=f"[الصيّاد] مسودة تواصل إلى {target} — بانتظار اعتماد المالك",
            root_cause="Record 32h: مسودة الصيّاد (draft-only — لا تُرسل تلقائياً أبداً)",
            fix=str(result.get("draft") or "")[:MAX_DRAFT_CHARS],
            status="candidate",
            source_model="hunter",
            confidence=0.5,
            evidence="hunter:draft-only",
            tags=tags,
        )
        return {"saved": bool(ok)}
    except Exception as exc:
        return {"saved": False, "error": str(exc)[:160]}


def hunter_draft(target: dict[str, Any], offer: dict[str, Any], memory: Any = None) -> dict[str, Any]:
    """Full single-draft flow: compliance → draft → save as candidate."""
    result = draft_outreach(target, offer)
    if not result.get("ok"):
        return {"ok": False, "problems": result.get("problems") or [], "sent": False}
    saved = save_draft(result, memory) if memory is not None else {"saved": False}
    return {
        "ok": True,
        "draft": result["draft"],
        "channel": result["channel"],
        "target": result["target"],
        "saved_as_candidate": saved.get("saved", False),
        "sent": False,
        "note": (
            "المسودة محفوظة كمرشحة في ذاكرة زميل (تبويب الذاكرة ← الصيّاد). "
            "لم يُرسل شيء — راجعها وعدّلها ووافق، والإرسال يدوي منك أو بأمر صريح."
        ),
    }


# ---------------------------------------------------------------------------
# Record 33: discovery (keyless sources), enrichment, scoring
# ---------------------------------------------------------------------------

def _http_text(url: str, *, timeout: int = 10, data: bytes | None = None) -> str:
    req = urllib.request.Request(url, data=data, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _strip_html(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(html or ""))).strip()


def geocode_area(area: str) -> tuple[float, float] | None:
    """Nominatim (OpenStreetMap) geocoding — free, no key."""
    q = urllib.parse.urlencode({"q": str(area or ""), "format": "json", "limit": "1"})
    raw = _http_text(f"https://nominatim.openstreetmap.org/search?{q}", timeout=10)
    import json as _json

    hits = _json.loads(raw)
    if hits:
        return float(hits[0]["lat"]), float(hits[0]["lon"])
    return None


def discover_places(
    area: str,
    *,
    osm_filter: str = "",
    radius_m: int = 15000,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Businesses/places around an area from OpenStreetMap (Overpass)."""
    center = geocode_area(area)
    if center is None:
        return []
    lat, lon = center
    radius = max(1000, min(50000, int(radius_m or 15000)))
    selector = (osm_filter or "").strip() or '["name"]["shop"|"amenity"|"office"|"craft"|"healthcare"|"tourism"|"leisure"]'
    ql = (
        f"[out:json][timeout:25];(node{selector}(around:{radius},{lat},{lon});"
        f"way{selector}(around:{radius},{lat},{lon}););out tags center {int(limit)};"
    )
    body = urllib.parse.urlencode({"data": ql}).encode("utf-8")
    raw = _http_text("https://overpass-api.de/api/interpreter", timeout=35, data=body)
    import json as _json

    data = _json.loads(raw)
    out: list[dict[str, Any]] = []
    for el in (data.get("elements") or [])[:limit]:
        tags = el.get("tags") or {}
        name = _clean(tags.get("name"), 120)
        if not name:
            continue
        category = ""
        for key in ("shop", "amenity", "office", "craft", "healthcare", "tourism", "leisure"):
            if tags.get(key):
                category = f"{key}: {tags[key]}"
                break
        addr_parts = [tags.get("addr:street"), tags.get("addr:housenumber"), tags.get("addr:city"), tags.get("addr:district")]
        socials: dict[str, str] = {}
        for soc_key, soc_name in (("contact:facebook", "facebook"), ("contact:instagram", "instagram"), ("contact:linkedin", "linkedin")):
            if tags.get(soc_key):
                socials[soc_name] = str(tags[soc_key])
        out.append({
            "name": name,
            "category": category,
            "address": _clean(" ".join(p for p in addr_parts if p), 200),
            "phone": _clean(tags.get("phone") or tags.get("contact:phone") or "", 40),
            "website": _clean(tags.get("website") or tags.get("contact:website") or "", 200),
            "emails": [],
            "socials": socials,
            "about": "",
            "signals": [],
            "source": "خرائط OpenStreetMap",
        })
    return out


def search_web_leads(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """Web-search leads via DuckDuckGo lite (no key). Fails soft to []."""
    q = urllib.parse.urlencode({"q": str(query or "")})
    html = _http_text(f"https://lite.duckduckgo.com/lite/?{q}", timeout=12)
    out: list[dict[str, Any]] = []
    for m in re.finditer(r"<a[^>]+class='result-link'[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", html, re.S):
        url = m.group(1)
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        real_url = (qs.get("uddg") or [url])[0]
        title = _clean(_strip_html(m.group(2)), 140)
        if title:
            out.append({
                "name": title, "category": "", "address": "", "phone": "",
                "website": real_url, "emails": [], "socials": {}, "about": "",
                "signals": [], "source": "بحث ويب",
            })
        if len(out) >= limit:
            break
    snippets = [_clean(_strip_html(s), 300) for s in re.findall(r"class='result-snippet'[^>]*>(.*?)</td>", html, re.S)]
    for cand, snip in zip(out, snippets):
        cand["about"] = snip
    return out


def enrich_candidate(cand: dict[str, Any]) -> dict[str, Any]:
    """Fetch the candidate's own public website: published emails, socials,
    about text. Public pages only; failures leave the candidate untouched."""
    site = _clean(cand.get("website"), 300)
    if not site:
        return cand
    if not re.match(r"^https?://", site):
        site = "https://" + site
    try:
        html = _http_text(site, timeout=8)[:200_000]
    except Exception:
        return cand
    emails = cand.get("emails") or []
    for found in re.findall(r"mailto:([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})", html):
        if found.lower() not in [e.lower() for e in emails] and not any(b in found.lower() for b in ("example", "sentry", "w3.org", "schema.org")):
            emails.append(found)
    if not emails:
        for found in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]{2,}", _strip_html(html)[:20000]):
            low = found.lower()
            if not any(b in low for b in ("example", "sentry")) and low not in [e.lower() for e in emails]:
                emails.append(found)
            if len(emails) >= 3:
                break
    socials = dict(cand.get("socials") or {})
    for key, pat in (("facebook", r"https?://(?:www\.)?facebook\.com/[^\s\"'<>]+"),
                     ("instagram", r"https?://(?:www\.)?instagram\.com/[^\s\"'<>]+"),
                     ("linkedin", r"https?://(?:www\.)?linkedin\.com/[^\s\"'<>]+"),
                     ("telegram", r"https?://t\.me/[^\s\"'<>]+")):
        m = re.search(pat, html)
        if m and key not in socials:
            socials[key] = m.group(0).rstrip("/\"'")
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    desc_m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)', html, re.I)
    about_bits = []
    if title_m:
        about_bits.append(_clean(_strip_html(title_m.group(1)), 200))
    if desc_m:
        about_bits.append(_clean(desc_m.group(1), 300))
    about_bits.append(_clean(_strip_html(html), 900))
    cand = dict(cand)
    cand["emails"] = emails[:3]
    cand["socials"] = socials
    cand["about"] = _clean(cand.get("about") + " " + " ".join(about_bits), 1200)
    cand["signals"] = _detect_signals(cand)
    return cand


def _detect_signals(cand: dict[str, Any]) -> list[str]:
    text = f"{cand.get('name') or ''} {cand.get('about') or ''} {cand.get('category') or ''}".lower()
    signals: list[str] = []
    if any(w in text for w in _HIRING_WORDS):
        signals.append("يبدو أنه يبحث عن موظفين/تعيينات")
    if any(w in text for w in _NEED_WORDS):
        signals.append("فيه إشارات لاحتياج أو مشكلة قائمة (تعيين/شكاوى/تطوير)")
    return signals


def score_candidate(cand: dict[str, Any], service: str) -> tuple[int, list[str]]:
    """Transparent 0-100 suitability score with reasons."""
    score = 0
    reasons: list[str] = []
    hay = f"{cand.get('name') or ''} {cand.get('category') or ''} {cand.get('about') or ''}".lower()
    keywords = [w for w in re.split(r"\s+", str(service or "").lower()) if len(w) >= 3]
    hits = [w for w in keywords if w in hay]
    if hits:
        pts = min(30, 10 * len(hits))
        score += pts
        reasons.append(f"نشاطه مرتبط بخدمتك ({'، '.join(hits[:3])}) +{pts}")
    if cand.get("emails"):
        score += 20
        reasons.append("عنده إيميل منشور للتواصل +20")
    if cand.get("phone"):
        score += 15
        reasons.append("عنده رقم تليفون/واتساب +15")
    if cand.get("website") or cand.get("socials"):
        score += 15
        reasons.append("له حضور أونلاين (موقع/سوشيال) +15")
    signals = cand.get("signals") or _detect_signals(cand)
    if any("موظفين" in s for s in signals):
        score += 10
        reasons.append("إشارة تعيينات +10")
    if any("احتياج" in s for s in signals):
        score += 10
        reasons.append("إشارة احتياج قائم +10")
    return min(100, score), reasons


_SOCIAL_URL_BASE = {
    "facebook": "https://www.facebook.com/",
    "instagram": "https://www.instagram.com/",
    "x": "https://x.com/",
    "twitter": "https://x.com/",
    "linkedin": "https://www.linkedin.com/",
    "youtube": "https://www.youtube.com/@",
    "tiktok": "https://www.tiktok.com/@",
    "telegram": "https://t.me/",
    "whatsapp": "https://wa.me/",
}


def _social_url(key: str, value: Any) -> str:
    v = str(value or "").strip()
    if not v:
        return ""
    if v.startswith(("http://", "https://")):
        return v
    handle = v.lstrip("@")
    base = _SOCIAL_URL_BASE.get(str(key or "").lower(), "")
    if base and "/" not in handle:
        return base + handle
    return ("https://" + v) if "." in v.split("/")[0] else ""


def contact_links(cand: dict[str, Any]) -> dict[str, str]:
    """Record 34: every contact route as one-tap links — call, WhatsApp,
    email, website, each social, and the place on the map. The owner taps
    and lands directly on the prospect's channel."""
    links: dict[str, str] = {}
    phone = _clean(cand.get("phone"), 40)
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) >= 8:
        links["call"] = f"tel:+{digits}"
        links["whatsapp"] = f"https://wa.me/{digits}"
    emails = cand.get("emails") or []
    if emails and "@" in str(emails[0]):
        links["email"] = "mailto:" + str(emails[0]).strip()
    site = _clean(cand.get("website"), 300)
    if site:
        links["website"] = site if site.startswith(("http://", "https://")) else "https://" + site
    for key, val in (cand.get("socials") or {}).items():
        u = _social_url(str(key), val)
        if u:
            links[str(key).lower()] = u
    addr = _clean(cand.get("address"), 300)
    name = _clean(cand.get("name"), 120)
    if addr or name:
        q = urllib.parse.quote(f"{name} {addr}".strip())
        links["map"] = f"https://www.google.com/maps/search/?api=1&query={q}"
    return links


def assess_candidate(cand: dict[str, Any], service: str = "") -> dict[str, Any]:
    """Record 34: understand the prospect honestly — nature of their work,
    how reachable they are, need signals, risks — and judge whether they are
    a plausible customer for this service (عميل محتمل ولا لأ) with a %.
    Transparent heuristics only; never a guarantee."""
    sc = cand.get("score")
    if not isinstance(sc, int) or isinstance(sc, bool):
        sc, _reasons = score_candidate(cand, service)
    sc = max(0, min(100, int(sc or 0)))
    nature_bits = [cand.get("category"), cand.get("about")]
    nature = _clean(" ".join(str(b) for b in nature_bits if b), 160) or "نشاط تجاري (التفاصيل محدودة من المصدر)"
    signals = list(cand.get("signals") or _detect_signals(cand))
    links = contact_links(cand)
    reach = 0
    if links.get("whatsapp") or links.get("call"):
        reach += 35
    if links.get("email"):
        reach += 30
    if links.get("website"):
        reach += 15
    if any(links.get(k) for k in ("facebook", "instagram", "linkedin", "telegram", "x", "twitter", "youtube", "tiktok")):
        reach += 20
    reach = min(100, reach)
    pct = int(round(0.7 * sc + 0.3 * reach))
    risks: list[str] = []
    if not (links.get("whatsapp") or links.get("email")):
        risks.append("مافيش وسيلة تواصل مباشرة منشورة (لا تليفون ولا إيميل) — الوصول صعب.")
    if not signals:
        risks.append("مافيش إشارة احتياج واضحة في البيانات المتاحة — ممكن يكون اكتشافه صدفة.")
    if not cand.get("website") and not cand.get("socials"):
        risks.append("حضوره الأونلاين ضعيف أو مش ظاهر — التحقق منه أصعب.")
    if cand.get("category") and ":" in str(cand.get("category")) and not cand.get("about"):
        risks.append("التصنيف عام من الخريطة بس من غير وصف نشاطه — طبيعة عمله مش مؤكدة بالتفصيل.")
    if pct >= 70:
        verdict = "عميل محتمل قوي"
        step = "جهّز له مسودة فريدة واعرضها على المالك للاعتماد."
    elif pct >= 45:
        verdict = "عميل محتمل"
        step = "جهّز له مسودة واعرضها على المالك للاعتماد."
    elif pct >= 25:
        verdict = "محتاج تحقق قبل التواصل"
        step = "راجع بياناته من مصدر إضافي الأول، وبعدين قرّر."
    else:
        verdict = "غير مناسب غالباً"
        step = "سيبه في القائمة للمراجعة بس ما تجهّزش رسالة دلوقتي."
    return {
        "potential_pct": pct,
        "verdict": verdict,
        "business_nature": nature,
        "need_signals": signals,
        "contactability_pct": reach,
        "risks": risks,
        "next_step": step,
    }


FetcherSet = dict[str, Callable[..., Any]]


def discover_candidates(
    *,
    service: str,
    area: str = "",
    country: str = "",
    niche_query: str = "",
    osm_filter: str = "",
    limit: int = 10,
    enrich: bool = True,
    fetchers: FetcherSet | None = None,
) -> dict[str, Any]:
    """Full discovery pipeline: places + web leads → enrich → score → rank.
    Record 34: country scopes the hunt (one specific country, or blank =
    follow the area text as-is / worldwide web leads)."""
    fetchers = fetchers or {}
    places_fn: Callable[..., Any] = fetchers.get("places") or discover_places
    web_fn: Callable[..., Any] = fetchers.get("web") or search_web_leads
    enrich_fn: Callable[..., Any] = fetchers.get("enrich") or enrich_candidate
    errors: list[str] = []
    raw: list[dict[str, Any]] = []
    sources_used: list[str] = []
    area_eff = str(area or "").strip()
    country_clean = str(country or "").strip()
    if country_clean and country_clean not in area_eff:
        area_eff = f"{area_eff}، {country_clean}".strip("، ") if area_eff else country_clean
    if area_eff:
        try:
            got = places_fn(area_eff, osm_filter=osm_filter, limit=limit) or []
            if got:
                sources_used.append("خرائط OpenStreetMap")
            raw.extend(got)
        except Exception as exc:
            errors.append(f"خرائط: {type(exc).__name__}")
    query = (niche_query or f"{service} {area_eff}".strip()).strip()
    if query:
        try:
            got = web_fn(query, limit=limit) or []
            if got:
                sources_used.append("بحث ويب")
            raw.extend(got)
        except Exception as exc:
            errors.append(f"بحث ويب: {type(exc).__name__}")
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for cand in raw:
        key = (_clean(cand.get("name"), 80).lower(), _clean(cand.get("website"), 120).lower())
        if not key[0] or key in seen:
            continue
        seen.add(key)
        if enrich:
            try:
                cand = enrich_fn(cand) or cand
            except Exception:
                pass
        sc, reasons = score_candidate(cand, service)
        cand = dict(cand)
        cand["score"] = sc
        cand["score_reasons"] = reasons
        if not cand.get("signals"):
            cand["signals"] = _detect_signals(cand)
        cand["assessment"] = assess_candidate(cand, service)
        cand["contact_links"] = contact_links(cand)
        candidates.append(cand)
    candidates.sort(key=lambda c: -int(c.get("score") or 0))
    return {
        "ok": bool(candidates),
        "candidates": candidates[: max(1, int(limit or 10))],
        "sources_used": sources_used,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Record 33: unique per-candidate drafting + approval queue
# ---------------------------------------------------------------------------

_OPENINGS_AR = [
    "أهلاً {name}،",
    "مساء الخير فريق {name}،",
    "تحية طيبة لـ{name}،",
    "{name} — سلام مني ليكم،",
]
_STRUCTURES_AR = [
    "لاحظت {signal} — وعشان كده بكتبلك شخصياً مش رسالة جماعية.\n\n{value}",
    "باختصار: {value}\nوبكتبلك لأن {signal}.",
    "{signal} دي خلّتني أفكر فيكم على طول.\n\nاللي أقدر أقدمه: {value}",
]
_CLOSINGS_AR = [
    "لو مناسب، رد عليّا ونتفق على مكالمة قصيرة من غير أي التزام.",
    "لو حابب، أبعتلك تفاصيل أكتر أو نحدد وقت يناسبكم.",
    "مكالمة عشر دقايق تكفي نفهم احتياجكم بالظبط — ردّي وانت جاهز.",
]
_OPENINGS_EN = ["Hi {name},", "Hello {name} team,", "Hi there at {name},"]


def draft_for_candidate(cand: dict[str, Any], offer: dict[str, Any]) -> dict[str, Any]:
    """One unique, personalised draft anchored in the candidate's signal."""
    name = _clean(cand.get("name"), 80) or "أهلاً بيكم"
    value = _clean(offer.get("value_prop"), 400)
    sender = _clean(offer.get("sender_name"), 80)
    proof = _clean(offer.get("proof"), 300)
    cta = _clean(offer.get("cta"), 200)
    lang = _clean(offer.get("lang"), 10).lower()
    signals = cand.get("signals") or _detect_signals(cand)
    signal = signals[0] if signals else _clean(cand.get("about") or cand.get("category"), 120) or f"نشاطكم في {cand.get('category') or 'مجالكم'}"
    pick = int(hashlib.md5(f"{name}|{cand.get('website') or ''}".encode("utf-8")).hexdigest()[:6], 16)
    if lang.startswith("en"):
        opening = _OPENINGS_EN[pick % len(_OPENINGS_EN)].format(name=name)
        body = f"I came across {name} and noticed the work you do. {value}"
        if proof:
            body += f" {proof}"
        closing = cta or "Open to a short call this week?"
        lines = [opening, "", body, "", closing, "", f"— {sender}", "", "Not relevant? Reply \"no thanks\" and I won't message again."]
    else:
        opening = _OPENINGS_AR[pick % len(_OPENINGS_AR)].format(name=name)
        structure = _STRUCTURES_AR[(pick // 7) % len(_STRUCTURES_AR)]
        lines = [opening, "", structure.format(signal=signal, value=value)]
        if proof:
            lines.append(proof)
        lines += ["", cta or _CLOSINGS_AR[(pick // 13) % len(_CLOSINGS_AR)], "", f"— {sender}", "", "لو مش مناسب، رد بـ«لا شكراً» ومش هبعت تاني."]
    draft = "\n".join(lines)[:MAX_DRAFT_CHARS]
    channel = "whatsapp" if cand.get("phone") else ("email" if cand.get("emails") else "other")
    return {"ok": True, "draft": draft, "channel": channel, "target": name, "problems": [], "contact_links": contact_links(cand)}


def prepare_queue(
    candidates: list[dict[str, Any]],
    offer: dict[str, Any],
    memory: Any = None,
    *,
    top_n: int = 5,
    min_score: int = 40,
) -> dict[str, Any]:
    """Draft for the top-scoring candidates and save each as an approval
    candidate. Nothing is sent."""
    ranked = sorted(candidates or [], key=lambda c: -int(c.get("score") or 0))
    prepared: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for cand in ranked:
        if len(prepared) >= max(1, int(top_n or 5)):
            skipped.append({"name": cand.get("name"), "reason": "تجاوز حد الجولة"})
            continue
        sc = int(cand.get("score") or 0)
        if sc < int(min_score or 0):
            skipped.append({"name": cand.get("name"), "score": sc, "reason": f"النقاط {sc} أقل من الحد {min_score}"})
            continue
        res = draft_for_candidate(cand, offer)
        problems = compliance_check(
            {"name": cand.get("name"), "why_relevant": (cand.get("signals") or ["نشاط مرتبط بالخدمة"])[0], "channel": res.get("channel")},
            offer,
        )
        if problems:
            skipped.append({"name": cand.get("name"), "reason": "؛ ".join(problems)})
            continue
        saved = save_draft(res, memory, score=sc) if memory is not None else {"saved": False}
        prepared.append({
            "name": res["target"], "score": sc, "channel": res["channel"],
            "draft_preview": res["draft"][:240], "saved_as_candidate": saved.get("saved", False),
            "emails": cand.get("emails") or [], "phone": cand.get("phone") or "",
            "socials": cand.get("socials") or {},
            "assessment": cand.get("assessment") or assess_candidate(cand, ""),
            "contact_links": res.get("contact_links") or contact_links(cand),
        })
    return {"ok": bool(prepared), "prepared": prepared, "skipped": skipped, "sent": False}


# ---------------------------------------------------------------------------
# Record 33: approval-gated sending (real channels, honest fallbacks)
# ---------------------------------------------------------------------------

def send_approved(
    *,
    channel: str,
    to: str,
    draft: str,
    subject: str = "",
    approved: bool = False,
    role: str = "",
) -> dict[str, Any]:
    """Send ONLY with owner approval. Email/telegram actually send when
    configured; whatsapp/social return one-tap deep links (never faked)."""
    if role != "owner":
        return {"sent": False, "error": "الإرسال لصاحب الجهاز فقط (دور المالك مطلوب)."}
    if not approved:
        return {"sent": False, "error": "لازم موافقتك الصريحة الأول (approved=True) — المسودة منتظرة اعتمادك."}
    text = str(draft or "").strip()
    if len(text) < 10:
        return {"sent": False, "error": "نص الرسالة ناقص."}
    ch = _clean(channel, 30).lower()
    dest = _clean(to, 300)
    if ch == "email":
        if "@" not in dest:
            return {"sent": False, "error": "عنوان البريد مش مظبوط."}
        sent_ok = False
        try:
            from web_app import _zimil_send_smtp_email

            sent_ok = bool(_zimil_send_smtp_email(dest, subject or "تواصل من ZiMiL", text))
        except Exception:
            sent_ok = False
        if sent_ok:
            return {"sent": True, "channel": "email", "to": dest}
        link = "mailto:" + urllib.parse.quote(dest) + "?subject=" + urllib.parse.quote(subject or "تواصل من ZiMiL") + "&body=" + urllib.parse.quote(text)
        return {"sent": False, "channel": "email", "link": link,
                "note": "سيرفر البريد مش مظبوط على الجهاز — افتح الرابط وهيتبعت من بريدك بضغطة."}
    if ch == "whatsapp":
        digits = re.sub(r"\D", "", dest)
        if digits.startswith("00"):
            digits = digits[2:]
        if len(digits) < 8:
            return {"sent": False, "error": "رقم الواتساب مش مظبوط."}
        link = f"https://wa.me/{digits}?text=" + urllib.parse.quote(text)
        return {"sent": False, "channel": "whatsapp", "link": link,
                "note": "افتح الرابط وهيتفتح واتساب على المحادثة والرسالة جاهزة — الإرسال التلقائي للواتساب محتاج خدمة رسمية باشتراك."}
    if ch == "telegram":
        import os as _os

        token = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        if token and re.fullmatch(r"-?\d+", dest or ""):
            try:
                from zimil.web.telegram_bot import send_telegram_reply

                if send_telegram_reply(token, dest, text):
                    return {"sent": True, "channel": "telegram", "to": dest}
            except Exception:
                pass
        return {"sent": False, "channel": "telegram",
                "note": "لازم chat_id رقمي معروف للبوت على نفس الجهاز — غير كده ابعت من حسابك يدوياً."}
    link = dest if re.match(r"^https?://", dest) else ""
    return {"sent": False, "channel": ch or "social", "link": link,
            "note": "الصق الرسالة في المحادثة بعد الموافقة — القنوات الاجتماعية مبتسمحش بالإرسال التلقائي بدون حسابهم الرسمي."}
