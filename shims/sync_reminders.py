"""Compat shim — canonical location: zimil.memory.sync_reminders (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import sync_reminders` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.sync_reminders`.
"""
import sys as _sys

from zimil.memory.sync_reminders import *  # noqa: F401,F403
from zimil.memory.sync_reminders import annotations, contextlib, dt, re, sqlite3, time, uuid, Path, Any, _VALID_STATUS, _DATE_RE, _ALT_DATE_RE, _AMOUNT_RE, _conn, _ensure_tables, _normalize_date, parse_invoice_due_date, _next_version, create_reminder, update_reminder, sync_reminders_since, build_due_alerts, export_ics_feed  # noqa: F401
from zimil.memory import sync_reminders as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
