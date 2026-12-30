"""Compat shim — canonical location: zimil.brain.shared_brain (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import shared_brain` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.shared_brain`.
"""
import sys as _sys

from zimil.brain.shared_brain import *  # noqa: F401,F403
from zimil.brain.shared_brain import annotations, contextlib, re, sqlite3, time, Path, Any, _SCRUB_PATTERNS, _BLOCKED_MARKERS, _SEED_ENTRIES, _ensure_tables, _normalize_ar, sanitize_for_shared_brain, _safety_check, _row_to_entry, submit_shared_entry, list_shared_entries, review_shared_entry, vote_shared_entry, query_shared_brain, format_shared_brain_hint, merge_remote_starter_entries, _ALLOWED_ANALYTICS_BUCKETS, record_topic_hit, get_anonymous_analytics, pull_remote_starter_bundle  # noqa: F401
from zimil.brain import shared_brain as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
