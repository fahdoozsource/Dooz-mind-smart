"""Compat shim — canonical location: zimil.web.digest_reports (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import digest_reports` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.digest_reports`.
"""
import sys as _sys

from zimil.web.digest_reports import *  # noqa: F401,F403
from zimil.web.digest_reports import annotations, json, re, sqlite3, threading, time, closing, datetime, timedelta, Path, Any, Callable, _LOCK, compute_next_due, DigestStore, _in_range, _titles, collect_digest_facts, digest_fallback_body, digest_voice_text, digest_lesson_payload, ProjectDigestScheduler  # noqa: F401
from zimil.web import digest_reports as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
