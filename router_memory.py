"""Compat shim — canonical location: zimil.memory.router_memory (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import router_memory` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.router_memory`.
"""
import sys as _sys

from zimil.memory.router_memory import *  # noqa: F401,F403
from zimil.memory.router_memory import annotations, contextlib, hashlib, json, os, random, re, sqlite3, threading, time, datetime, timezone, Path, Any, Callable, Iterator, config, parse_github_ref, ToolContext, ToolRegistry, _GH_CHAT_URL_RE, _USAGE_TLS, _bm25_score_docs, _enrich_lesson_row, _extract_learn_items, _extract_profile_items, _fuzzy_hits_title, _MATH_PROMPT_RE, _MEMORY_COLS, _normalize_compare_text, _polarity_sign, _tokenize_query, _tokenize_terms, atomic_write_json, atomic_write_text, compress_messages_window, get_search_engine_label, sanitize_output, CircuitBreaker, _call_anthropic, _call_gemini, _call_openai_compatible, _extract_tool_call, _format_json_block, clean_text_for_tts, synthesize_tts_gemini, _DB_LOCK, _DEEP_KEYWORDS, _REPO_INSPECT_KEYWORDS, _CAPABILITY_RE, _BALANCED_KEYWORDS, _GREETING_RE, _EXPLICIT_HIGH_THINK_RE, classify_prompt, normalize_tags, _connect_db, init_db, _clean_reply_text, PRIVATE_OWNER_BLOCK, MemoryStore, ChatStore, RuntimeConfigStore, GenerationStopped, ModelRouter  # noqa: F401
from zimil.memory import router_memory as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
