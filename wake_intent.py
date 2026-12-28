"""Compat shim — canonical location: zimil.voice.wake_intent (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import wake_intent` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.voice.wake_intent`.
"""
import sys as _sys

from zimil.voice.wake_intent import *  # noqa: F401,F403
from zimil.voice.wake_intent import annotations, re, sqlite3, Path, Any, WAKE_REPLIES_AR, WAKE_REPLIES_EN, STRICT_WAKE_PHRASES, _TASHKEEL_RE, _PUNCT_RE, _STRICT_PATTERNS, normalize_wake_text, _pick_next_reply, evaluate_wake_intent, check_wake_intent  # noqa: F401
from zimil.voice import wake_intent as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
