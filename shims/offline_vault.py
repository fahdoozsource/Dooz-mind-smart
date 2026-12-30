"""Compat shim — canonical location: zimil.memory.offline_vault (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import offline_vault` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.memory.offline_vault`.
"""
import sys as _sys

from zimil.memory.offline_vault import *  # noqa: F401,F403
from zimil.memory.offline_vault import annotations, json, logging, re, time, Path, Any, config, _log, DEFAULT_VAULT_PATH, MAX_VAULT_ENTRIES, _REDACT_RE, _sanitize, record_vault_entry, get_vault_stats, search_vault_offline  # noqa: F401
from zimil.memory import offline_vault as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
