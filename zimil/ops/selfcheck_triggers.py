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

import json
import logging
import os
import threading
import time

_LAST_RUN = 0.0
_LOCK = threading.Lock()
_MIN_INTERVAL = 600.0
_LOG = logging.getLogger(__name__)
_SECURITY_LOCK = threading.Lock()
_SECURITY_STARTED = False


def security_scan_interval_seconds(environ: dict[str, str] | None = None) -> int | None:
    """Return the configured periodic security scan interval; None disables it."""
    env = os.environ if environ is None else environ
    if str(env.get("ZIMIL_SECURITY_SCAN", "1")).strip().lower() in ("0", "false", "off", "no"):
        return None
    try:
        hours = int(str(env.get("ZIMIL_SECURITY_SCAN_HOURS", "12")).strip())
    except (TypeError, ValueError):
        hours = 12
    return max(1, min(hours, 168)) * 3600


def run_security_scan_once() -> dict:
    """Run the defensive scan, save a private report, and notify the owner on findings."""
    from zimil.core import config
    from zimil.core.router_text_utils import atomic_write_json
    from zimil.ops.inspect_security import run_security_scan

    report = run_security_scan(auto_fix=True)
    report_path = config.DATA_DIR / "security_scan_latest.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(report_path, report)
    os.chmod(report_path, 0o600)

    counts = report.get("counts") or {}
    critical = int(counts.get("critical") or 0)
    warnings = int(counts.get("warning") or 0)
    if critical or warnings:
        from zimil.web.rules_guard import OwnerNotifyStore

        findings = report.get("findings") or []
        details = []
        for item in findings:
            if item.get("severity") not in ("critical", "warning"):
                continue
            details.append(
                f"• {item.get('severity')}: {item.get('title')} — "
                f"{item.get('detail')} — الحل المقترح: {item.get('fix')}"
            )
        body = (
            f"نتيجة الفحص الأمني الدوري: {critical} حرجة، {warnings} تحذير.\n"
            + "\n".join(details[:12])
            + "\nالإصلاح التلقائي اقتصر على حماية .env الآمنة؛ أي تغيير حساس ينتظر موافقتك."
        )
        OwnerNotifyStore(config.DB_PATH).create(
            title="🛡️ نتيجة الفحص الأمني الدوري",
            body=body[:2900],
            kind="security",
        )
    return report


def start_security_watcher(interval_seconds: int | None = None) -> None:
    """Run the security scan at startup and every configured N hours."""
    global _SECURITY_STARTED
    interval = security_scan_interval_seconds() if interval_seconds is None else max(1, int(interval_seconds))
    if interval is None:
        _LOG.info("Periodic security scan is disabled by ZIMIL_SECURITY_SCAN=0.")
        return
    with _SECURITY_LOCK:
        if _SECURITY_STARTED:
            return
        _SECURITY_STARTED = True

    def _watch() -> None:
        while True:
            try:
                run_security_scan_once()
            except Exception as exc:
                _LOG.error("Periodic security scan failed (%s)", type(exc).__name__)
            time.sleep(interval)

    threading.Thread(target=_watch, daemon=True, name="zimil-security-scan").start()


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
    """Require an actual outbound TCP connection, not DNS resolution alone."""
    import socket

    for address in (("1.1.1.1", 443), ("8.8.8.8", 443)):
        try:
            with socket.create_connection(address, timeout=3):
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
    suitable for the owner's recovery requirements. This compatibility
    entry point intentionally starts no background task; it can be
    replaced only by the separately reviewed encrypted implementation.
    """
    _LOG.info(
        "Full-project Drive automation is disabled pending encrypted backup implementation and owner approval."
    )
    return None
