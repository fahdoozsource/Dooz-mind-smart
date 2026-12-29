"""Compat shim — canonical location: zimil.studio.tool_catalog (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import tool_catalog` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.tool_catalog`.
"""
import sys as _sys

from zimil.studio.tool_catalog import *  # noqa: F401,F403
from zimil.studio.tool_catalog import annotations, importlib, shutil, Any, _EXTERNALS, _KNOWN_PROBLEMS, _probe, build_catalog, TRUSTED_SOURCES_NOTE, _ctxlib, _re, _sqlite3, _sp, _threading, _time, _Path, _PROP_LOCK, _ALLOWED_INSTALL_PREFIXES, _prop_connect, _slugify, ToolProposalsStore, _probe_ok, install_proposal, catalog_install_fields  # noqa: F401
from zimil.studio import tool_catalog as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
