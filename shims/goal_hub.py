"""Compat shim — canonical location: zimil.brain.goal_hub (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import goal_hub` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.goal_hub`.
"""
import sys as _sys

from zimil.brain.goal_hub import *  # noqa: F401,F403
from zimil.brain.goal_hub import annotations, contextlib, json, re, sqlite3, time, Path, Any, import_brain_pack, redact_secrets_live, _SENSITIVE_STEP_RE, _PACK_DANGER_RE, CURATED_HUB_PACKS, _ensure_tables, _pick_agent_for_step, _decompose_goal, _row_to_goal, create_goal_plan, list_goal_plans, advance_goal_step, delete_goal_plan, scan_brain_pack_safety, list_hub_packs, vote_hub_pack, install_hub_pack  # noqa: F401
from zimil.brain import goal_hub as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
