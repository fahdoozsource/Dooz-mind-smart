"""Compat shim — canonical location: zimil.studio.ad_studio (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import ad_studio` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.ad_studio`.
"""
import sys as _sys

from zimil.studio.ad_studio import *  # noqa: F401,F403
from zimil.studio.ad_studio import annotations, json, sqlite3, Path, Any, _PLATFORMS, _RISKY_AD_CLAIMS, _norm_platform, _ensure_table, build_ad_campaign, list_ad_campaigns  # noqa: F401
from zimil.studio import ad_studio as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
