"""Compat shim — canonical location: zimil.memory.memory_linker (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import memory_linker` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.memory_linker`.
"""
import sys as _sys

from zimil.memory.memory_linker import *  # noqa: F401,F403
from zimil.memory.memory_linker import annotations, contextlib, math, re, sqlite3, Path, Any, _tok, _table_exists, _bm25_score, search_all_knowledge  # noqa: F401
from zimil.memory import memory_linker as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
