"""Compat shim — canonical location: zimil.knowledge.study_coach (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import study_coach` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.knowledge.study_coach`.
"""
import sys as _sys

from zimil.knowledge.study_coach import *  # noqa: F401,F403
from zimil.knowledge.study_coach import annotations, sqlite3, datetime, timedelta, timezone, Path, Any, _INTERVALS, _ensure_table, generate_cards_from_knowledge, review_study_card, list_due_study_cards  # noqa: F401
from zimil.knowledge import study_coach as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
