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
from zimil.core.router_text_utils import _TOOL_OPEN_RE, _TOOL_TAG_RE, _USAGE_TLS, _scan_brace_json  # noqa: F401  (_TOOL_TAG_RE re-exported for the legacy top-level shim)

_KEY_COOLDOWN: dict[str, float] = {}
_KEY_CURSOR: dict[str, int] = {}
_KEY_LAST_ERROR: dict[str, str] = {}
_KEY_QUOTA_WORDS = ("429", "quota", "resource_exhausted", "resource exhausted", "rate limit", "rate_limit", "401", "403", "unauthorized", "overloaded", "busy", "daily limit", "exceeded")
_TRANSIENT_WORDS = (
    "503", "504", "502", "deadline_exceeded", "deadline exceeded", "unavailable",
    "connection reset", "errno 104", "econnreset", "connection aborted",
    "temporarily unavailable", "high demand", "timed out", "timeout", "try again",
)
_PROVIDER_ENV_BASES = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "nvidia": "NVIDIA_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "cohere": "COHERE_API_KEY",
    "cloudflare": "CLOUDFLARE_API_TOKEN",
    "firecrawl": "FIRECRAWL_API_KEY",
}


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


def _is_transient_text(text: str) -> bool:
    """Record 37: True for momentary provider faults worth a quick retry
    (503/504 high demand, deadline exceeded, connection reset, timeouts)."""
    low = str(text or "").lower()
    return any(w in low for w in _TRANSIENT_WORDS)


def _mask_key(key: str) -> str:
    k = str(key or "")
    if len(k) > 10:
        return k[:4] + "•••" + k[-4:]
    return "•••" + k[-2:] if k else ""


def key_pool_status() -> dict[str, Any]:
    """Record 37 (key organizer): live status of every provider key pool —
    which keys exist (masked), which are live, which are cooling down after
    quota exhaustion, and the last error each key produced. Keys themselves
    are NEVER returned."""
    now = time.time()
    providers: dict[str, Any] = {}
    for provider, env_base in _PROVIDER_ENV_BASES.items():
        keys = _env_keys(env_base)
        rows = []
        for k in keys:
            until = float(_KEY_COOLDOWN.get(f"{provider}:{k}", 0) or 0)
            rows.append(
                {
                    "masked": _mask_key(k),
                    "state": "cooldown" if until > now else "live",
                    "cooldown_left_seconds": max(0, int(until - now)) if until > now else 0,
                    "last_error": _KEY_LAST_ERROR.get(f"{provider}:{k}", "")[:160],
                }
            )
        providers[provider] = {
            "env_base": env_base,
            "configured": bool(keys),
            "key_count": len(keys),
            "live_count": sum(1 for r in rows if r["state"] == "live"),
            "cursor": int(_KEY_CURSOR.get(provider, 0)),
            "keys": rows,
        }
    return {"ok": True, "providers": providers}


def _pool_call(provider: str, env_base: str, call: Any, *, max_tries: int = 4) -> Any:
    """Run call(api_key) over the provider's key pool with quota failover.

    Record 37: quota errors cool the key and move to the next pool key;
    transient faults (503/504/reset/timeout) get ONE quick same-key retry
    after a short pause, then a short cooldown and the next key — fast and
    quiet, so the user rarely sees anything at all."""
    keys = _env_keys(env_base)
    if not keys:
        raise RuntimeError(f"مفتاح {env_base} غير مضبوط.")
    last_exc: BaseException | None = None
    for api_key in _key_order(provider, keys)[: max(1, min(int(max_tries or 4), len(keys)))]:
        try:
            return call(api_key)
        except Exception as exc:
            last_exc = exc
            _KEY_LAST_ERROR[f"{provider}:{api_key}"] = str(exc)[:200]
            multi = len(keys) > 1
            if multi and _is_quota_error(exc):
                _cool_key(provider, api_key)
                continue
            if _is_transient_text(str(exc)):
                try:
                    time.sleep(0.5)
                    return call(api_key)
                except Exception as exc2:
                    last_exc = exc2
                    _KEY_LAST_ERROR[f"{provider}:{api_key}"] = str(exc2)[:200]
                    if multi:
                        _cool_key(provider, api_key, seconds=120)
                        continue
                    raise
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
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
    if not api_key:
        raise RuntimeError("مفتاح GEMINI_API_KEY غير مضبوط.")

    try:
        from google import genai
        from google.genai import types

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


def _privacy_scrub(messages: list[dict[str, str]], system_instruction: str) -> tuple[list[dict[str, str]], str]:
    """Record 39 privacy firewall: secrets/PII/internal identifiers never
    leave the device toward any external provider (findings logged
    content-free; the web layer turns new findings into an urgent alert)."""
    try:
        from zimil.core.privacy_firewall import record_findings, scrub_outbound

        clean_system, found = scrub_outbound(system_instruction or "")
        clean_messages: list[dict[str, str]] = []
        for m in messages or []:
            content, f2 = scrub_outbound(m.get("content") or "")
            for k, v in f2.items():
                found[k] = int(found.get(k, 0)) + int(v)
            clean_messages.append({**m, "content": content})
        if found:
            record_findings(found, context="provider-payload")
        return clean_messages, clean_system
    except Exception:
        return messages, system_instruction


def _oai_cfg(provider: str, model_id: str) -> tuple[str, str, str]:
    """Record 61: shared OpenAI-compatible provider config (env key
    base, API base URL, cleaned model id) for the collected and the
    streaming call paths — one definition, two transports."""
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
        env_base = "DEEPSEEK_API_KEY"
        base_url = (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com/v1").strip().rstrip("/")
        clean_model = model_id.removeprefix("deepseek-direct/")
    elif provider == "nvidia":
        env_base = "NVIDIA_API_KEY"
        base_url = (os.environ.get("NVIDIA_BASE_URL") or "https://integrate.api.nvidia.com/v1").strip().rstrip("/")
    else:
        base_url = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
    return env_base, base_url, clean_model


def _call_openai_compatible(
    provider: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int,
) -> str:
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
    env_base, base_url, clean_model = _oai_cfg(provider, model_id)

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
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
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
    style_key: str = "zimil_voice",
    timeout: int = 30,
) -> tuple[bytes, str, dict[str, str]]:
    """Record 33: Gemini TTS over the multi-account key pool."""
    return _pool_call(
        "gemini", "GEMINI_API_KEY",
        lambda k: _synthesize_tts_gemini_with_key(k, text, model_id, voice, style_key, timeout),
        max_tries=3,
    )


def _tts_audio_from_generate_content(data: dict[str, Any]) -> bytes | None:
    """Record 65: WAV bytes from a generateContent response (candidates)."""
    candidates = data.get("candidates") or []
    parts = (((candidates[0].get("content") or {}).get("parts")) if candidates else None) or []
    for part in parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if inline and inline.get("data"):
            try:
                return base64.b64decode(inline["data"])
            except Exception:
                return None
    return None


def _tts_audio_from_interactions(data: dict[str, Any]) -> bytes | None:
    """Record 65: WAV bytes from an Interactions API response.

    Official docs: raw REST audio lives in steps[].content[].data
    (the SDK exposes the same bytes as interaction.output_audio)."""
    out = data.get("output_audio") or data.get("outputAudio") or {}
    if isinstance(out, dict) and out.get("data"):
        try:
            return base64.b64decode(out["data"])
        except Exception:
            pass
    for step in data.get("steps") or []:
        if not isinstance(step, dict):
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("data"):
                try:
                    return base64.b64decode(item["data"])
                except Exception:
                    return None
    return None


def _synthesize_tts_gemini_with_key(
    api_key: str,
    text: str,
    model_id: str | None = None,
    voice: str | None = None,
    style_key: str = "zimil_voice",
    timeout: int = 30,
) -> tuple[bytes, str, dict[str, str]]:
    """Record 65: Gemini 3.8 TTS over the documented v1beta shapes.

    The pre-R65 payload sent speechConfig.voiceConfig.voice — a shape
    Google does not document for these models — so every request was
    rejected and the UI silently fell back to the browser's robotic
    built-in voice (owner report: 'old-model voice'). Now the
    documented generateContent shape (flat voiceName + languageCode)
    is tried first, then the Interactions API (speech_config:
    [{voice}] with speech_metadata annotations). Unary responses from
    both paths are complete WAV files."""
    if not api_key:
        raise RuntimeError("مفتاح GEMINI_API_KEY غير مضبوط؛ سيتم استخدام صوت المتصفح الاحتياطي.")

    cleaned = clean_text_for_tts(text)
    if not cleaned:
        raise ValueError("لا يوجد نص مناسب للنطق.")

    valid_models = {m["id"] for m in config.DEFAULT_TTS_MODELS}
    use_model = model_id if model_id in valid_models else config.DEFAULT_TTS_MODELS[0]["id"]
    valid_voices = {v["id"] for v in config.DEFAULT_TTS_VOICES}
    use_voice = voice if voice in valid_voices else config.DEFAULT_TTS_VOICES[0]["id"]
    style_prompt = config.DEFAULT_TTS_STYLES.get(style_key, config.DEFAULT_TTS_STYLES["zimil_voice"])

    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    meta = {"model": use_model, "voice": use_voice, "style": style_key}
    errors: list[str] = []

    payload_gc = {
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
            "speechConfig": {"voiceName": use_voice, "languageCode": "ar-EG"},
        },
    }
    try:
        data = _http_post_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{use_model}:generateContent",
            payload_gc,
            headers,
            timeout=timeout,
        )
        audio = _tts_audio_from_generate_content(data)
        if audio:
            return audio, "audio/wav", meta
        errors.append("generateContent returned no audio")
    except Exception as exc:
        errors.append(f"generateContent: {exc}")

    payload_ix = {
        "model": use_model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": cleaned,
                        "annotations": [
                            {"type": "speech_metadata", "style": style_prompt}
                        ],
                    }
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": [{"voice": use_voice, "language_code": "ar-EG"}]
        },
    }
    try:
        data = _http_post_json(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            payload_ix,
            headers,
            timeout=timeout,
        )
        audio = _tts_audio_from_interactions(data)
        if audio:
            return audio, "audio/wav", meta
        errors.append("interactions returned no audio")
    except Exception as exc:
        errors.append(f"interactions: {exc}")

    raise RuntimeError("تعذر توليد الصوت العصبي: " + " | ".join(errors))

def _extract_tool_call(text: str) -> dict[str, Any] | None:
    """Record 37: brace-balanced, spelling-tolerant tool-call extraction.

    Handles <<TOOL>>{...}<</TOOL>>, TOOL>>{...}, <TOOL>{...}, a missing
    closing tag, nested braces inside args, and minor JSON blemishes
    (trailing commas). Returns None when no parseable call exists."""
    s = text or ""
    m = _TOOL_OPEN_RE.search(s)
    if not m:
        return None
    end = _scan_brace_json(s, m.end())
    if end == -1:
        return None
    brace_at = s.find("{", m.end())
    if brace_at == -1 or brace_at >= end:
        return None
    raw = s[brace_at:end]
    for candidate in (raw, re.sub(r",(\s*[}\]])", r"\1", raw)):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and parsed.get("name"):
            args = parsed.get("args") or parsed.get("arguments") or {}
            return {"name": str(parsed["name"]), "args": dict(args) if isinstance(args, dict) else {}}
    return None


def _format_json_block(title: str, payload: Any) -> str:
    return f"**{title}**\n\n```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```"




# ---------------------------------------------------------------------------
# Record 61 (owner): TRUE token streaming.
#
# The web chat used to Slice a finished reply into word-chunks and call
# it streaming. These three functions stream provider tokens as they
# are generated (SSE), calling on_delta(piece) per token-chunk and
# returning the full text at the end (usage lands in _USAGE_TLS.last
# exactly like the collected paths). Key failover happens only BEFORE
# the first chunk (retrying after text was shown would duplicate it);
# an error after chunks returns the partial text instead of raising,
# so the router finalizes gracefully with what already streamed.
# ---------------------------------------------------------------------------


def _sse_data_lines(resp: Any):
    for raw in resp:
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
        line = line.strip()
        if line.startswith("data:"):
            yield line[5:].strip()


def _stream_openai_compatible(
    provider: str,
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int,
    on_delta: Any,
) -> str:
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
    env_base, base_url, clean_model = _oai_cfg(provider, model_id)
    oai_messages = [{"role": "system", "content": system_instruction}]
    for m in messages:
        oai_messages.append(
            {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]}
        )
    keys = ["ollama"] if provider == "ollama" else _env_keys(env_base)
    if provider != "ollama" and not keys:
        raise RuntimeError(f"مفتاح المزود {provider} غير مضبوط.")
    ordered = ["ollama"] if provider == "ollama" else _key_order(provider, keys)[:4]
    body: dict[str, Any] = {"model": clean_model, "messages": oai_messages, "stream": True}
    if provider != "ollama":
        body["stream_options"] = {"include_usage": True}
    raw_body = json.dumps(body).encode("utf-8")
    texts: list[str] = []
    usage: dict[str, Any] = {}
    last_exc: BaseException | None = None
    for api_key in ordered:
        yielded = False
        try:
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=raw_body,
                method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for payload in _sse_data_lines(resp):
                    if payload == "[DONE]":
                        break
                    try:
                        obj = json.loads(payload)
                    except Exception:
                        continue
                    if isinstance(obj.get("usage"), dict):
                        usage = obj["usage"]
                    for ch in obj.get("choices") or []:
                        piece = (ch.get("delta") or {}).get("content")
                        if piece:
                            yielded = True
                            texts.append(str(piece))
                            on_delta(str(piece))
            if not texts:
                last_exc = RuntimeError(f"رد فارغ من {provider} في وضع البث.")
                continue
            p_details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
            _USAGE_TLS.last = {
                "input_tokens": int(usage.get("prompt_tokens") or 0),
                "output_tokens": int(usage.get("completion_tokens") or 0),
                "cached_tokens": int(p_details.get("cached_tokens") or 0),
                "thinking_tokens": 0,
                "estimated": not bool(usage),
            }
            return "".join(texts).strip()
        except Exception as exc:
            last_exc = exc
            _KEY_LAST_ERROR[f"{provider}:{api_key}"] = str(exc)[:200]
            if yielded:
                _USAGE_TLS.last = {
                    "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
                    "thinking_tokens": 0, "estimated": True,
                }
                return "".join(texts).strip()
            if len(ordered) > 1 and _is_quota_error(exc):
                _cool_key(provider, api_key)
            continue
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"تعذر البث من المزود {provider}.")


def _stream_gemini(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    thinking_level: str,
    timeout: int,
    include_thoughts: bool,
    on_delta: Any,
) -> tuple[str, str]:
    """Gemini SSE streaming (REST :streamGenerateContent?alt=sse) —
    same payload as the collected REST fallback, thoughts collected
    separately and never streamed as answer text."""
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
    keys = _env_keys("GEMINI_API_KEY")
    if not keys:
        raise RuntimeError("مفتاح GEMINI_API_KEY غير مضبوط.")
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
    raw_body = json.dumps(payload).encode("utf-8")
    texts: list[str] = []
    thoughts: list[str] = []
    usage: dict[str, Any] = {}
    last_exc: BaseException | None = None
    for api_key in _key_order("gemini", keys)[:4]:
        yielded = False
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:streamGenerateContent?alt=sse&key={api_key}"
            req = urllib.request.Request(
                url, data=raw_body, method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for line in _sse_data_lines(resp):
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(obj.get("usageMetadata"), dict):
                        usage = obj["usageMetadata"]
                    for cand in obj.get("candidates") or []:
                        for part in ((cand.get("content") or {}).get("parts") or []):
                            if not isinstance(part, dict) or not part.get("text"):
                                continue
                            if part.get("thought"):
                                thoughts.append(str(part["text"]))
                            else:
                                yielded = True
                                texts.append(str(part["text"]))
                                on_delta(str(part["text"]))
            if not texts:
                last_exc = RuntimeError("لم يُرجع Gemini أي رد في وضع البث.")
                continue
            _USAGE_TLS.last = {
                "input_tokens": int(usage.get("promptTokenCount") or 0),
                "output_tokens": int(usage.get("candidatesTokenCount") or 0),
                "cached_tokens": int(usage.get("cachedContentTokenCount") or 0),
                "thinking_tokens": int(usage.get("thoughtsTokenCount") or 0),
                "estimated": not bool(usage),
            }
            return "".join(texts).strip(), "\n".join(thoughts).strip()[:1600]
        except Exception as exc:
            last_exc = exc
            _KEY_LAST_ERROR[f"gemini:{api_key}"] = str(exc)[:200]
            if yielded:
                _USAGE_TLS.last = {
                    "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
                    "thinking_tokens": 0, "estimated": True,
                }
                return "".join(texts).strip(), "\n".join(thoughts).strip()[:1600]
            if len(keys) > 1 and _is_quota_error(exc):
                _cool_key("gemini", api_key)
            continue
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("تعذر البث من Gemini.")


def _stream_anthropic(
    model_id: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    timeout: int,
    on_delta: Any,
) -> str:
    messages, system_instruction = _privacy_scrub(messages, system_instruction)
    clean_model = model_id.removeprefix("anthropic/")
    anth_messages = [
        {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]}
        for m in messages
    ]
    keys = _env_keys("ANTHROPIC_API_KEY")
    if not keys:
        raise RuntimeError("مفتاح ANTHROPIC_API_KEY غير مضبوط.")
    body = {
        "model": clean_model,
        "max_tokens": 4096,
        "system": system_instruction,
        "messages": anth_messages,
        "stream": True,
    }
    raw_body = json.dumps(body).encode("utf-8")
    texts: list[str] = []
    in_tok = 0
    out_tok = 0
    last_exc: BaseException | None = None
    for api_key in _key_order("anthropic", keys)[:4]:
        yielded = False
        try:
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=raw_body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for line in _sse_data_lines(resp):
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    etype = obj.get("type") or ""
                    if etype == "content_block_delta":
                        piece = (obj.get("delta") or {}).get("text")
                        if piece:
                            yielded = True
                            texts.append(str(piece))
                            on_delta(str(piece))
                    elif etype == "message_start":
                        in_tok = int(((obj.get("message") or {}).get("usage") or {}).get("input_tokens") or 0)
                    elif etype == "message_delta":
                        out_tok = int((obj.get("usage") or {}).get("output_tokens") or out_tok)
            if not texts:
                last_exc = RuntimeError("رد فارغ من anthropic في وضع البث.")
                continue
            _USAGE_TLS.last = {
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "cached_tokens": 0,
                "thinking_tokens": 0,
                "estimated": not (in_tok or out_tok),
            }
            return "".join(texts).strip()
        except Exception as exc:
            last_exc = exc
            _KEY_LAST_ERROR[f"anthropic:{api_key}"] = str(exc)[:200]
            if yielded:
                _USAGE_TLS.last = {
                    "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
                    "thinking_tokens": 0, "estimated": True,
                }
                return "".join(texts).strip()
            if len(keys) > 1 and _is_quota_error(exc):
                _cool_key("anthropic", api_key)
            continue
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("تعذر البث من anthropic.")
