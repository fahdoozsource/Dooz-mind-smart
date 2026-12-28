"""Compat shim — canonical location: zimil.studio.builder_studio (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import builder_studio` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.builder_studio`.
"""
import sys as _sys

from zimil.studio.builder_studio import *  # noqa: F401,F403
from zimil.studio.builder_studio import annotations, html, sqlite3, Path, Any, _TYPE_LABELS, _norm_type, _build_website_html, _build_game_html, _build_app_html, _build_tool_html, _ensure_table, create_project, list_projects, get_project_html  # noqa: F401
from zimil.studio import builder_studio as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
