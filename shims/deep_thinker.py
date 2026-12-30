"""Compat shim — canonical location: zimil.brain.deep_thinker (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import deep_thinker` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.deep_thinker`.
"""
import sys as _sys

from zimil.brain.deep_thinker import *  # noqa: F401,F403
from zimil.brain.deep_thinker import annotations, re, Path, Any, lookup_local_knowledge, _RISK_HINTS, _extract_subquestions, deep_analyze  # noqa: F401
from zimil.brain import deep_thinker as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
