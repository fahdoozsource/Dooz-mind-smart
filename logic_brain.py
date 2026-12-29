"""Compat shim — canonical location: zimil.brain.logic_brain (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import logic_brain` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.logic_brain`.
"""
import sys as _sys

from zimil.brain.logic_brain import *  # noqa: F401,F403
from zimil.brain.logic_brain import annotations, contextlib, re, sqlite3, time, Path, Any, _SEED_RULES, _SEED_FACTS, _SEED_EDGES, _NEG_WORDS, _norm, _polarity, _ensure_tables, check_rule_contradictions, add_logic_rule, add_logic_fact, add_concept_edge, list_concept_edges, trace_concept_chain, record_user_pattern, predict_next_action, list_logic_knowledge, delete_logic_rule, run_forward_chaining, analyze_problem_locally  # noqa: F401
from zimil.brain import logic_brain as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
