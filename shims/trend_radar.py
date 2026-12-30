"""Compat shim — canonical location: zimil.studio.trend_radar (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import trend_radar` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.trend_radar`.
"""
import sys as _sys

from zimil.studio.trend_radar import *  # noqa: F401,F403
from zimil.studio.trend_radar import annotations, json, re, time, urllib, ET, Counter, Any, config, _CACHE_FILE, _STOP_WORDS, _INTENT_RULES, _ACTION_TIPS, _SUPPORTED_GEOS, classify_intent, analyze_search_queries, _fetch_google_trends_rss, _fetch_hn_tech_trends, _load_cache, _save_cache, fetch_trends  # noqa: F401
from zimil.studio import trend_radar as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
