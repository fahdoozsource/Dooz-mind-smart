"""Test suite for ZiMiL (زميل)."""

# CI stability: disable the background lesson-audit thread during tests.
# router.generate spawns daemon thread _safe_bg_audit (5 rounds + web search) that
# outlives the test and writes into the temp data dir while TemporaryDirectory.cleanup()
# runs -> OSError [Errno 39] Directory not empty (flaky red CI on main push).
import os as _os

_os.environ.setdefault("DOOZ_DISABLE_BG_AUDIT", "1")
