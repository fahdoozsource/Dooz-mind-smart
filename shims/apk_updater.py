"""Compat shim — canonical location: zimil.ops.apk_updater (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import apk_updater` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.apk_updater`.
"""
import sys as _sys

from zimil.ops.apk_updater import *  # noqa: F401,F403
from zimil.ops.apk_updater import annotations, json, urllib, Any, config, REPO_SLUG, RELEASES_LATEST_URL, ACTIONS_APK_URL, PUBLIC_WHATS_NEW, _ver_tuple, _fetch_latest_github_release, get_apk_update_info  # noqa: F401
from zimil.ops import apk_updater as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
