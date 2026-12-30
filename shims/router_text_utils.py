"""Compat shim — canonical location: zimil.core.router_text_utils (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import router_text_utils` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.core.router_text_utils`.
"""
import sys as _sys

from zimil.core.router_text_utils import *  # noqa: F401,F403
from zimil.core.router_text_utils import annotations, Counter, contextlib, difflib, json, math, os, re, sqlite3, tempfile, threading, time, Path, Any, config, _USAGE_TLS, _TOOL_TAG_RE, _LEARN_TAG_RE, _PROFILE_TAG_RE, _extract_learn_items, _extract_profile_items, compress_messages_window, _MATH_PROMPT_RE, _GH_CHAT_URL_RE, atomic_write_text, atomic_write_json, sanitize_output, _tokenize_terms, _tokenize_query, _bm25_score_docs, _FTS5_AVAILABLE, has_sqlite_fts5, get_search_engine_label, _fuzzy_hits_title, _MEMORY_COLS, _NEG_CUES, _POS_CUES, _normalize_compare_text, _polarity_sign, _enrich_lesson_row  # noqa: F401
from zimil.core import router_text_utils as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
