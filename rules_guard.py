"""Compat shim — canonical location: zimil.web.rules_guard (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import rules_guard` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.rules_guard`.
"""
import sys as _sys

from zimil.web.rules_guard import *  # noqa: F401,F403
from zimil.web.rules_guard import annotations, contextlib, json, sqlite3, threading, time, Path, Any, _LOCK, RULE_CATEGORIES, _CATEGORY_HINTS, suggest_category, _connect, RulesStore, ReportsStore, OwnerNotifyStore  # noqa: F401
from zimil.web import rules_guard as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
