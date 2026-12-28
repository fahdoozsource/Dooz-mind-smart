"""Compat shim — canonical location: zimil.ops.termux_helper (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import termux_helper` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.termux_helper`.
"""
import sys as _sys

from zimil.ops.termux_helper import *  # noqa: F401,F403
from zimil.ops.termux_helper import annotations, sqlite3, Path, Any, _PATTERNS, _IMP_LABELS, explain_termux_error, _ensure_inbox, log_termux_error, list_active_termux_errors, resolve_termux_error  # noqa: F401
from zimil.ops import termux_helper as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
