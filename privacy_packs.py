"""Compat shim — canonical location: zimil.core.privacy_packs (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import privacy_packs` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.core.privacy_packs`.
"""
import sys as _sys

from zimil.core.privacy_packs import *  # noqa: F401,F403
from zimil.core.privacy_packs import annotations, io, re, subprocess, time, zipfile, Path, Any, _REDACT_RULES, redact_secrets_live, _EXCLUDED_DIRS, _EXCLUDED_NAMES, _EXCLUDED_EXTS, build_workspace_snapshot_zip, compute_cost_tracker, export_brain_pack, import_brain_pack, get_live_file_activity  # noqa: F401
from zimil.core import privacy_packs as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
