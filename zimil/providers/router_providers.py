"""LLM provider HTTP clients, circuit breaker, Gemini TTS, and tool-tag extraction.
Extracted from legacy `router_memory.py` for clean modular maintenance (v2.4.1).
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from zimil.core import config
from zimil.core.router_text_utils import _TOOL_TAG_RE, _USAGE_TLS

# Record 33: multi-account key pools. The owner may configure several API
# keys (several free accounts) per provider — GEMINI_API_KEY, GEMINI_API_KEY_2
# ... GEMINI_API_KEY_9, and/or comma-separated inside one variable. When a
# key exhausts its daily quota (429/401/403/quota errors) it is cooled down
# and the next key takes over automatically — no restart, no manual switch.
_KEY_COOLDOWN: dict[str, float] = {}
_KEY_CURSOR: dict[str, int] = {}
_KEY_QUOTA_WORDS = ("429", "quota", "resource_exhausted", "resource exhausted", "rate limit", "rate_limit", "401", "403", "unauthorized", "overloaded", "busy", "daily limit", "exceeded")


def _env_keys(base: str) -> list[str]:
    """All configured keys for a provider env base, de-duplicated, in order."""
    out: list[str] = []
    for suffix in ("", "_2", "_3", "_4", "_5", "_6", "_7", "_8", "_9"):
        raw = (os.environ.get(base + suffix) or "").strip()
        for part in raw.split(","):
            k = part.strip()
            if k and k not in out:
                out.append(k)
    return out


def _key_order(provider: str, keys: list[str]) -> list[str]:
    """Rotation order starting at the provider cursor, cooled keys last."""
    if len(keys) <= 1:
        return list(keys)
    now = time.time()
    start = int(_KEY_CURSOR.get(provider, 0)) % len(keys)
    ordered = keys[start:] + keys[:start]
    live = [k for k in ordered if _KEY_COOLDOWN.get(f"{provider}:{k}", 0) <= now]
    cooled = [k for k in ordered if k not in live]
    return live + cooled


def _cool_key(provider: str, key: str, seconds: int = 600) -> None:
    _KEY_COOLDOWN[f"{provider}:{key}"] = time.time() + max(30, int(seconds))
    _KEY_CURSOR[provider] = int(_KEY_CURSOR.get(provider, 0)) + 1


def _is_quota_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(w in msg for w in _KEY_QUOTA_WORDS)


def _pool_call(provider: str, env_base: str, call: Any, *, max_tries: int = 4) -> Any:
    """Run call(api_key) over the provider's key pool with quota failover."""
    keys = _env_keys(env_base)
    if not keys:
        raise RuntimeError(f"مفتاح {env_base} غير مضبوط.")
    last_exc: BaseException | None = None
    for api_key in _key_order(provider, keys)[: max(1, min(int(max_tries or 4), len(keys)))]:
        try:
            return call(api_key)
        except Exception as exc:
            last_exc = exc
            if len(keys) > 1 and _is_quota_error(exc):
                _cool_key(provider, api_key)
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"تعذر الاتصال بالمزود {provider}.")


class CircuitBreaker:
    """Prevents hammering a failing provider/model by opening briefly after repeated errors."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: int = 60) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._state: dict[str, dict[str, Any]] = {}

    def allow(self, key: str) -> bool:
        with self._lock:
            entry = self._state.get(key)
            if not entry:
                return True
            open_until = float(entry.get("open_until") or 0)
            if open_until and time.time() < open_until:
                return False
            return True

    def record_success(self, key: str) -> None:
        with self._lock:
            self._state[key] = {"failures": 0, "open_until": 0.0, "last_error": ""}

    def record_failure(self, key: str, error: str) -> None:
        with self._lock:
            entry = self._state.setdefault(key, {"failures": 0, "open_until": 0.0, "last_error": ""})
            err_txt = str(error)[:240]
            err_low = err_txt.lower()
            entry["failures"] = int(entry["failures"]) + 1
            entry["last_error"] = err_txt
            is_hard_quota = any(k in err_low for k in ("quota", "resource_exhausted", "rate limit"))
            is_429 = "429" in err_low or is_hard_quota
            if is_hard_quota:
                entry["open_until"] = time.time() + max(self.cooldown_seconds, 90)
            elif entry["failures"] >= self.failure_threshold:
                entry["open_until"] = time.time() + (max(self.cooldown_seconds, 90) if is_429 else self.cooldown_seconds)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = time.time()
        with self._lock:
            out: dict[str, dict[str, Any]] = {}
            for key, entry in self._state.items():
                open_until = float(entry.get("open_until") or 0)
                is_open = open_until > now
                out[key] = {
                    "state": "open" if is_open else "closed",
                    "failures": int(entry["failures"]),
                    "retry_in_seconds": max(0, int(open_until - now)) if is_open else 0,
                    "last_error": entry.get("last_error") or "",
                }
            return out


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"HTTP {exc.code}: {err_body}") from exc


def _call_gemini(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    thinking_level: str,
    timeout: int,
    include_thoughts: bool = True,
) -> tuple[str, str]:
    """Record 33: Gemini chat over the owner's multi-account key pool."""
    return _pool_call(
        "gemini", "GEMINI_API_KEY",
        lambda k: _call_gemini_with_key(k, model_id, messages, system_instruction, thinking_level, timeout, include_thoughts),
    )


def _call_gemini_with_key(
    api_key: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    thinking_level: str,
    timeout: int,
    include_thoughts: bool = True,
) -> tuple[str, str]:
    if not api_key:
        raise RuntimeError("مفتاح GEMINI_API_KEY غير مضبوط.")

    # Use native google-genai SDK if available, else stdlib REST API.
    try:
        from google import genai
        from google.genai import types

        # Enforce explicit HTTP timeout on google-genai SDK (prevents 4+ minute hangs on Termux!)
        client_kwargs: dict[str, Any] = {"api_key": api_key}
        if hasattr(types, "HttpOptions"):
            try:
                client_kwargs["http_options"] = types.HttpOptions(timeout=max(10, int(timeout)) * 1000)
            except Exception:
                pass
        client = genai.Client(**client_kwargs)
        contents = [
            types.Content(
                role="user" if m["role"] == "user" else "model",
                parts=[types.Part.from_text(text=m["content"])],
            )
            for m in messages
        ]
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "max_output_tokens": 4096,
        }
        if (model_id.startswith("gemini-3") or model_id.startswith("gemini-4")) and hasattr(types, "ThinkingConfig"):
            try:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=thinking_level,
                    include_thoughts=include_thoughts,
                )
            except (TypeError, ValueError):
                try:
                    cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_level)
                except Exception:
                    pass
        resp = client.models.generate_content(
            model=model_id,
            contents=contents,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        texts: list[str] = []
        thoughts: list[str] = []
        cands = getattr(resp, "candidates", None) or []
        if cands and getattr(cands[0], "content", None):
            for part in (getattr(cands[0].content, "parts", None) or []):
                ptxt = getattr(part, "text", None)
                if not ptxt:
                    continue
                if getattr(part, "thought", False):
                    thoughts.append(str(ptxt))
                else:
                    texts.append(str(ptxt))
        um = getattr(resp, "usage_metadata", None)
        _USAGE_TLS.last = {
            "input_tokens": int(getattr(um, "prompt_token_count", 0) or 0) if um else 0,
            "output_tokens": int(getattr(um, "candidates_token_count", 0) or 0) if um else 0,
            "cached_tokens": int(getattr(um, "cached_content_token_count", 0) or 0) if um else 0,
            "thinking_tokens": int(getattr(um, "thoughts_token_count", 0) or 0) if um else 0,
            "estimated": um is None,
        }
        final_text = "".join(texts).strip() if texts else (resp.text or "").strip()
        return final_text, "\n".join(thoughts).strip()[:1600]
    except ImportError:
        pass

    contents_json = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": contents_json,
        "generationConfig": {"maxOutputTokens": 4096},
    }
    if model_id.startswith("gemini-3") or model_id.startswith("gemini-4"):
        t_cfg: dict[str, Any] = {"thinkingLevel": thinking_level}
        if include_thoughts:
            t_cfg["includeThoughts"] = True
        payload["generationConfig"]["thinkingConfig"] = t_cfg

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
    data = _http_post_json(url, payload, {"Content-Type": "application/json"}, timeout=timeout)
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"لم يُرجع Gemini أي رد: {str(data)[:240]}")
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    texts = []
    thoughts = []
    for part in parts:
        if not isinstance(part, dict) or not part.get("text"):
            continue
        if part.get("thought"):
            thoughts.append(str(part["text"]))
        else:
            texts.append(str(part["text"]))
    um = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
    _USAGE_TLS.last = {
        "input_tokens": int(um.get("promptTokenCount") or 0),
        "output_tokens": int(um.get("candidatesTokenCount") or 0),
        "cached_tokens": int(um.get("cachedContentTokenCount") or 0),
        "thinking_tokens": int(um.get("thoughtsTokenCount") or 0),
        "estimated": not bool(um),
    }
    return "".join(texts).strip(), "\n".join(thoughts).strip()[:1600]


def _call_openai_compatible(
    provider: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int,
) -> str:
    clean_model = model_id
    env_base = "OPENAI_API_KEY"
    if provider == "groq":
        env_base = "GROQ_API_KEY"
        base_url = (os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip().rstrip("/")
        clean_model = model_id.removeprefix("groq/")
    elif provider == "openrouter":
        env_base = "OPENROUTER_API_KEY"
        base_url = (os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").strip().rstrip("/")
    elif provider == "ollama":
        base_url = (os.environ.get("OLLAMA_BASE_URL") or "").strip().rstrip("/")
        if not base_url:
            raise RuntimeError("OLLAMA_BASE_URL غير مضبوط.")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        clean_model = model_id.removeprefix("ollama/")
    elif provider == "deepseek":
        # Record 36: DeepSeek direct (OpenAI-compatible) — strongest cheap code model.
        env_base = "DEEPSEEK_API_KEY"
        base_url = (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com/v1").strip().rstrip("/")
        clean_model = model_id.removeprefix("deepseek-direct/")
    else:
        base_url = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")

    # Record 33: multi-account key pool with automatic quota failover.
    keys = ["ollama"] if provider == "ollama" else _env_keys(env_base)
    if provider != "ollama" and not keys:
        raise RuntimeError(f"مفتاح المزود {provider} غير مضبوط.")

    oai_messages = [{"role": "system", "content": system_instruction}]
    for m in messages:
        oai_messages.append(
            {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]}
        )

    def _attempt(api_key: str) -> dict[str, Any]:
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
        return _http_post_json(
            f"{base_url}/chat/completions",
            {"model": clean_model, "messages": oai_messages},
            headers,
            timeout=timeout,
        )

    if provider == "ollama":
        data = _attempt("ollama")
    else:
        data = _pool_call(provider, env_base, _attempt)
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"رد فارغ من {provider}.")
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    p_details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
    _USAGE_TLS.last = {
        "input_tokens": int(usage.get("prompt_tokens") or 0),
        "output_tokens": int(usage.get("completion_tokens") or 0),
        "cached_tokens": int(p_details.get("cached_tokens") or 0),
        "thinking_tokens": 0,
        "estimated": not bool(usage),
    }
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "").strip()


def _call_anthropic(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int,
) -> str:
    clean_model = model_id.removeprefix("anthropic/")
    anth_messages = [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]}
        for m in messages
    ]

    def _attempt(api_key: str) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        return _http_post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": clean_model,
                "max_tokens": 4096,
                "system": system_instruction,
                "messages": anth_messages,
            },
            headers,
            timeout=timeout,
        )

    data = _pool_call("anthropic", "ANTHROPIC_API_KEY", _attempt)
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    _USAGE_TLS.last = {
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "cached_tokens": int(usage.get("cache_read_input_tokens") or 0),
        "thinking_tokens": 0,
        "estimated": not bool(usage),
    }
    blocks = data.get("content") or []
    texts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return "".join(texts).strip()


def clean_text_for_tts(text: str, max_chars: int = 900) -> str:
    """Strip code blocks, Markdown markup, and URLs so TTS sounds natural and crisp."""
    s = str(text or "")
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"^\s{0,3}(?:#{1,6}|>|[-*+])\s+", "", s, flags=re.MULTILINE)
    s = re.sub(r"^\s*[-*_]{3,}\s*$", " ", s, flags=re.MULTILINE)
    s = re.sub(r"[*_~]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_chars:
        cut = s[:max_chars]
        last_stop = max(cut.rfind("."), cut.rfind("؟"), cut.rfind("!"), cut.rfind("،"), cut.rfind(" "))
        if last_stop > int(max_chars * 0.6):
            cut = cut[:last_stop]
        s = cut.strip()
    return s


def synthesize_tts_gemini(
    text: str,
    model_id: str | None = None,
    voice: str | None = None,
    style_key: str = "msa_modern",
    timeout: int = 30,
) -> tuple[bytes, str, dict[str, str]]:
    """Record 33: Gemini TTS over the multi-account key pool."""
    return _pool_call(
        "gemini", "GEMINI_API_KEY",
        lambda k: _synthesize_tts_gemini_with_key(k, text, model_id, voice, style_key, timeout),
        max_tries=3,
    )


def _synthesize_tts_gemini_with_key(
    api_key: str,
    text: str,
    model_id: str | None = None,
    voice: str | None = None,
    style_key: str = "msa_modern",
    timeout: int = 30,
) -> tuple[bytes, str, dict[str, str]]:
    """Synthesize modern neural Arabic speech via Gemini 3.8 TTS REST API (returns WAV bytes)."""
    if not api_key:
        raise RuntimeError("مفتاح GEMINI_API_KEY غير مضبوط؛ سيتم استخدام صوت المتصفح الاحتياطي.")

    cleaned = clean_text_for_tts(text)
    if not cleaned:
        raise ValueError("لا يوجد نص مناسب للنطق.")

    valid_models = {m["id"] for m in config.DEFAULT_TTS_MODELS}
    use_model = model_id if model_id in valid_models else config.DEFAULT_TTS_MODELS[0]["id"]
    valid_voices = {v["id"] for v in config.DEFAULT_TTS_VOICES}
    use_voice = voice if voice in valid_voices else config.DEFAULT_TTS_VOICES[0]["id"]
    style_prompt = config.DEFAULT_TTS_STYLES.get(style_key, config.DEFAULT_TTS_STYLES["msa_modern"])

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": cleaned,
                        "speech_metadata": {"style": style_prompt},
                    }
                ],
            }
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "voice": use_voice,
                }
            },
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{use_model}:generateContent"
    data = _http_post_json(
        url,
        payload,
        {"Content-Type": "application/json", "x-goog-api-key": api_key},
        timeout=timeout,
    )
    candidates = data.get("candidates") or []
    parts = (((candidates[0].get("content") or {}).get("parts")) if candidates else None) or []
    inline = None
    for part in parts:
        if isinstance(part, dict):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                break
    if not inline or not inline.get("data"):
        raise RuntimeError("لم يُرجع مزود الصوت ملفاً صوتياً.")

    mime = str(inline.get("mimeType") or inline.get("mime_type") or "audio/wav")
    audio_bytes = base64.b64decode(inline["data"])
    return audio_bytes, mime, {"model": use_model, "voice": use_voice, "style": style_key}


def _extract_tool_call(text: str) -> dict[str, Any] | None:
    match = _TOOL_TAG_RE.search(text or "")
    if not match:
        return None
    try:
        parsed = json.loads(match.group(1))
        if isinstance(parsed, dict) and parsed.get("name"):
            return {"name": str(parsed["name"]), "args": dict(parsed.get("args") or {})}
    except json.JSONDecodeError:
        return None
    return None


def _format_json_block(title: str, payload: Any) -> str:
    return f"**{title}**\n\n```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```"


