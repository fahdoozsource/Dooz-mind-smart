"""Compat shim — canonical location: zimil.ops.phone_actions (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import phone_actions` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.phone_actions`.
"""
import sys as _sys

from zimil.ops.phone_actions import *  # noqa: F401,F403
from zimil.ops.phone_actions import annotations, contextlib, re, shutil, sqlite3, subprocess, time, urllib, Path, Any, PERMISSION_SCOPES, _APP_SHORTCUTS, _DESTRUCTIVE_RE, _ensure_tables, list_phone_permissions, get_permission_status, set_phone_permission, add_note, list_notes, delete_note, add_task, list_tasks, toggle_task, delete_task, _try_open_url, _need_perm_reply, execute_phone_intent  # noqa: F401
from zimil.ops import phone_actions as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
