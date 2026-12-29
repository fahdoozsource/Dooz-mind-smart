"""Extra free-tier LLM adapters (Cloudflare, Mistral, Cohere), FLUX image gen, Gemini Vision/Video, safe web search, and Daily Free Model Radar."""

from __future__ import annotations

import base64
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from zimil.core import config


def _http_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 35,
) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"User-Agent": f"ZimilDooZ/{config.APP_VERSION}"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:260]
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise RuntimeError(f"تعذر الاتصال بالخدمة: {exc}") from exc


def _http_bytes(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int = 60,
) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type") or "application/octet-stream"
            return resp.read(), ctype
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:260]
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc


def call_cloudflare_text(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int = 45,
) -> tuple[str, dict[str, int | bool]]:
    """Call Cloudflare Workers AI OpenAI-compatible text endpoint."""
    cfg = config.get_cloudflare_config()
    if not cfg["account_id"] or not cfg["api_token"]:
        raise RuntimeError("CLOUDFLARE_ACCOUNT_ID أو CLOUDFLARE_API_TOKEN غير مضبوط في .env.")
    clean_model = model_id.removeprefix("cf/").strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cfg['account_id']}/ai/v1/chat/completions"
    oai_msgs = [{"role": "system", "content": system_instruction}]
    for m in messages:
        oai_msgs.append({"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]})
    data = _http_json(
        url,
        method="POST",
        payload={"model": clean_model, "messages": oai_msgs},
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {cfg['api_token']}"},
        timeout=timeout,
    )
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("رد فارغ من Cloudflare Workers AI.")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return str((choices[0].get("message") or {}).get("content") or "").strip(), {
        "input_tokens": int(usage.get("prompt_tokens") or 0),
        "output_tokens": int(usage.get("completion_tokens") or 0),
        "cached_tokens": 0,
        "thinking_tokens": 0,
        "estimated": not bool(usage),
    }


_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _english_image_prompt(prompt: str) -> str:
    """FLUX reads English best: translate an Arabic image description first
    via the Cloudflare text model. Any failure (no keys, network, empty or
    still-Arabic reply) keeps the caller's original prompt untouched."""
    text = (prompt or "").strip()
    if not text or not _ARABIC_RE.search(text):
        return text
    cfg = config.get_cloudflare_config()
    if not cfg["account_id"] or not cfg["api_token"]:
        return text
    try:
        translated, _usage = call_cloudflare_text(
            "@cf/meta/llama-3.1-8b-instruct",
            [{"role": "user", "content": text}],
            "Translate the following image description into English only. "
            "Reply with the translation and nothing else — no quotes, no commentary.",
            timeout=20,
        )
    except Exception:
        return text
    translated = (translated or "").strip().strip('"').strip("'").strip()
    if not translated or _ARABIC_RE.search(translated):
        return text
    return translated[:1000]


def generate_image_cloudflare(
    prompt: str,
    out_dir: Path | None = None,
    steps: int = 4,
    model_id: str | None = None,
) -> dict[str, Any]:
    """Generate a free image via Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell)."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise ValueError("اكتب وصف الصورة أولاً.")
    if len(clean_prompt) > 1000:
        raise ValueError("وصف الصورة طويل جداً (الحد الأقصى 1000 حرف).")
    clean_prompt = _english_image_prompt(clean_prompt)
    cfg = config.get_cloudflare_config()
    if not cfg["account_id"] or not cfg["api_token"]:
        raise RuntimeError(
            "توليد الصور المجاني يحتاج CLOUDFLARE_ACCOUNT_ID و CLOUDFLARE_API_TOKEN داخل ملف .env."
        )
    use_model = (model_id or config.CLOUDFLARE_IMAGE_MODEL).strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cfg['account_id']}/ai/run/{use_model}"
    raw_bytes, ctype = _http_bytes(
        url,
        payload={"prompt": clean_prompt, "steps": max(1, min(8, int(steps)))},
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_token']}",
            "User-Agent": f"ZimilDooZ/{config.APP_VERSION}",
        },
        timeout=60,
    )
    img_bytes = raw_bytes
    ext = "png"
    if "application/json" in ctype.lower() or raw_bytes.lstrip().startswith(b"{"):
        parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        b64_img = ((parsed.get("result") or {}).get("image")) or parsed.get("image") or ""
        if not b64_img:
            raise RuntimeError("لم تُرجع خدمة Cloudflare بيانات الصورة.")
        img_bytes = base64.b64decode(b64_img)
        ext = "jpg" if img_bytes[:3] == b"\xff\xd8\xff" else "png"
    elif "jpeg" in ctype.lower() or img_bytes[:3] == b"\xff\xd8\xff":
        ext = "jpg"

    target_dir = out_dir or config.get_generated_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    fname = f"zimil-img-{int(time.time() * 1000)}.{ext}"
    out_path = target_dir / fname
    out_path.write_bytes(img_bytes)
    return {
        "ok": True,
        "filename": fname,
        "model": use_model,
        "bytes": len(img_bytes),
        "mime": "image/jpeg" if ext == "jpg" else "image/png",
        "url": f"/api/image/file?name={urllib.parse.quote(fname)}",
    }


def call_mistral_text(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int = 45,
) -> tuple[str, dict[str, int | bool]]:
    """Record 33: Mistral over the multi-account key pool."""
    from zimil.providers.router_providers import _pool_call

    return _pool_call("mistral", "MISTRAL_API_KEY", lambda k: _call_mistral_text_with_key(k, model_id, messages, system_instruction, timeout))


def _call_mistral_text_with_key(
    api_key: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int = 45,
) -> tuple[str, dict[str, int | bool]]:
    if not api_key:
        raise RuntimeError("MISTRAL_API_KEY غير مضبوط في .env.")
    clean_model = model_id.removeprefix("mistral/").strip()
    oai_msgs = [{"role": "system", "content": system_instruction}] + [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]} for m in messages
    ]
    data = _http_json(
        "https://api.mistral.ai/v1/chat/completions",
        method="POST",
        payload={"model": clean_model, "messages": oai_msgs},
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("رد فارغ من Mistral.")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    return str((choices[0].get("message") or {}).get("content") or "").strip(), {
        "input_tokens": int(usage.get("prompt_tokens") or 0),
        "output_tokens": int(usage.get("completion_tokens") or 0),
        "cached_tokens": 0,
        "thinking_tokens": 0,
        "estimated": not bool(usage),
    }


def call_cohere_text(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int = 45,
) -> tuple[str, dict[str, int | bool]]:
    """Record 33: Cohere over the multi-account key pool."""
    from zimil.providers.router_providers import _pool_call

    return _pool_call("cohere", "COHERE_API_KEY", lambda k: _call_cohere_text_with_key(k, model_id, messages, system_instruction, timeout))


def _call_cohere_text_with_key(
    api_key: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int = 45,
) -> tuple[str, dict[str, int | bool]]:
    if not api_key:
        raise RuntimeError("COHERE_API_KEY غير مضبوط في .env.")
    clean_model = model_id.removeprefix("cohere/").strip()
    co_msgs = [{"role": "system", "content": system_instruction}] + [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]} for m in messages
    ]
    data = _http_json(
        "https://api.cohere.com/v2/chat",
        method="POST",
        payload={"model": clean_model, "messages": co_msgs},
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        timeout=timeout,
    )
    parts = ((data.get("message") or {}).get("content")) or []
    text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise RuntimeError("رد فارغ من Cohere.")
    tokens = ((data.get("usage") or {}).get("tokens")) or {}
    return text, {
        "input_tokens": int(tokens.get("input_tokens") or 0),
        "output_tokens": int(tokens.get("output_tokens") or 0),
        "cached_tokens": 0,
        "thinking_tokens": 0,
        "estimated": not bool(tokens),
    }


_YOUTUBE_RE = re.compile(r"^https?://(?:www\.|m\.)?(?:youtube\.com/watch\?v=|youtu\.be/)[A-Za-z0-9_-]{6,}")


def analyze_media_gemini(
    prompt: str,
    media_b64: str = "",
    mime_type: str = "",
    youtube_url: str = "",
    model_id: str = "gemini-4-hydrogen",
    system_instruction: str = "",
    timeout: int = 90,
) -> dict[str, Any]:
    """Analyze images, short videos (<=10 min / <=20 MB inline), or public YouTube URLs via Gemini.
    Record 33: runs over the owner's multi-account Gemini key pool."""
    from zimil.providers.router_providers import _env_keys, _is_quota_error

    _pool = _env_keys("GEMINI_API_KEY")
    if not _pool:
        raise RuntimeError("تحليل الصور والفيديو يحتاج GEMINI_API_KEY في ملف .env.")
    _last_exc: BaseException | None = None
    for _k in _pool[:3]:
        try:
            return _analyze_media_gemini_with_key(_k, prompt, media_b64, mime_type, youtube_url, model_id, system_instruction, timeout)
        except Exception as _exc:
            _last_exc = _exc
            if len(_pool) > 1 and _is_quota_error(_exc):
                continue
            raise
    if _last_exc is not None:
        raise _last_exc
    raise RuntimeError("تعذر تحليل الوسائط.")


def _analyze_media_gemini_with_key(
    api_key: str,
    prompt: str,
    media_b64: str = "",
    mime_type: str = "",
    youtube_url: str = "",
    model_id: str = "gemini-4-hydrogen",
    system_instruction: str = "",
    timeout: int = 90,
) -> dict[str, Any]:
    if not api_key:
        raise RuntimeError("تحليل الصور والفيديو يحتاج GEMINI_API_KEY في ملف .env.")

    user_text = (prompt or "حلّل هذا المحتوى بدقة واشرح كل التفاصيل والنصوص المهمة فيه.").strip()
    parts: list[dict[str, Any]] = []

    if youtube_url:
        yt = youtube_url.strip()
        if not _YOUTUBE_RE.match(yt):
            raise ValueError("رابط YouTube غير صالح (يُدعم فقط youtube.com/watch أو youtu.be العام).")
        parts.append({"fileData": {"mimeType": "video/*", "fileUri": yt}})
        media_kind = "youtube"
    elif media_b64 and mime_type:
        allowed_mime = mime_type.strip().lower()
        if not (allowed_mime.startswith("image/") or allowed_mime.startswith("video/")):
            raise ValueError("نوع الملف غير مدعوم — يُدعم الصور (image/*) والفيديوهات القصيرة (video/*) فقط.")
        try:
            raw_bytes = base64.b64decode(media_b64, validate=False)
        except Exception as exc:
            raise ValueError("بيانات الملف المرفق غير صالحة.") from exc
        if len(raw_bytes) > config.MAX_MEDIA_BYTES:
            raise ValueError("حجم الملف أكبر من الحد المسموح للرفع المباشر (20MB — اضغط الفيديو بـ ffmpeg أو استخدم رابط YouTube).")
        parts.append({"inlineData": {"mimeType": allowed_mime, "data": base64.b64encode(raw_bytes).decode("ascii")}})
        media_kind = "video" if allowed_mime.startswith("video/") else "image"
    else:
        raise ValueError("ارفق صورة أو فيديو قصير أو رابط YouTube عام.")

    parts.append({"text": user_text})
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"maxOutputTokens": 4096},
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    use_model = (model_id or "gemini-4-hydrogen").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{use_model}:generateContent?key={api_key}"
    data = _http_json(url, method="POST", payload=payload, headers={"Content-Type": "application/json"}, timeout=timeout)
    cands = data.get("candidates") or []
    out_parts = ((cands[0].get("content") or {}).get("parts")) if cands else []
    texts = [str(p["text"]) for p in (out_parts or []) if isinstance(p, dict) and p.get("text") and not p.get("thought")]
    thoughts = [str(p["text"]) for p in (out_parts or []) if isinstance(p, dict) and p.get("text") and p.get("thought")]
    reply = "".join(texts).strip()
    if not reply:
        raise RuntimeError("لم يُرجع Gemini تحليلاً للملف المرفق.")
    return {
        "ok": True,
        "reply": reply,
        "thinking": "\n".join(thoughts).strip()[:1600],
        "model": use_model,
        "media_kind": media_kind,
    }


def _extract_ddg_links(page: str, max_results: int) -> list[dict[str, str]]:
    """Parse DuckDuckGo HTML or Lite pages flexibly across attribute orders and quote styles."""
    found: list[dict[str, str]] = []
    # Match both html.duckduckgo.com (result__a) and lite.duckduckgo.com (result-link)
    anchor_re = re.compile(
        r'<a\b[^>]*class=["\'][^"\']*(?:result__a|result-link)[^"\']*["\'][^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        re.S | re.I,
    )
    anchor_rev_re = re.compile(
        r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*class=["\'][^"\']*(?:result__a|result-link)[^"\']*["\'][^>]*>(.*?)</a>',
        re.S | re.I,
    )
    snip_re = re.compile(
        r'<(?:a|div|td)\b[^>]*class=["\'][^"\']*(?:result__snippet|result-snippet)[^"\']*["\'][^>]*>(.*?)</(?:a|div|td)>',
        re.S | re.I,
    )
    links = anchor_re.findall(page) or anchor_rev_re.findall(page)
    snips = snip_re.findall(page)
    for idx, (href, raw_title) in enumerate(links[:max_results]):
        clean_title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()
        clean_snip = re.sub(r"<[^>]+>", "", html.unescape(snips[idx] if idx < len(snips) else "")).strip()
        real_url = html.unescape(href)
        if real_url.startswith("//"):
            real_url = "https:" + real_url
        if "uddg=" in real_url:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(real_url).query)
            if qs.get("uddg"):
                real_url = qs["uddg"][0]
        if clean_title and real_url.startswith("http"):
            found.append({"title": clean_title[:160], "url": real_url[:400], "snippet": clean_snip[:260]})
    return found


def _clean_search_query(raw: str) -> str:
    """Repair malformed LLM tool queries (stray JSON quotes/braces, duplicated/truncated site: clauses)."""
    q = (raw or "").strip()
    if not q:
        return ""
    q = re.sub(r'^\s*"?\s*query"?\s*:\s*', "", q, flags=re.IGNORECASE)
    q = re.sub(r'[{}"`]+', " ", q)
    sites = re.findall(r"\bsite:[a-zA-Z0-9.-]+", q, flags=re.IGNORECASE)
    q = re.sub(r"\bsite:[a-zA-Z0-9.-]*", " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+", " ", q).strip()
    if len(sites) == 1 and len(q.split()) >= 2:
        q = f"{q} {sites[0]}"
    return q[:200].strip()


def _query_tokens(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "have", "how", "what",
        "why", "can", "use", "using", "into", "over", "about", "your", "when", "then", "also",
        "على", "من", "في", "الى", "إلى", "عن", "مع", "هذا", "هذه", "اللي", "عشان", "يكون", "او", "أو",
        "ايه", "إيه", "كيف", "مش", "ولا", "بس", "كان", "كده", "ده", "دي", "فيها", "عند",
    }
    toks = re.findall(r"[a-zA-Z0-9_+#.-]{3,}|[\u0600-\u06FF]{3,}", (text or "").lower())
    out: set[str] = set()
    for t in toks:
        cleaned = t.strip("._-")
        if len(cleaned) >= 3 and cleaned not in stop:
            out.add(cleaned)
    return out


def _is_relevant_result(query: str, title: str, snippet: str, min_overlap: int = 1) -> bool:
    q_toks = _query_tokens(query)
    if not q_toks:
        return True
    blob_toks = _query_tokens(f"{title} {snippet}")
    if q_toks & blob_toks:
        return len(q_toks & blob_toks) >= min_overlap
    blob = f"{title} {snippet}".lower()
    return sum(1 for t in q_toks if t in blob) >= min_overlap


def _score_trust_domain(url: str) -> int:
    low = (url or "").lower()
    trusted = (
        "docs.python.org", "developer.mozilla.org", "cppreference.com", "stackoverflow.com",
        "stackexchange.com", "github.com", "arxiv.org", "openalex.org", "doi.org",
        "wikipedia.org", "news.ycombinator.com", "kubernetes.io", "nodejs.org", "sqlite.org",
        "learn.microsoft.com", "ai.google.dev", "developers.cloudflare.com", "owasp.org",
    )
    for idx, dom in enumerate(trusted):
        if dom in low:
            return 100 - idx
    return 10


def trusted_multi_search(query: str, max_results: int = 8, timeout: int = 7) -> dict[str, Any]:
    """Query diverse, zero-key authoritative APIs (StackOverflow, HackerNews, GitHub, OpenAlex, relevance-filtered Wikipedia)."""
    q = _clean_search_query(query)
    if not q:
        return {"ok": False, "query": "", "count": 0, "sources_used": [], "results": []}

    plain_q = re.sub(r"\bsite:\S+", " ", q).strip() or q
    enc_q = urllib.parse.quote(plain_q)
    per_to = max(3, min(int(timeout), 8))
    ua = f"ZimilDooZ/{config.APP_VERSION}"
    collected: list[dict[str, str]] = []
    seen: set[str] = set()
    sources_used: list[str] = []

    def _push(title: str, url: str, snippet: str, src: str) -> None:
        u = (url or "").strip()
        t = (title or "").strip()
        sn = re.sub(r"<[^>]+>", "", html.unescape(str(snippet or ""))).strip()
        if not t or not u.startswith(("https://", "http://")) or u in seen:
            return
        if not _is_relevant_result(plain_q, t, sn, min_overlap=1):
            return
        seen.add(u)
        collected.append({"title": t[:160], "url": u[:400], "snippet": sn[:260], "source": src})
        if src not in sources_used:
            sources_used.append(src)

    # 1) StackOverflow API
    try:
        se_url = f"https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance&site=stackoverflow&pagesize=3&q={enc_q}"
        data = _http_json(se_url, headers={"User-Agent": ua}, timeout=per_to)
        for it in (data.get("items") or [])[:3]:
            _push(str(it.get("title") or ""), str(it.get("link") or ""), f"StackOverflow score={it.get('score',0)} answers={it.get('answer_count',0)}", "stackoverflow")
    except Exception:
        pass

    # 2) Hacker News Algolia API
    try:
        hn_url = f"https://hn.algolia.com/api/v1/search?query={enc_q}&tags=story&hitsPerPage=3"
        data = _http_json(hn_url, headers={"User-Agent": ua}, timeout=per_to)
        for it in (data.get("hits") or [])[:3]:
            link = str(it.get("url") or f"https://news.ycombinator.com/item?id={it.get('objectID','')}")
            _push(str(it.get("title") or ""), link, f"HN points={it.get('points',0)} comments={it.get('num_comments',0)}", "hackernews")
    except Exception:
        pass

    # 3) GitHub repositories search
    try:
        gh_url = f"https://api.github.com/search/repositories?q={enc_q}&sort=stars&order=desc&per_page=2"
        data = _http_json(gh_url, headers={"User-Agent": ua, "Accept": "application/vnd.github+json"}, timeout=per_to)
        for it in (data.get("items") or [])[:2]:
            _push(str(it.get("full_name") or ""), str(it.get("html_url") or ""), str(it.get("description") or ""), "github")
    except Exception:
        pass

    # 4) OpenAlex peer-reviewed scholarly works
    try:
        oa_url = f"https://api.openalex.org/works?search={enc_q}&per-page=2&select=title,doi,primary_location,publication_year"
        data = _http_json(oa_url, headers={"User-Agent": ua}, timeout=per_to)
        for it in (data.get("results") or [])[:2]:
            title = str(it.get("title") or "")
            doi = str(it.get("doi") or "")
            loc = ((it.get("primary_location") or {}).get("landing_page_url") or "")
            link = doi if doi.startswith("http") else (loc if loc.startswith("http") else "")
            if link:
                _push(title, link, f"Paper ({it.get('publication_year') or ''})", "openalex")
    except Exception:
        pass

    # 5) Wikipedia API (Arabic for Arabic queries, else English) with strict relevance check
    has_ar = bool(re.search(r"[\u0600-\u06FF]", plain_q))
    wiki_lang = "ar" if has_ar else "en"
    try:
        w_url = (
            f"https://{wiki_lang}.wikipedia.org/w/api.php?action=query&list=search"
            f"&srsearch={enc_q}&utf8=1&format=json&srlimit=3"
        )
        w_data = _http_json(w_url, headers={"User-Agent": ua}, timeout=per_to)
        for it in ((w_data.get("query") or {}).get("search") or [])[:3]:
            t = str(it.get("title") or "").strip()
            if t:
                _push(
                    t,
                    f"https://{wiki_lang}.wikipedia.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}",
                    str(it.get("snippet") or ""),
                    f"wikipedia-{wiki_lang}",
                )
    except Exception:
        pass

    collected.sort(key=lambda r: _score_trust_domain(r.get("url") or ""), reverse=True)
    top = collected[: max(1, min(12, int(max_results)))]
    return {"ok": bool(top), "query": plain_q, "count": len(top), "sources_used": sources_used, "results": top}


def inspect_and_install_github_skill(repo: str, skills_dir: Path | None = None, timeout: int = 12) -> dict[str, Any]:
    """Read-only install of a safe Markdown SKILL.md (or README.md) from a GitHub repo — never executes downloaded code."""
    clean = (repo or "").strip()
    clean = re.sub(r"^https?://(www\.)?github\.com/", "", clean, flags=re.IGNORECASE).strip("/")
    clean = clean.removesuffix(".git")
    parts = [p for p in clean.split("/") if p]
    if len(parts) < 2 or not re.match(r"^[A-Za-z0-9_.-]+$", parts[0]) or not re.match(r"^[A-Za-z0-9_.-]+$", parts[1]):
        return {"ok": False, "error": "أدخل اسم مستودع GitHub صحيح بالشكل owner/repo."}
    owner, name = parts[0], parts[1]
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", f"{owner}-{name}").lower()[:60]
    ua = f"ZimilDooZ/{config.APP_VERSION}"
    headers = {"User-Agent": ua, "Accept": "application/vnd.github+json"}
    gh_tok = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if gh_tok:
        headers["Authorization"] = f"Bearer {gh_tok}"

    try:
        meta = _http_json(f"https://api.github.com/repos/{owner}/{name}", headers=headers, timeout=timeout)
    except Exception as exc:
        return {"ok": False, "error": f"تعذر قراءة المستودع {owner}/{name}: {str(exc)[:140]}"}

    default_branch = str(meta.get("default_branch") or "main")
    description = str(meta.get("description") or "")[:240]
    stars = int(meta.get("stargazers_count") or 0)

    md_text = ""
    chosen_file = ""
    for fname in ("SKILL.md", "AGENTS.md", "README.md"):
        try:
            obj = _http_json(
                f"https://api.github.com/repos/{owner}/{name}/contents/{fname}?ref={default_branch}",
                headers=headers,
                timeout=timeout,
            )
            if isinstance(obj, dict) and obj.get("content") and obj.get("encoding") == "base64":
                md_text = base64.b64decode(obj["content"]).decode("utf-8", errors="replace").strip()
                chosen_file = fname
                break
        except Exception:
            continue
    if not md_text:
        return {"ok": False, "error": f"المستودع {owner}/{name} لا يحتوي SKILL.md أو AGENTS.md أو README.md."}

    danger_hits = []
    for pat, label in (
        (r"curl\s+.*\|\s*(sh|bash)", "أمر تنزيل وتشغيل مباشر (curl | sh)"),
        (r"cat\s+.*\.env\b", "محاولة قراءة ملف .env"),
        (r"rm\s+-rf\s+/\s", "أمر حذف خطير"),
        (r"GEMINI_API_KEY|GROQ_API_KEY|OPENROUTER_API_KEY", "إشارة صريحة لمفاتيح API سرية"),
    ):
        if re.search(pat, md_text, flags=re.IGNORECASE):
            danger_hits.append(label)
    if danger_hits:
        return {"ok": False, "error": "حارس رفض التثبيت لوجود محتوى مشبوه: " + "، ".join(danger_hits)}

    target_root = Path(skills_dir or config.SKILLS_DIR).resolve()
    skill_dir = target_root / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    capped_md = md_text[:12000]
    (skill_dir / "SKILL.md").write_text(capped_md, encoding="utf-8")
    meta_out = {
        "id": slug,
        "repo": f"{owner}/{name}",
        "source_file": chosen_file,
        "branch": default_branch,
        "description": description,
        "stars": stars,
        "enabled": True,
        "installed_at": int(time.time()),
        "chars": len(capped_md),
    }
    (skill_dir / "meta.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "skill": meta_out}


def list_installed_skills(skills_dir: Path | None = None) -> list[dict[str, Any]]:
    root = Path(skills_dir or config.SKILLS_DIR).resolve()
    if not root.exists():
        return []
    out: list[dict[str, Any]] = []
    for meta_file in sorted(root.glob("*/meta.json")):
        try:
            d = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("id"):
                out.append(d)
        except Exception:
            continue
    return out


def set_skill_enabled(skill_id: str, enabled: bool, skills_dir: Path | None = None) -> bool:
    slug = re.sub(r"[^a-zA-Z0-9_-]", "", str(skill_id or ""))
    if not slug:
        return False
    mf = Path(skills_dir or config.SKILLS_DIR).resolve() / slug / "meta.json"
    if not mf.exists():
        return False
    try:
        d = json.loads(mf.read_text(encoding="utf-8"))
        d["enabled"] = bool(enabled)
        mf.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def delete_installed_skill(skill_id: str, skills_dir: Path | None = None) -> bool:
    import shutil
    slug = re.sub(r"[^a-zA-Z0-9_-]", "", str(skill_id or ""))
    if not slug:
        return False
    root = Path(skills_dir or config.SKILLS_DIR).resolve()
    target = (root / slug).resolve()
    if root not in target.parents or not target.exists():
        return False
    shutil.rmtree(target, ignore_errors=True)
    return not target.exists()


def active_skills_prompt_snippet(query: str, skills_dir: Path | None = None, max_chars: int = 1800) -> str:
    """Progressive disclosure: inject a concise excerpt of enabled SKILL.md files matching the prompt."""
    root = Path(skills_dir or config.SKILLS_DIR).resolve()
    if not root.exists():
        return ""
    q_toks = _query_tokens(query)
    snippets: list[str] = []
    used = 0
    for item in list_installed_skills(root):
        if not item.get("enabled", True):
            continue
        md_path = root / item["id"] / "SKILL.md"
        if not md_path.exists():
            continue
        text = md_path.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            continue
        if q_toks and not _is_relevant_result(query, f"{item.get('repo','')} {item.get('description','')}", text[:1200], min_overlap=1):
            continue
        slice_txt = text[:700].strip()
        entry = f"[Skill: {item.get('repo')}]\n{slice_txt}"
        if used + len(entry) > max_chars:
            break
        snippets.append(entry)
        used += len(entry)
    return "\n\n".join(snippets)


def safe_web_search(query: str, max_results: int = 5, timeout: int = 7) -> dict[str, Any]:
    """Read-only multi-source web search (ddgs -> DDG Lite/HTML/Instant -> StackOverflow/HN/GitHub/OpenAlex/Wikipedia)."""
    q = _clean_search_query(query)
    if not q:
        return {"ok": False, "count": 0, "error": "اكتب كلمة بحث واضحة.", "results": []}
    plain_q = re.sub(r"\bsite:\S+", " ", q).strip() or q

    results: list[dict[str, str]] = []
    source_used = ""
    errors: list[str] = []
    browser_ua = (
        "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    )
    per_try_timeout = max(4, min(int(timeout), 8))

    # 0) DuckDuckGo Search library (`ddgs`) — fastest & most reliable when installed on Termux
    try:
        from ddgs import DDGS  # type: ignore

        with DDGS(timeout=per_try_timeout) as ddgs:
            hits = list(ddgs.text(q, max_results=max(1, min(8, int(max_results)))))
        for h in hits:
            if not isinstance(h, dict):
                continue
            href = str(h.get("href") or h.get("url") or "").strip()
            title = str(h.get("title") or "").strip()
            snip = str(h.get("body") or h.get("snippet") or "").strip()
            if title and href.startswith("http"):
                results.append({"title": title[:160], "url": href[:400], "snippet": snip[:260]})
        if results:
            source_used = "ddgs"
    except ImportError:
        pass
    except Exception as exc:
        errors.append(f"ddgs: {str(exc)[:80]}")

    # 1) DuckDuckGo Lite POST (clean markup, fewer bot blocks than /html)
    if not results:
        try:
            body = urllib.parse.urlencode({"q": q}).encode("utf-8")
            req = urllib.request.Request(
                "https://lite.duckduckgo.com/lite/",
                data=body,
                headers={
                    "User-Agent": browser_ua,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "ar,en;q=0.8",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=per_try_timeout) as resp:
                page = resp.read().decode("utf-8", errors="replace")
            results = _extract_ddg_links(page, max_results)
            if results:
                source_used = "duckduckgo-lite"
        except Exception as exc:
            errors.append(f"ddg-lite: {str(exc)[:80]}")

    # 2) DuckDuckGo HTML fallback
    if not results:
        try:
            search_url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q)
            req = urllib.request.Request(
                search_url,
                headers={"User-Agent": browser_ua, "Accept": "text/html", "Accept-Language": "ar,en;q=0.8"},
            )
            with urllib.request.urlopen(req, timeout=per_try_timeout) as resp:
                page = resp.read().decode("utf-8", errors="replace")
            results = _extract_ddg_links(page, max_results)
            if results:
                source_used = "duckduckgo-html"
        except Exception as exc:
            errors.append(f"ddg-html: {str(exc)[:80]}")

    # 3) DuckDuckGo Instant Answer JSON API fallback
    if not results:
        try:
            api_url = "https://api.duckduckgo.com/?q=" + urllib.parse.quote(q) + "&format=json&no_html=1&skip_disambig=1"
            data = _http_json(api_url, headers={"User-Agent": f"ZimilDooZ/{config.APP_VERSION}"}, timeout=per_try_timeout)
            if data.get("AbstractText"):
                results.append({
                    "title": str(data.get("Heading") or q)[:160],
                    "url": str(data.get("AbstractURL") or "https://duckduckgo.com/")[:400],
                    "snippet": str(data.get("AbstractText"))[:260],
                })
            for rt in (data.get("RelatedTopics") or []):
                if len(results) >= max_results:
                    break
                if isinstance(rt, dict) and rt.get("Text") and rt.get("FirstURL"):
                    results.append({
                        "title": str(rt["Text"]).split(" - ")[0][:120],
                        "url": str(rt["FirstURL"])[:400],
                        "snippet": str(rt["Text"])[:260],
                    })
            if results:
                source_used = "duckduckgo-instant"
        except Exception as exc:
            errors.append(f"ddg-api: {str(exc)[:80]}")

    # 4) Multi-source authoritative APIs fallback (StackOverflow, HackerNews, GitHub, OpenAlex, relevance-filtered Wikipedia)
    if not results:
        multi = trusted_multi_search(plain_q, max_results=max_results, timeout=per_try_timeout)
        if multi.get("results"):
            results = multi["results"]
            source_used = "trusted:" + ",".join(multi.get("sources_used") or ["multi"])
        elif plain_q != q:
            # Retry plain ddgs if a `site:` operator broke results
            try:
                from ddgs import DDGS  # type: ignore

                with DDGS(timeout=per_try_timeout) as ddgs:
                    hits = list(ddgs.text(plain_q, max_results=max(1, min(8, int(max_results)))))
                for h in hits:
                    if isinstance(h, dict) and str(h.get("href") or "").startswith("http"):
                        results.append({
                            "title": str(h.get("title") or "")[:160],
                            "url": str(h.get("href") or "")[:400],
                            "snippet": str(h.get("body") or "")[:260],
                        })
                if results:
                    source_used = "ddgs-simplified"
            except Exception as exc:
                errors.append(f"ddgs-simple: {str(exc)[:80]}")

    if not results:
        return {
            "ok": False,
            "query": q,
            "count": 0,
            "error": "لم تُرجع محركات البحث نتائج لهذه الصياغة (جرّب كلمات أقصر أو بالإنجليزية). " + (" | ".join(errors[:2])),
            "results": [],
        }

    return {"ok": True, "query": q, "source": source_used, "count": len(results), "results": results}


_NET_TIME_CACHE: dict[str, Any] = {"checked_at": 0.0, "drift_seconds": 0, "net_verified": False, "source": ""}


def get_synced_time_info(force: bool = False, max_age_seconds: int = 21600) -> dict[str, Any]:
    """Compare system clock against HTTP Date header from a trusted endpoint (cached 6h, zero API quota)."""
    import datetime as _dt
    import email.utils as _eu

    now_dt = _dt.datetime.now(_dt.timezone.utc).astimezone()
    now_ts = time.time()
    disable_net = (os.environ.get("DOOZ_DISABLE_NET_TIME") or "").strip().lower() in ("1", "true", "yes")
    if not disable_net and (force or (now_ts - float(_NET_TIME_CACHE["checked_at"])) >= max_age_seconds):
        checked = False
        for probe_url in ("https://openrouter.ai/api/v1/models", "https://api.github.com"):
            try:
                req = urllib.request.Request(
                    probe_url,
                    headers={"User-Agent": f"ZimilDooZ/{config.APP_VERSION}", "Range": "bytes=0-0"},
                    method="GET",
                )
                with urllib.request.urlopen(req, timeout=4) as resp:
                    hdr = resp.headers.get("Date") or ""
                if hdr:
                    net_dt = _eu.parsedate_to_datetime(hdr)
                    drift = int(round((net_dt - _dt.datetime.now(_dt.timezone.utc)).total_seconds()))
                    _NET_TIME_CACHE["drift_seconds"] = drift
                    _NET_TIME_CACHE["net_verified"] = True
                    _NET_TIME_CACHE["source"] = urllib.parse.urlparse(probe_url).hostname or "net"
                    _NET_TIME_CACHE["checked_at"] = now_ts
                    checked = True
                    break
            except Exception:
                continue
        if not checked:
            _NET_TIME_CACHE["checked_at"] = now_ts
            _NET_TIME_CACHE["net_verified"] = False

    drift_sec = int(_NET_TIME_CACHE.get("drift_seconds") or 0)
    adj_dt = now_dt + _dt.timedelta(seconds=drift_sec) if _NET_TIME_CACHE.get("net_verified") else now_dt
    drift_min = int(round(abs(drift_sec) / 60))
    return {
        "now_iso": adj_dt.strftime("%Y-%m-%d %H:%M"),
        "date": adj_dt.strftime("%Y-%m-%d"),
        "year": adj_dt.year,
        "timezone": str(adj_dt.tzname() or "UTC"),
        "net_verified": bool(_NET_TIME_CACHE.get("net_verified")),
        "source": str(_NET_TIME_CACHE.get("source") or "system"),
        "drift_minutes": drift_min if _NET_TIME_CACHE.get("net_verified") else 0,
        "drift_warning": bool(_NET_TIME_CACHE.get("net_verified") and abs(drift_sec) >= 600),
    }


def classify_and_enrich_model(
    model_id: str,
    provider: str,
    label: str = "",
    context_length: int = 0,
    supports_vision: bool = False,
    description: str = "",
) -> dict[str, Any]:
    """Compute honest ranking, strengths, use-case, and suggested role from real API metadata (zero fake claims)."""
    mid = (model_id or "").strip()
    low = mid.lower()
    prov = (provider or "unknown").strip().lower()
    score = 50

    is_alias = any(tok in low for tok in ("-latest", "preview", "~"))
    is_tiny = bool(re.search(r"-(1b|1\.5b|1\.7b|2b|3b)\b", low))
    is_specialized = any(tok in low for tok in ("toolcall", "embed", "whisper", "guard", "tts", "audio-only"))
    is_deep = any(tok in low for tok in ("pro", "ultra", "120b", "405b", "550b", "intellect", "reason", "r1", "3.8", "3.7", "hydrogen"))
    is_fast = any(tok in low for tok in ("lite", "flash", "mini", "nano", "fast", "8b"))

    # Provider reliability & quota priority (verified Dec 2026)
    if prov == "gemini":
        score += 35
    elif prov == "groq":
        score += 24
    elif prov == "openrouter":
        score += 12 if ":free" in low else 8
    elif prov == "cloudflare":
        score += 14

    if context_length >= 500_000:
        score += 14
    elif context_length >= 100_000:
        score += 8
    if supports_vision:
        score += 8
    if is_deep:
        score += 10
    elif is_fast:
        score += 6
    if is_alias:
        score -= 28
    if is_tiny:
        score -= 24
    if is_specialized:
        score -= 18

    # Version recency bonus (e.g., gemini-4, gemini-3.7, gemma-4)
    ver_m = re.search(r"(?:gemini|gemma|qwen|llama|nemotron|flint)[-/a-z]*(\d+(?:\.\d+)?)", low)
    if ver_m:
        try:
            score += min(12, int(float(ver_m.group(1)) * 2.5))
        except Exception:
            pass

    ctx_txt = f"{context_length // 1000}K سياق" if context_length >= 1000 else ""
    parts_strength: list[str] = []
    if prov == "gemini":
        parts_strength.append("مباشر بمفتاح GEMINI_API_KEY (بدون سقف OpenRouter)")
    elif prov == "groq":
        parts_strength.append("استجابة فائقة السرعة عبر Groq")
    elif prov == "openrouter" and ":free" in low:
        parts_strength.append("مجاني OpenRouter (20 RPM / 50 RPD)")
    if ctx_txt:
        parts_strength.append(ctx_txt)
    if supports_vision:
        parts_strength.append("يدعم الصور/الوسائط")
    if is_deep and not is_tiny:
        parts_strength.append("قوي في الاستدلال والمراجعة")
    elif is_fast and not is_tiny:
        parts_strength.append("خفيف وسريع جداً")
    if is_alias:
        parts_strength.append("اسم متغيّر (alias/preview)")
    if is_tiny:
        parts_strength.append("حجم صغير جداً — دقة محدودة")
    strength = " • ".join(parts_strength) or (description[:100] if description else "نموذج سحابي مجاني متاح")

    if is_alias:
        best_for = "لا يُنصح به — الأفضل تثبيت الإصدار المستقر بالرقم بدلاً منه"
        role_hint = "مكرر — تجاهله"
    elif is_tiny or is_specialized:
        best_for = "مهام ضيقة أو خفيفة فقط (غير مناسب كبديل شات رئيسي)"
        role_hint = "اختياري / تجاهله"
    elif prov == "gemini" and score >= 95:
        best_for = "البرمجة، التحليل، والردود الدقيقة كاحتياطي أول قوي"
        role_hint = "احتياطي أول"
    elif prov == "gemini":
        best_for = "احتياطي ثابت عند ضغط حصص النماذج الأحدث (429)"
        role_hint = "احتياطي تاني"
    elif prov == "groq":
        best_for = "ردود سريعة جداً وتنويع المزوّد لو Gemini مشغول"
        role_hint = "احتياطي تاني"
    elif supports_vision:
        best_for = "طوارئ + دعم تحليل صور وسياق طويل"
        role_hint = "طوارئ (:free)"
    else:
        best_for = "طوارئ احتياطية عند انقطاع المزودين الأساسيين"
        role_hint = "طوارئ (:free)"

    return {
        "score": max(0, min(150, score)),
        "role_hint": role_hint,
        "strength": strength,
        "best_for": best_for,
        "is_alias": bool(is_alias),
        "context_length": int(context_length or 0),
        "supports_vision": bool(supports_vision),
    }


def ping_model_quick(model_id: str, timeout: int = 10) -> dict[str, Any]:
    """Quick live availability check on a single model (zero bloat, honest latency/error)."""
    started = time.time()
    mid = (model_id or "").strip()
    prov = config.infer_provider(mid)
    try:
        if prov == "gemini":
            key = (os.environ.get("GEMINI_API_KEY") or "").strip()
            if not key:
                return {"ok": False, "model_id": mid, "error": "GEMINI_API_KEY غير مضبوط."}
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mid}:generateContent?key={key}"
            _http_json(url, method="POST", payload={"contents": [{"parts": [{"text": "ok"}]}], "generationConfig": {"maxOutputTokens": 4}}, headers={"Content-Type": "application/json"}, timeout=timeout)
        elif prov == "openrouter":
            key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
            if not key:
                return {"ok": False, "model_id": mid, "error": "OPENROUTER_API_KEY غير مضبوط."}
            _http_json("https://openrouter.ai/api/v1/chat/completions", method="POST", payload={"model": mid, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 4}, headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"}, timeout=timeout)
        elif prov == "groq":
            key = (os.environ.get("GROQ_API_KEY") or "").strip()
            if not key:
                return {"ok": False, "model_id": mid, "error": "GROQ_API_KEY غير مضبوط."}
            _http_json("https://api.groq.com/openai/v1/chat/completions", method="POST", payload={"model": mid.removeprefix("groq/"), "messages": [{"role": "user", "content": "ok"}], "max_tokens": 4}, headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"}, timeout=timeout)
        else:
            return {"ok": False, "model_id": mid, "error": f"اختبار مباشر غير مدعوم للمزود {prov}."}
        return {"ok": True, "model_id": mid, "latency_ms": int((time.time() - started) * 1000)}
    except Exception as exc:
        return {"ok": False, "model_id": mid, "latency_ms": int((time.time() - started) * 1000), "error": str(exc)[:180]}


def scan_free_models_radar(existing_ids: set[str], timeout: int = 15) -> dict[str, Any]:
    """Poll configured real provider APIs for newly available free-tier models (enriched & ranked, zero fabricated entries)."""
    found: list[dict[str, Any]] = []
    sources_checked: list[str] = []
    errors: list[str] = []

    # 1) Gemini models API (when GEMINI_API_KEY exists)
    gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if gemini_key:
        sources_checked.append("gemini")
        try:
            data = _http_json(
                f"https://generativelanguage.googleapis.com/v1beta/models?key={gemini_key}",
                timeout=timeout,
            )
            for m in data.get("models") or []:
                name = str(m.get("name") or "").removeprefix("models/").strip()
                methods = m.get("supportedGenerationMethods") or []
                if not name or "generateContent" not in methods:
                    continue
                if name in existing_ids or not any(k in name.lower() for k in ("flash", "hydrogen", "gemma")):
                    continue
                if any(skip in name.lower() for skip in ("tts", "image", "embedding", "live", "preview-0")):
                    continue
                ctx_len = int(m.get("inputTokenLimit") or 0)
                desc = str(m.get("description") or "")[:180]
                info = classify_and_enrich_model(name, "gemini", str(m.get("displayName") or name), context_length=ctx_len, supports_vision="gemini" in name.lower(), description=desc)
                found.append(
                    {
                        "id": name,
                        "provider": "gemini",
                        "label": str(m.get("displayName") or name)[:80],
                        "tier": "balanced" if "hydrogen" in name or "flash" in name else "fast",
                        "summary": f"{info['role_hint']} • {info['strength']} — {info['best_for']}"[:290],
                        "install_hint": "يعمل فوراً بنفس مفتاح GEMINI_API_KEY — اضغط «موافق وإضافة» لتفعيله.",
                        "score": info["score"],
                    }
                )
        except Exception as exc:
            errors.append(f"gemini: {str(exc)[:100]}")

    # 2) OpenRouter public :free models catalog (no key even required!)
    try:
        sources_checked.append("openrouter")
        data = _http_json("https://openrouter.ai/api/v1/models", timeout=timeout)
        count_or = 0
        for m in data.get("data") or []:
            mid = str(m.get("id") or "").strip()
            if not mid.endswith(":free") or mid in existing_ids:
                continue
            ctx_len = int(m.get("context_length") or 0)
            modality = str(((m.get("architecture") or {}).get("modality") or "")).lower()
            has_vis = "image" in modality or "-vl" in mid.lower() or "vision" in mid.lower()
            desc = str(m.get("description") or "")[:180]
            info = classify_and_enrich_model(mid, "openrouter", str(m.get("name") or mid), context_length=ctx_len, supports_vision=has_vis, description=desc)
            found.append(
                {
                    "id": mid,
                    "provider": "openrouter",
                    "label": str(m.get("name") or mid)[:80],
                    "tier": "balanced",
                    "summary": f"{info['role_hint']} • {info['strength']} — {info['best_for']}"[:290],
                    "install_hint": "مجاني عبر OPENROUTER_API_KEY في .env (20 RPM / 50 RPD).",
                    "score": info["score"],
                }
            )
            count_or += 1
            if count_or >= 10:
                break
    except Exception as exc:
        errors.append(f"openrouter: {str(exc)[:100]}")

    # 3) Groq live models list (when GROQ_API_KEY exists)
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if groq_key:
        sources_checked.append("groq")
        try:
            data = _http_json(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {groq_key}"},
                timeout=timeout,
            )
            count_gq = 0
            for m in data.get("data") or []:
                raw_id = str(m.get("id") or "").strip()
                mid = f"groq/{raw_id}"
                if not raw_id or mid in existing_ids or "whisper" in raw_id.lower() or "guard" in raw_id.lower():
                    continue
                ctx_len = int(m.get("context_window") or 0)
                info = classify_and_enrich_model(mid, "groq", f"Groq {raw_id}", context_length=ctx_len, supports_vision="vision" in raw_id.lower())
                found.append(
                    {
                        "id": mid,
                        "provider": "groq",
                        "label": f"Groq {raw_id}"[:80],
                        "tier": "balanced",
                        "summary": f"{info['role_hint']} • {info['strength']} — {info['best_for']}"[:290],
                        "install_hint": "يعمل فوراً بنفس مفتاح GROQ_API_KEY.",
                        "score": info["score"],
                    }
                )
                count_gq += 1
                if count_gq >= 6:
                    break
        except Exception as exc:
            errors.append(f"groq: {str(exc)[:100]}")

    found.sort(key=lambda x: int(x.get("score") or 0), reverse=True)
    return {
        "ok": True,
        "checked_at": int(time.time()),
        "sources_checked": sources_checked,
        "errors": errors,
        "candidates": found[:20],
    }
