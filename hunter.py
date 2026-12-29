"""Compat shim — canonical location: zimil.ops.hunter (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import hunter` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.hunter`.
"""
import sys as _sys

from zimil.ops.hunter import *  # noqa: F401,F403
from zimil.ops.hunter import annotations, Any, MAX_DRAFT_CHARS, _clean, compliance_check, draft_outreach, save_draft, hunter_draft  # noqa: F401
from zimil.ops import hunter as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
