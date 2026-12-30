"""Compat shim — canonical location: zimil.brain.cross_verify (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import cross_verify` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.cross_verify`.
"""
import sys as _sys

from zimil.brain.cross_verify import *  # noqa: F401,F403
from zimil.brain.cross_verify import annotations, re, Any, Callable, _token_overlap, verify_with_two_models  # noqa: F401
from zimil.brain import cross_verify as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
