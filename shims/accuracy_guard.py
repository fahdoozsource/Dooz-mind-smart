"""Compat shim — canonical location: zimil.brain.accuracy_guard (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import accuracy_guard` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.accuracy_guard`.
"""
import sys as _sys

from zimil.brain.accuracy_guard import *  # noqa: F401,F403
from zimil.brain.accuracy_guard import annotations, re, sqlite3, Path, Any, _OVERCONFIDENT_CUES, _PERCENT_RE, _URL_RE, _ensure_table, check_claim_calibration, record_correction, list_correction_rules  # noqa: F401
from zimil.brain import accuracy_guard as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
