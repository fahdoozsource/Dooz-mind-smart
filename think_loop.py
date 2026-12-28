"""Compat shim — canonical location: zimil.brain.think_loop (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import think_loop` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.think_loop`.
"""
import sys as _sys

from zimil.brain.think_loop import *  # noqa: F401,F403
from zimil.brain.think_loop import annotations, contextlib, hashlib, sqlite3, threading, time, Path, Any, Callable, _LOCK, _connect, _Meta, ProactiveThinker  # noqa: F401
from zimil.brain import think_loop as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
