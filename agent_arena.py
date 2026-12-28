"""Compat shim — canonical location: zimil.brain.agent_arena (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import agent_arena` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.agent_arena`.
"""
import sys as _sys

from zimil.brain.agent_arena import *  # noqa: F401,F403
from zimil.brain.agent_arena import annotations, contextlib, json, sqlite3, time, Path, Any, RANKS, STRIKE_LIMIT, rank_for_points, _conn, _ensure_all_agents, get_arena_board, record_arena_outcome, submit_tool_request, decide_tool_request  # noqa: F401
from zimil.brain import agent_arena as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
