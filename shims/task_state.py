"""Compat shim — canonical location: zimil.ops.task_state (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import task_state` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.task_state`.
"""
import sys as _sys

from zimil.ops.task_state import *  # noqa: F401,F403
from zimil.ops.task_state import annotations, contextlib, json, sqlite3, threading, time, Path, Any, _LOCK, _connect, _slim_steps, capture_git_snapshot, CheckpointStore  # noqa: F401
from zimil.ops import task_state as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
