"""Compat shim — canonical location: zimil.web.unified_commands (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import unified_commands` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.unified_commands`.
"""
import sys as _sys

from zimil.web.unified_commands import *  # noqa: F401,F403
from zimil.web.unified_commands import annotations, Path, Any, _OWNER_ON_PHRASES, _OWNER_RESET_TARGETS, _owner_webapp_markup, _OWNER_OFF_PHRASES, _GUEST_ON_PHRASES, _GUEST_OFF_PHRASES, detect_guest_mode_phrase, _GUEST_SCOPE_KEYWORDS, _GUEST_LENT_MARKERS, _GUEST_ALLOW_MARKERS, parse_guest_scopes, detect_guest_dictation, _normalize_ar, detect_owner_mode_phrase, handle_unified_command  # noqa: F401
from zimil.web import unified_commands as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
