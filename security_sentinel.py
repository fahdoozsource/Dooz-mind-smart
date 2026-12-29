"""Compat shim — canonical location: zimil.ops.security_sentinel (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import security_sentinel` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.security_sentinel`.
"""
import sys as _sys

from zimil.ops.security_sentinel import *  # noqa: F401,F403
from zimil.ops.security_sentinel import annotations, base64, re, sqlite3, urllib, Path, Any, _ZERO_WIDTH_RE, _BASE64_CAND_RE, _HEX_CAND_RE, _CATEGORIES, _SAFE_REDIRECTS, _deobfuscate, _ensure_table, _recent_strike_count, _log_event, get_security_events, inspect_message_security  # noqa: F401
from zimil.ops import security_sentinel as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
