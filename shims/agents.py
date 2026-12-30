"""Compat shim — canonical location: zimil.brain.agents (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import agents` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.agents`.
"""
import sys as _sys

from zimil.brain.agents import *  # noqa: F401,F403
from zimil.brain.agents import annotations, os, re, shutil, subprocess, tempfile, Any, AGENT_ROSTER, FIVE_REVIEW_RULE, PUBLIC_VOICE_RULE, OWNER_VOICE_RULE, voice_rule, _AGENT_MAP, _CODE_FENCE_RE, _CODE_WORDS, _SEARCH_WORDS, _MEDIA_WORDS, _BEHAVIOR_WORDS, _HR_WORDS, _AUDIT_WORDS, _BENCH_WORDS, _MEMORY_WORDS, _SEC_WORDS, _LINK_WORDS, _RULES_WORDS, _LAW_WORDS, _BUILDER_WORDS, _MUSIC_WORDS, _AMBIGUOUS_HINTS, get_agent, assign_agents, auto_selftest_code_blocks, score_confidence  # noqa: F401
from zimil.brain import agents as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
