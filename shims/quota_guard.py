"""Compat shim — canonical location: zimil.ops.quota_guard (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import quota_guard` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.quota_guard`.
"""
import sys as _sys

from zimil.ops.quota_guard import *  # noqa: F401,F403
from zimil.ops.quota_guard import annotations, contextlib, logging, sqlite3, time, Path, Any, DEFAULT_LIMITS, _conn, _today, record_and_check_quota, get_quota_status, archive_and_confirm_cleanup, _target_dirs, preview_multi_cleanup, execute_multi_cleanup  # noqa: F401
from zimil.ops import quota_guard as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
