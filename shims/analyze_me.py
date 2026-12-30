"""Compat shim — canonical location: zimil.knowledge.analyze_me (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import analyze_me` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.knowledge.analyze_me`.
"""
import sys as _sys

from zimil.knowledge.analyze_me import *  # noqa: F401,F403
from zimil.knowledge.analyze_me import annotations, contextlib, json, re, sqlite3, time, Path, Any, TRAIT_META, INTERVIEW_QUESTIONS, ZODIAC_VIBES, ANALYZER_SELF_UPGRADES, FOLLOWUP_PROMPTS, _VAGUE_WORDS, DISCLAIMER_AR, _ensure_tables, build_adaptive_followup, estimate_speech_cues, _score_answers, _detect_zodiac, _archetype_from_scores, build_personality_report, _row_to_session, start_analysis_session, submit_analysis_answer, list_analysis_sessions, delete_analysis_session, set_agent_style_link, get_user_style_profile, format_style_directive, get_progress_timeline, export_starter_brain_bundle  # noqa: F401
from zimil.knowledge import analyze_me as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
