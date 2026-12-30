"""Compat shim — canonical location: zimil.providers.provider_health (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import provider_health` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.providers.provider_health`.
"""
import sys as _sys

from zimil.providers.provider_health import *  # noqa: F401,F403
from zimil.providers.provider_health import annotations, contextlib, dt, os, sqlite3, time, Path, Any, _PROVIDER_ENV, _conn, _ensure_table, record_provider_call, get_provider_health_report  # noqa: F401
from zimil.providers import provider_health as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
