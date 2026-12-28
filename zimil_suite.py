"""Compat shim — canonical location: zimil.brain.zimil_suite (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import zimil_suite` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.zimil_suite`.
"""
import sys as _sys

from zimil.brain.zimil_suite import *  # noqa: F401,F403
from zimil.brain.zimil_suite import annotations, contextlib, difflib, json, os, re, shutil, sqlite3, subprocess, threading, time, uuid, Path, Any, config, _SUITE_LOCK, FREE_PROVIDER_GUIDE, get_providers_setup_guide, PRACTICE_PLATFORMS, _call_single_model_text, benchmark_model_quality, _connect, AgentMemoryHub, generate_video_storyboard, get_github_diff_summary, HR_COACHING_TOOLS, TOOL_HELPER_CATALOG, get_missing_tool_helper, run_deep_maintenance, save_playbook, list_playbooks, delete_playbook, export_brain_jsonl, compute_quota_savings, _POS_CUES, _NEG_CUES_PAIR, _SKIP_LOCAL_RE, increment_playbook_use, _polarity, scan_knowledge_graph, list_knowledge_graph, find_local_brain_answer, set_relation_context, save_regression_check, list_regression_checks, run_regression_checks, PLATFORM_CONNECTOR_BLUEPRINTS, get_connector_guide, _DRIFT_TOPIC_RE, check_memory_drift, record_agent_attempt, get_agent_leaderboard, VOICE_PRESET_CATALOG, _chunk_text, index_personal_doc, list_personal_docs, delete_personal_doc, ask_personal_docs, _DEFAULT_ROUTINES, _ensure_default_routines, list_routines, save_routine, delete_routine, run_routine, build_daily_digest_text, send_telegram_digest, run_arena_compare, ZIMIL_TEMPLATES  # noqa: F401
from zimil.brain import zimil_suite as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
