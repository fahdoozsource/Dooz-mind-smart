"""Compat shim — canonical location: zimil.brain.smart_router (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import smart_router` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.smart_router`.
"""
import sys as _sys

from zimil.brain.smart_router import *  # noqa: F401,F403
from zimil.brain.smart_router import annotations, Path, Any, get_provider_health_report, _TASK_PREFS, _TASK_LABELS, classify_task, choose_provider_plan  # noqa: F401
from zimil.brain import smart_router as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
