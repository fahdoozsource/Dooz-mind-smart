"""Compat shim — canonical location: zimil.brain.goal_radar (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import goal_radar` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.goal_radar`.
"""
import sys as _sys

from zimil.brain.goal_radar import *  # noqa: F401,F403
from zimil.brain.goal_radar import annotations, sqlite3, datetime, timezone, Path, Any, build_daily_priorities  # noqa: F401
from zimil.brain import goal_radar as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
