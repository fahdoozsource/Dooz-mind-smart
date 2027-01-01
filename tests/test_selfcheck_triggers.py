from __future__ import annotations

import logging
from unittest import mock

from zimil.ops import selfcheck_triggers


def test_online_requires_a_real_tcp_connection() -> None:
    with mock.patch("socket.create_connection", side_effect=[OSError("offline"), mock.MagicMock()]) as connect:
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
