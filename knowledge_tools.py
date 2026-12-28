"""Compat shim — canonical location: zimil.memory.knowledge_tools (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import knowledge_tools` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.knowledge_tools`.
"""
import sys as _sys

from zimil.memory.knowledge_tools import *  # noqa: F401,F403
from zimil.memory.knowledge_tools import annotations, contextlib, html, ipaddress, re, socket, sqlite3, time, urllib, Path, Any, _ACTION_VERBS, _DATE_HINT_RE, _SEED_WORKSPACES, _conn, _ensure_tables, _seed_workspaces_if_empty, voice_to_action_plan, list_workspaces, create_workspace, activate_workspace, add_flashcard, list_flashcards, review_flashcard, delete_flashcard, _is_safe_public_url, _SafeRedirectHandler, _strip_html, digest_text_or_url  # noqa: F401
from zimil.memory import knowledge_tools as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
