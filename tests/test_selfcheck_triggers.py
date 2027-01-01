from __future__ import annotations

import json
import logging
from unittest import mock

from scripts import selfcheck
from zimil.ops import selfcheck_triggers


def test_online_requires_a_real_tcp_connection() -> None:
    with mock.patch(
        "socket.create_connection",
        side_effect=[OSError("offline"), mock.MagicMock()],
    ) as connect:
        assert selfcheck_triggers._online() is True
    assert connect.call_count == 2
    assert connect.call_args_list[0].args[0] == ("1.1.1.1", 443)
    assert connect.call_args_list[0].kwargs["timeout"] == 3


def test_online_returns_false_when_all_probes_fail() -> None:
    with mock.patch("socket.create_connection", side_effect=OSError("offline")) as connect:
        assert selfcheck_triggers._online() is False
    assert connect.call_count == 2


def test_legacy_maintenance_watcher_does_not_start_a_thread(caplog) -> None:
    with caplog.at_level(logging.INFO):
        assert selfcheck_triggers.start_maintenance_watcher() is None
    assert "disabled pending owner opt-in" in caplog.text


def test_security_scan_interval_defaults_to_twelve_hours_and_can_be_disabled() -> None:
    assert selfcheck_triggers.security_scan_interval_seconds({}) == 12 * 3600
    assert selfcheck_triggers.security_scan_interval_seconds({"ZIMIL_SECURITY_SCAN": "0"}) is None
    assert selfcheck_triggers.security_scan_interval_seconds({"ZIMIL_SECURITY_SCAN_HOURS": "999"}) == 168 * 3600
    assert selfcheck_triggers.security_scan_interval_seconds({"ZIMIL_SECURITY_SCAN_HOURS": "bad"}) == 12 * 3600


def test_periodic_security_scan_saves_private_report_and_notifies_owner(tmp_path) -> None:
    from zimil.core import config
    from zimil.web.rules_guard import OwnerNotifyStore

    report = {
        "ok": True,
        "counts": {"critical": 1, "warning": 1, "info": 0},
        "findings": [
            {"severity": "critical", "title": "مشكلة حرجة", "detail": "تفصيل", "fix": "حل"},
            {"severity": "warning", "title": "تحذير", "detail": "تفصيل", "fix": "حل"},
        ],
    }
    with mock.patch.object(config, "DATA_DIR", tmp_path), \\
         mock.patch.object(config, "DB_PATH", tmp_path / "zimil.db"), \\
         mock.patch("zimil.ops.inspect_security.run_security_scan", return_value=report):
        result = selfcheck_triggers.run_security_scan_once()

    saved = tmp_path / "security_scan_latest.json"
    assert result == report
    assert json.loads(saved.read_text(encoding="utf-8")) == report
    assert saved.stat().st_mode & 0o777 == 0o600
    pending = OwnerNotifyStore(tmp_path / "zimil.db").list_items(pending_only=True)
    assert len(pending) == 1
    assert pending[0]["kind"] == "security"
    assert "مشكلة حرجة" in pending[0]["body"]


def test_selfcheck_report_is_atomic_and_private(tmp_path) -> None:
    ok, error = selfcheck._write_report({"ok": True}, tmp_path)
    report = tmp_path / "selfcheck_report.json"
    assert ok is True
    assert error == ""
    assert json.loads(report.read_text(encoding="utf-8")) == {"ok": True}
    assert report.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.glob(".selfcheck-report-*.tmp")) == []


def test_selfcheck_report_write_failure_is_reported(tmp_path) -> None:
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("file", encoding="utf-8")
    ok, error = selfcheck._write_report({"ok": True}, blocked)
    assert ok is False
    assert error == "FileExistsError"
