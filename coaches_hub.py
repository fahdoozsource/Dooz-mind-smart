"""Compat shim — canonical location: zimil.knowledge.coaches_hub (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import coaches_hub` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.knowledge.coaches_hub`.
"""
import sys as _sys

from zimil.knowledge.coaches_hub import *  # noqa: F401,F403
from zimil.knowledge.coaches_hub import annotations, contextlib, json, secrets, sqlite3, time, Path, Any, INTERVIEW_QUESTIONS, TRAIT_META, _score_answers, estimate_speech_cues, PARTNER_DISCLAIMER, INTERVIEW_FIELDS, list_interview_fields, _questions_for_interview, DEFAULT_HABITS, ROUTINES_BY_CHRONOTYPE, _ensure_tables, _gen_code, _build_partner_report, _serialize_partner, create_partner_session, join_partner_session, submit_partner_answer, set_partner_raw_consent, list_partner_sessions, delete_partner_session, _rephrase_feedback, build_cv_and_cover_letter, _serialize_interview, start_interview_session, submit_interview_answer, list_interview_sessions, delete_interview_session, render_partner_qr_svg, _day_keys_last_7, save_habit_profile, toggle_habit_today, get_habit_dashboard  # noqa: F401
from zimil.knowledge import coaches_hub as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
