"""Compat shim — canonical location: zimil.voice.greeting_engine (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import greeting_engine` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.voice.greeting_engine`.
"""
import sys as _sys

from zimil.voice.greeting_engine import *  # noqa: F401,F403
from zimil.voice.greeting_engine import annotations, hashlib, re, time, _AR_NEW_CHAT_OPENERS, _EN_NEW_CHAT_OPENERS, _AR_FIRST_TIME_INTRO, _EN_FIRST_TIME_INTRO, _GREETING_PREFIX_RE, _is_english, is_pure_greeting, pick_opener, format_turn_reply  # noqa: F401
from zimil.voice import greeting_engine as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
