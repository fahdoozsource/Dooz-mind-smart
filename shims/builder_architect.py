"""Compat shim — canonical location: zimil.studio.builder_architect (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import builder_architect` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.builder_architect`.
"""
import sys as _sys

from zimil.studio.builder_architect import *  # noqa: F401,F403
from zimil.studio.builder_architect import annotations, shutil, Path, Any, BUILDER_STACKS, _norm_target, inspect_builder_tools, request_missing_builder_tools, build_agent_prompt, generate_smart_build  # noqa: F401
from zimil.studio import builder_architect as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
