"""Compat shim — canonical location: zimil.brain.self_eval (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import self_eval` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.self_eval`.
"""
import sys as _sys

from zimil.brain.self_eval import *  # noqa: F401,F403
from zimil.brain.self_eval import annotations, re, Any, _STOP, _OVERCLAIM_RE, _STEP_RE, _tokens, evaluate_reply  # noqa: F401
from zimil.brain import self_eval as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
