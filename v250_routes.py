"""Compat shim — canonical location: zimil.web.v250_routes (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import v250_routes` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.v250_routes`.
"""
import sys as _sys

from zimil.web.v250_routes import *  # noqa: F401,F403
from zimil.web.v250_routes import annotations, Any, add_hypothesis, compute_weighted_matrix, delete_decision_matrix, delete_hypothesis, list_decision_matrices, list_hypotheses_and_calibration, resolve_hypothesis, save_decision_matrix, activate_workspace, add_flashcard, create_workspace, delete_flashcard, digest_text_or_url, list_flashcards, list_workspaces, review_flashcard, voice_to_action_plan, get_provider_health_report, build_due_alerts, create_reminder, export_ics_feed, parse_invoice_due_date, sync_reminders_since, update_reminder, handle_v260_get, handle_v260_post, handle_v250_get, handle_v250_post, handle_v250_delete  # noqa: F401
from zimil.web import v250_routes as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
