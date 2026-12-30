"""Compat shim — canonical location: zimil.providers.providers_extra (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import providers_extra` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.providers.providers_extra`.
"""
import sys as _sys

from zimil.providers.providers_extra import *  # noqa: F401,F403
from zimil.providers.providers_extra import annotations, base64, html, json, os, re, time, urllib, Path, Any, config, _http_json, _http_bytes, call_cloudflare_text, _ARABIC_RE, _english_image_prompt, generate_image_cloudflare, call_mistral_text, call_cohere_text, _YOUTUBE_RE, analyze_media_gemini, _extract_ddg_links, _clean_search_query, _query_tokens, _is_relevant_result, _score_trust_domain, trusted_multi_search, inspect_and_install_github_skill, list_installed_skills, set_skill_enabled, delete_installed_skill, active_skills_prompt_snippet, safe_web_search, _NET_TIME_CACHE, get_synced_time_info, classify_and_enrich_model, ping_model_quick, scan_free_models_radar  # noqa: F401
from zimil.providers import providers_extra as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
