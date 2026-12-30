"""Compat shim — canonical location: zimil.brain.decision_lab (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import decision_lab` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.decision_lab`.
"""
import sys as _sys

from zimil.brain.decision_lab import *  # noqa: F401,F403
from zimil.brain.decision_lab import annotations, contextlib, json, sqlite3, time, Path, Any, _conn, _ensure_tables, compute_weighted_matrix, save_decision_matrix, list_decision_matrices, delete_decision_matrix, add_hypothesis, resolve_hypothesis, delete_hypothesis, list_hypotheses_and_calibration  # noqa: F401
from zimil.brain import decision_lab as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
