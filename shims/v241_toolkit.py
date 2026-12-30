"""Compat shim — canonical location: zimil.studio.v241_toolkit (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import v241_toolkit` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.v241_toolkit`.
"""
import sys as _sys

from zimil.studio.v241_toolkit import *  # noqa: F401,F403
from zimil.studio.v241_toolkit import annotations, base64, contextlib, re, shutil, sqlite3, subprocess, tempfile, time, Path, Any, _CONTRACT_WARN_WORDS, _AR_STOPWORDS, _ensure_tables, build_daily_brief, _analyze_ocr_text, run_local_ocr, _extract_keywords, check_ats_fit, add_favorite, list_favorites, delete_favorite  # noqa: F401
from zimil.studio import v241_toolkit as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
