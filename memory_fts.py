"""Compat shim — canonical location: zimil.memory.memory_fts (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import memory_fts` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.memory_fts`.
"""
import sys as _sys

from zimil.memory.memory_fts import *  # noqa: F401,F403
from zimil.memory.memory_fts import annotations, json, re, sqlite3, datetime, timedelta, timezone, Path, Any, _has_fts5, _ensure_index, sync_memory_index, search_memory_fts, weekly_digest  # noqa: F401
from zimil.memory import memory_fts as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
