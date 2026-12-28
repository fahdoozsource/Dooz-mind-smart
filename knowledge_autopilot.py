"""Compat shim — canonical location: zimil.memory.knowledge_autopilot (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import knowledge_autopilot` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.knowledge_autopilot`.
"""
import sys as _sys

from zimil.memory.knowledge_autopilot import *  # noqa: F401,F403
from zimil.memory.knowledge_autopilot import annotations, re, sqlite3, urllib, datetime, timezone, Path, Any, WORLD_SOURCE_REGISTRY, _HYPE_WORDS, _NEG_WORDS, _VERSION_RE, _WORD_RE, get_source_registry_summary, _ensure_tables, _domain_of, _score_source, _tokens, _is_contradiction, smart_merge_claims, verify_and_store_finding, list_pending_knowledge, decide_pending_knowledge, lookup_local_knowledge, list_conflicts  # noqa: F401
from zimil.memory import knowledge_autopilot as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
