"""Compat shim — canonical location: zimil.studio.tools_radar (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import tools_radar` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.tools_radar`.
"""
import sys as _sys

from zimil.studio.tools_radar import *  # noqa: F401,F403
from zimil.studio.tools_radar import annotations, importlib, shutil, Any, TRUSTED_TOOLS_CATALOG, _is_installed, scan_tools_radar  # noqa: F401
from zimil.studio import tools_radar as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
