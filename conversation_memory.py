"""Compat shim — canonical location: zimil.memory.conversation_memory (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import conversation_memory` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.conversation_memory`.
"""
import sys as _sys

from zimil.memory.conversation_memory import *  # noqa: F401,F403
from zimil.memory.conversation_memory import annotations, re, sqlite3, Path, Any, _CONFIRM_WORDS, _CANCEL_WORDS, _SENSITIVE_PHONE_MAP, _norm, _ensure_tables, save_turn, get_history, clear_chat_memory, maybe_set_pending_action, consume_pending_confirmation  # noqa: F401
from zimil.memory import conversation_memory as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
