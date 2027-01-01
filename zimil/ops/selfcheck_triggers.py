"""Record 60 (owner): automatic self-check triggers.

The self-check used to run only right after `dooz update`. The owner
also wants it on EVERY server start and whenever the network comes
back (server restarted / wifi dropped and returned), so a dead or
broken part is reported instead of surprising him mid-conversation.
Everything here is best-effort and throttled to at most one run per
10 minutes. Failures are logged with a bounded error type; they are not
reported as successful checks.
"""

from __future__ import annotations

import logging
import threading
import time

_LAST_RUN = 0.0
_LOCK = threading.Lock()
_MIN_INTERVAL = 600.0
_LOG = logging.getLogger(__name__)


def _run(trigger_ar: str) -> dict:
    global _LAST_RUN
    with _LOCK:
        now = time.time()
        if _LAST_RUN and (now - _LAST_RUN) < _MIN_INTERVAL:
            return {"skipped": True, "trigger": trigger_ar}
        _LAST_RUN = now
    try:
        from scripts.selfcheck import run_auto_check

        return run_auto_check(trigger_ar)
    except Exception as exc:
        _LOG.error(
            "Automatic self-check failed for trigger %s (%s)",
            trigger_ar,
            type(exc).__name__,
        )
        return {"ok": False, "trigger": trigger_ar, "error_type": type(exc).__name__}


def run_startup_check() -> None:
    """Fire one background self-check at server boot (Record 60)."""
    threading.Thread(
        target=_run, args=("بدء تشغيل السيرفر",), daemon=True, name="zimil-selfcheck-start"
    ).start()


def _online() -> bool:
    import socket

    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            with socket.create_connection((host, 443), timeout=3):
                return True
        except OSError:
            continue
    return False


def start_network_watcher(interval: float = 60.0) -> None:
    """Run the self-check when connectivity returns after being down."""

    def _watch() -> None:
        was_online = None
        while True:
            try:
                online = _online()
                if was_online is False and online:
                    _run("رجوع الشبكة")
                was_online = online
            except Exception as exc:
                _LOG.error(
                    "Network self-check watcher iteration failed (%s)",
                    type(exc).__name__,
                )
            time.sleep(max(10.0, float(interval)))

    threading.Thread(target=_watch, daemon=True, name="zimil-selfcheck-net").start()


def start_maintenance_watcher(interval: float = 3600.0) -> None:
    """Keep legacy full-project Drive automation disabled.

    The previous path creates an unencrypted source archive and is not
    suitable for the owner's recovery requirements. The encrypted CLI is
    implemented separately but remains manual and disabled by default.
    This compatibility entry point intentionally starts no background task.
    """
    _LOG.info(
        "Full-project backup automation is disabled pending owner opt-in and restore verification."
    )
    return None
