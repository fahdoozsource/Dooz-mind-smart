"""ZiMiL v2.4.2 Auto-Updating APK Download Hub & Update Notifier (`apk_updater.py`).

Provides ONE always-current APK download hub across every ZiMiL channel (Web, Hub, Telegram,
API, CLI, README & inside the Android APK itself!).
- Points dynamically to the latest GitHub Releases APK + Actions artifact fallback.
- Compares `client_version` against the latest known release and returns a sleek update banner
  with PUBLIC-SAFE "What's New" notes (NO internal filenames or architecture secrets!).
- Respects Android's real OS security model: silent background installation without user tap
  is forbidden by Android; our 1-tap button downloads & triggers Android's standard installer.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from zimil.core import config

REPO_SLUG = "fahdoozsource/Dooz-mind-smart"
RELEASES_LATEST_URL = f"https://github.com/{REPO_SLUG}/releases/latest"
ACTIONS_APK_URL = f"https://github.com/{REPO_SLUG}/actions/workflows/build-apk.yml"

PUBLIC_WHATS_NEW: tuple[str, ...] = (
    "أوامر موحّدة أسرع على الويب وتيليجرام والتطبيق في نفس الوقت.",
    "ذكاء نداء مطوّر يميّز بين مناداة ZiMiL والحديث مع الأصدقاء.",
    "رادار ترندات يومية وتقنية واستوديو حملات إعلانية وبناء مواقع وألعاب وتطبيقات.",
    "حماية محسّنة ضد الخدع والاحتيال مع ذاكرة موثّقة أوفلاين.",
    "شعار ZiMiL الرسمي الجديد وأداء أخف للهواتف الضعيفة والمتوسطة.",
)


def _ver_tuple(v: str) -> tuple[int, ...]:
    nums: list[int] = []
    for part in str(v or "").lstrip("v").split("-")[0].split("."):
        try:
            nums.append(int(part))
        except ValueError:
            nums.append(0)
    return tuple(nums or [0])


def _fetch_latest_github_release(timeout: int = 4) -> dict[str, Any] | None:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO_SLUG}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "ZiMiL-APK-Updater/2.4.2"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read(64_000).decode("utf-8"))
    apk_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".apk"):
            apk_url = str(asset.get("browser_download_url") or "")
            break
    tag = str(data.get("tag_name") or "").strip()
    return {
        "latest_version": tag.lstrip("v").replace("-apk", "") or config.APP_VERSION,
        "download_url": apk_url or str(data.get("html_url") or RELEASES_LATEST_URL),
        "release_notes": str(data.get("body") or "").strip()[:500],
        "source": "github_release_live",
    }


def get_apk_update_info(client_version: str = "", *, allow_network: bool = False) -> dict[str, Any]:
    """Return latest always-updated APK download info & whether client needs an update."""
    latest_ver = config.APP_VERSION
    dl_url = RELEASES_LATEST_URL
    source = "local_version_manifest"
    extra_notes = ""

    if allow_network:
        try:
            live = _fetch_latest_github_release()
            if live:
                latest_ver = live["latest_version"]
                dl_url = live["download_url"]
                extra_notes = live["release_notes"]
                source = live["source"]
        except Exception:
            pass

    cv = str(client_version or "").strip()
    update_available = bool(cv and _ver_tuple(latest_ver) > _ver_tuple(cv))
    return {
        "ok": True,
        "app_name": config.APP_NAME,
        "latest_version": latest_ver,
        "client_version": cv or config.APP_VERSION,
        "update_available": update_available,
        "download_url": dl_url,
        "releases_page": RELEASES_LATEST_URL,
        "actions_build_url": ACTIONS_APK_URL,
        "whats_new": list(PUBLIC_WHATS_NEW),
        "release_notes_excerpt": extra_notes,
        "install_note": "اضغط تنزيل وتثبيت APK (Android يطلب ضغطة موافقة واحدة لأمان جهازك عند كل تحديث).",
        "source": source,
    }
