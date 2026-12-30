"""Compat shim — canonical location: zimil.web.v260_routes (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import v260_routes` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.v260_routes`.
"""
import sys as _sys

from zimil.web.v260_routes import *  # noqa: F401,F403
from zimil.web.v260_routes import annotations, json, re, time, Any, check_claim_calibration, list_correction_rules, record_correction, build_ad_campaign, list_ad_campaigns, decide_tool_request, get_arena_board, record_arena_outcome, submit_tool_request, get_apk_update_info, build_agent_prompt, generate_smart_build, inspect_builder_tools, request_missing_builder_tools, create_project, get_project_html, list_projects, verify_with_two_models, deep_analyze, build_daily_priorities, search_memory_fts, weekly_digest, build_colab_music_notebook, draft_song, list_music_genres, produce_song, generate_cards_from_knowledge, list_due_study_cards, review_study_card, decide_pending_knowledge, get_source_registry_summary, list_conflicts, list_pending_knowledge, lookup_local_knowledge, verify_and_store_finding, search_all_knowledge, enforce_public_privacy, guard_identity_reply, record_provider_call, execute_multi_cleanup, get_quota_status, preview_multi_cleanup, get_security_events, inspect_message_security, evaluate_reply, choose_provider_plan, explain_termux_error, list_active_termux_errors, log_termux_error, resolve_termux_error, scan_tools_radar, analyze_search_queries, fetch_trends, handle_unified_command, check_wake_intent, handle_v260_get, _sse_packet, handle_v260_post  # noqa: F401
from zimil.web import v260_routes as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
