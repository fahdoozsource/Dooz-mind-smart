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

import config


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
    api_key = (os.environ.get("MISTRAL_API_KEY") or "").strip()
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
    api_key = (os.environ.get("COHERE_API_KEY") or "").strip()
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
    """Analyze images, short videos (<=10 min / <=20 MB inline), or public YouTube URLs via Gemini."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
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


def safe_web_search(query: str, max_results: int = 5, timeout: int = 7) -> dict[str, Any]:
    """Read-only multi-source web search (DDG Lite -> DDG HTML -> DDG Instant -> Wikipedia)."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "count": 0, "error": "اكتب كلمة بحث واضحة.", "results": []}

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

    # 4) Wikipedia Search API fallback (Arabic for Arabic queries, else English)
    if not results:
        has_ar = bool(re.search(r"[\u0600-\u06FF]", q))
        wiki_lang = "ar" if has_ar else "en"
        try:
            w_url = (
                f"https://{wiki_lang}.wikipedia.org/w/api.php?action=query&list=search"
                f"&srsearch={urllib.parse.quote(q)}&utf8=1&format=json&srlimit={max(1, min(5, max_results))}"
            )
            w_data = _http_json(w_url, headers={"User-Agent": f"ZimilDooZ/{config.APP_VERSION}"}, timeout=per_try_timeout)
            for item in ((w_data.get("query") or {}).get("search") or []):
                title = str(item.get("title") or "").strip()
                if not title:
                    continue
                snip = re.sub(r"<[^>]+>", "", html.unescape(str(item.get("snippet") or ""))).strip()
                results.append({
                    "title": title[:160],
                    "url": f"https://{wiki_lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                    "snippet": snip[:260],
                })
            if results:
                source_used = f"wikipedia-{wiki_lang}"
        except Exception as exc:
            errors.append(f"wiki: {str(exc)[:80]}")

    if not results:
        return {
            "ok": False,
            "query": q,
            "count": 0,
            "error": "لم تُرجع محركات البحث نتائج لهذه الصياغة (جرّب كلمات أقصر أو بالإنجليزية). " + (" | ".join(errors[:2])),
            "results": [],
        }

    return {"ok": True, "query": q, "source": source_used, "count": len(results), "results": results}


def scan_free_models_radar(existing_ids: set[str], timeout: int = 15) -> dict[str, Any]:
    """Poll configured real provider APIs for newly available free-tier models (zero fabricated entries)."""
    found: list[dict[str, str]] = []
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
                found.append(
                    {
                        "id": name,
                        "provider": "gemini",
                        "label": str(m.get("displayName") or name)[:80],
                        "tier": "balanced" if "hydrogen" in name or "flash" in name else "fast",
                        "install_hint": "يعمل فوراً بنفس مفتاح GEMINI_API_KEY — اضغط «إضافة» لتفعيله.",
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
            found.append(
                {
                    "id": mid,
                    "provider": "openrouter",
                    "label": str(m.get("name") or mid)[:80],
                    "tier": "balanced",
                    "install_hint": "مجاني عبر OPENROUTER_API_KEY في .env (20 RPM / 50 RPD).",
                }
            )
            count_or += 1
            if count_or >= 8:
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
                found.append(
                    {
                        "id": mid,
                        "provider": "groq",
                        "label": f"Groq {raw_id}"[:80],
                        "tier": "balanced",
                        "install_hint": "يعمل فوراً بنفس مفتاح GROQ_API_KEY.",
                    }
                )
                count_gq += 1
                if count_gq >= 6:
                    break
        except Exception as exc:
            errors.append(f"groq: {str(exc)[:100]}")

    return {
        "ok": True,
        "checked_at": int(time.time()),
        "sources_checked": sources_checked,
        "errors": errors,
        "candidates": found[:20],
    }
