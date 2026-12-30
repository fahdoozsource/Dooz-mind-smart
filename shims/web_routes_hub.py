"""Compat shim — canonical location: zimil.web.web_routes_hub (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import web_routes_hub` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.web_routes_hub`.
"""
import sys as _sys

from zimil.web.web_routes_hub import *  # noqa: F401,F403
from zimil.web.web_routes_hub import annotations, json, urllib, Any, ANALYZER_SELF_UPGRADES, delete_analysis_session, export_starter_brain_bundle, get_progress_timeline, get_user_style_profile, list_analysis_sessions, set_agent_style_link, start_analysis_session, submit_analysis_answer, create_partner_session, delete_partner_session, get_habit_dashboard, join_partner_session, list_interview_fields, list_interview_sessions, list_partner_sessions, render_partner_qr_svg, save_habit_profile, set_partner_raw_consent, start_interview_session, submit_interview_answer, submit_partner_answer, toggle_habit_today, advance_goal_step, create_goal_plan, delete_goal_plan, install_hub_pack, list_goal_plans, list_hub_packs, vote_hub_pack, export_brain_pack, import_brain_pack, add_concept_edge, add_logic_fact, add_logic_rule, analyze_problem_locally, check_rule_contradictions, delete_logic_rule, list_concept_edges, list_logic_knowledge, predict_next_action, record_user_pattern, execute_phone_intent, list_phone_permissions, set_phone_permission, sanitize_output, get_anonymous_analytics, list_shared_entries, merge_remote_starter_entries, pull_remote_starter_bundle, query_shared_brain, record_topic_hit, review_shared_entry, submit_shared_entry, vote_shared_entry, add_favorite, build_daily_brief, check_ats_fit, delete_favorite, list_favorites, run_local_ocr, handle_v250_delete, handle_v250_get, handle_v250_post, handle_hub_get, handle_hub_post, handle_hub_delete  # noqa: F401
from zimil.web import web_routes_hub as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
