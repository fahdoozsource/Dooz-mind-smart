"""Record 60 (owner): automatic self-check triggers.

The self-check used to run only right after `dooz update`. The owner
also wants it on EVERY server start and whenever the network comes
back (server restarted / wifi dropped and returned), so a dead or
broken part is reported instead of surprising him mid-conversation.
Everything here is best-effort and quiet: failures inside the checker
itself are swallowed, and runs are throttled to at most one per
10 minutes so a flapping connection cannot spam the report.
"""

from __future__ import annotations

import logging
import os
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

    for host in ("dns.google", "one.one.one.one"):
        try:
            socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
            return True
        except Exception:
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
    """Record 61 (owner suggestions 2+5): every 12 hours — run the
    weekly Drive restore test when due and alert once a day if the
    newest project backup on Drive goes stale (>7 days / failed /
    never). Quiet and best-effort by design."""
    import time as _time61

    def _maint() -> None:
        _time61.sleep(120)
        while True:
            try:
                from zimil.ops.backup import (
                    check_drive_backup_staleness,
                    maybe_nightly_project_backup,
                    maybe_weekly_restore_test,
                )

                # Full-project Drive backup/restore automation is opt-in only.
                # Keep it disabled until the owner explicitly enables the encrypted
                # backup workflow after reviewing its recovery key and restore test.
                if os.environ.get("DOOZ_ENABLE_PROJECT_BACKUP", "").strip() == "1":
                    maybe_weekly_restore_test()
                    check_drive_backup_staleness()
                    maybe_nightly_project_backup()
            except Exception as exc:
                _LOG.error(
                    "Maintenance watcher iteration failed (%s)",
                    type(exc).__name__,
                )
            _time61.sleep(max(3600.0, float(interval)))

    threading.Thread(target=_maint, daemon=True, name="zimil-maint-61").start()
