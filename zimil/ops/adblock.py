"""Record 52 (owner): the ad-block toggle — while it is ON, no ads.

One honest switch, three layers:
1. ZiMiL's own fetching/browser layer: ad-network domains and ad/vast
   paths are refused before they load (tool: this module's
   `should_block`, wired into the webpage fetch tool).
2. A persisted owner toggle (data/adblock.json) flipped from the
   control panel or by voice/chat («فعّل منع الإعلانات»).
3. Device-wide guidance for Android's Private DNS (settings steps in
   `guide_ar`) — the only OS-level way to filter ads inside OTHER apps
   without root; ZiMiL cannot rewrite another app's closed ad layer,
   and we say so plainly instead of pretending otherwise.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "adblock.json"

# Well-known ad-serving suffixes (matched against the URL host).
_BLOCK_SUFFIXES: tuple[str, ...] = (
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "adservice.google.",
    "ads.google.com",
    "amazon-adsystem.com",
    "adsystem.amazon.",
    "moatads.com",
    "smartadserver.com",
    "pubmatic.com",
    "rubiconproject.com",
    "taboola.com",
    "outbrain.com",
    "scorecardresearch.com",
    "adsbygoogle",
    "adnxs.com",
    "criteo.com",
    "quantserve.com",
)

# Ad / popunder / video-ad path markers.
_BLOCK_PATH_MARKERS: tuple[str, ...] = (
    "/ads/", "adservice", "adsby", "/vast", "vpaid", "popunder",
    "/ad/", "_ad_", "advertisement", "/promoted/",
)


def _read_state() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_state(state: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def is_enabled() -> bool:
    return bool(_read_state().get("enabled"))


def set_enabled(enabled: bool) -> dict[str, Any]:
    _write_state({"enabled": bool(enabled)})
    return status()


def should_block(url: str, *, enabled: bool | None = None) -> tuple[bool, str]:
    """(blocked, reason_ar): would the ad filter refuse this URL now?"""
    if enabled is None:
        enabled = is_enabled()
    if not enabled:
        return False, ""
    raw = str(url or "").strip()
    if not raw:
        return False, ""
    try:
        parsed = urlparse(raw if "://" in raw else "https://" + raw)
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
    except Exception:
        return False, ""
    for suffix in _BLOCK_SUFFIXES:
        if host == suffix or host.endswith("." + suffix) or suffix in host:
            return True, f"نطاق إعلانات معروف ({suffix})"
    for marker in _BLOCK_PATH_MARKERS:
        if marker in path:
            return True, f"مسار إعلاني ({marker.strip('/')})"
    return False, ""


def guide_ar() -> str:
    return (
        "منع الإعلانات على الجهاز كله (أندرويد): الإعدادات ← الشبكة والإنترنت ← "
        "DNS خاص (Private DNS) ← اختر اسم مزوّد DNS الخاص واكتب اسم مزوّد فلترة "
        "موثوق تختاره بنفسك (مثال شائع: dns.adguard-dns.com) ← حفظ. "
        "ده بيمنع نطاقات الإعلانات في كل الأبلكيشنات قدر الإمكان من غير روت. "
        "أما إعلانات جوه أبلكيشن مقفولة المصدر، فزميل بيمنعها في طبقاته هو "
        "(المتصفح والجلب) ومبيقدرش يعدّل كود أبلكيشن تاني من جوّه."
    )


def status() -> dict[str, Any]:
    enabled = is_enabled()
    return {
        "ok": True,
        "enabled": enabled,
        "blocked_suffixes": len(_BLOCK_SUFFIXES),
        "report_ar": ("منع الإعلانات شغّال دلوقتي في طبقات زميل." if enabled else
                      "منع الإعلانات مقفول — فعّله بكلمة «فعّل منع الإعلانات»."),
        "guide_ar": guide_ar(),
    }
