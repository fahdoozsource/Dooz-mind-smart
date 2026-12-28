"""Compat shim — canonical location: zimil.providers.router_providers (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import router_providers` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.providers.router_providers`.
"""
import sys as _sys

from zimil.providers.router_providers import *  # noqa: F401,F403
from zimil.providers.router_providers import annotations, base64, json, os, re, threading, time, urllib, Any, config, _TOOL_TAG_RE, _USAGE_TLS, CircuitBreaker, _http_post_json, _call_gemini, _call_openai_compatible, _call_anthropic, clean_text_for_tts, synthesize_tts_gemini, _extract_tool_call, _format_json_block  # noqa: F401
from zimil.providers import router_providers as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
