"""Compat shim — canonical location: zimil.core.privacy_shield (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import privacy_shield` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.core.privacy_shield`.
"""
import sys as _sys

from zimil.core.privacy_shield import *  # noqa: F401,F403
from zimil.core.privacy_shield import annotations, os, re, Path, _PROBE_WORDS, _SECRET_LEAK_RE, strip_telegram_markdown, is_owner_telegram, is_architecture_probe, public_agents_overview, owner_self_report, enforce_public_privacy, guard_identity_reply  # noqa: F401
from zimil.core import privacy_shield as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
