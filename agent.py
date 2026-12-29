"""Compat shim — canonical location: zimil.brain.agent (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import agent` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.brain.agent`.
"""
import sys as _sys

from zimil.brain.agent import *  # noqa: F401,F403
from zimil.brain.agent import annotations, re, shlex, subprocess, sys, config, ChatStore, MemoryStore, ModelRouter, RuntimeConfigStore, ToolContext, build_default_registry, _DANGEROUS_PATTERNS, is_dangerous_command, _INJECTION_CHARS, has_injection_chars, run_guarded_cmd, main  # noqa: F401
from zimil.brain import agent as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical

if __name__ == "__main__":
    raise SystemExit(_canonical.main())
