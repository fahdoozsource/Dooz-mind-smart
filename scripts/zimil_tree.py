#!/usr/bin/env python3
"""Color-coded grouped directory map for ZiMiL inside Termux (zero deps)."""

from __future__ import annotations

import os
from pathlib import Path

# ANSI colors optimized for dark Termux background
RESET = "\033[0m"
BOLD = "\033[1m"
C_CYAN = "\033[1;36m"      # Core AI / Brain
C_BLUE = "\033[1;34m"      # Web & UI
C_GREEN = "\033[1;32m"     # Scripts & Automation
C_YELLOW = "\033[1;33m"    # Security / Config / Env
C_MAGENTA = "\033[1;35m"   # Cloudflare / Edge / Voice
C_RED = "\033[1;31m"       # Tests & QA
C_GRAY = "\033[0;37m"      # Docs & Misc
C_DIM = "\033[2;37m"

GROUPS: list[tuple[str, str, list[str]]] = [
    ("CORE AI & BRAIN", C_CYAN, ["agent.py", "agents.py", "logic_brain.py", "decision_lab.py", "knowledge_tools.py", "sync_reminders.py", "provider_health.py", "self_eval.py", "smart_router.py", "memory_linker.py", "memory_fts.py", "cross_verify.py", "study_coach.py", "music_studio.py", "goal_radar.py", "accuracy_guard.py", "privacy_shield.py", "security_sentinel.py", "conversation_memory.py", "deep_thinker.py", "offline_vault.py", "termux_helper.py", "greeting_engine.py", "agent_arena.py", "quota_guard.py", "unified_commands.py", "wake_intent.py", "trend_radar.py", "tools_radar.py", "ad_studio.py", "knowledge_autopilot.py", "builder_studio.py", "builder_architect.py", "apk_updater.py", "v241_toolkit.py", "router_memory.py", "router_text_utils.py", "router_providers.py", "zimil_suite.py", "analyze_me.py", "coaches_hub.py", "shared_brain.py", "goal_hub.py", "phone_actions.py", "voice_guard.py", "providers_extra.py", "system_directive.txt"]),
    ("WEB SERVER & UI", C_BLUE, ["web_app.py", "web_routes_hub.py", "v250_routes.py", "v260_routes.py", "telegram_bot.py", "tool_catalog.py", "rules_guard.py", "task_state.py", "think_loop.py", "digest_reports.py", "ui", "tools"]),
    ("SECURITY & CONFIG", C_YELLOW, ["auth.py", "owner_biometrics.py", "backup.py", "privacy_packs.py", "config.py", ".env", ".env.example", ".gitignore", ".dockerignore", "Dockerfile", "requirements.txt", "allowed_external"]),
    ("ANDROID & CI", C_GREEN, ["android", ".github"]),
    ("SCRIPTS & CLI", C_GREEN, ["scripts"]),
    ("CLOUDFLARE & EDGE", C_MAGENTA, ["cloudflare"]),
    ("DATA & MEMORY", C_MAGENTA, ["data"]),
    ("TESTS & QA", C_RED, ["tests"]),
    ("DOCS & NOTES", C_GRAY, ["README.md", "HANDOFF.md", "HANDOFF_PROMPT.md", "DOOZ_WORKFLOW.md", "CONTINUITY.md", "docs"]),
]


def _human_size(p: Path) -> str:
    try:
        if p.is_dir():
            return "<dir>"
        sz = p.stat().st_size
        if sz < 1024:
            return f"{sz}B"
        if sz < 1024 * 1024:
            return f"{sz / 1024:.1f}KB"
        return f"{sz / (1024 * 1024):.1f}MB"
    except OSError:
        return "?"


def render_tree(root: Path | None = None) -> str:
    base = (root or Path(__file__).resolve().parent.parent).resolve()
    use_color = os.environ.get("NO_COLOR", "") == ""
    c = (lambda code, s: f"{code}{s}{RESET}") if use_color else (lambda _code, s: s)

    seen: set[str] = set()
    lines = [
        c(BOLD + C_CYAN, f"=== ZIMIL PROJECT MAP: {base} ==="),
        "",
    ]
    for title, col, names in GROUPS:
        present = [n for n in names if (base / n).exists()]
        if not present:
            continue
        lines.append(c(col, f"[{title}]"))
        for n in present:
            seen.add(n)
            p = base / n
            tag = "/" if p.is_dir() else ""
            lines.append(f"  {c(col, n + tag):<34} {c(C_DIM, _human_size(p))}")
        lines.append("")

    extras = sorted(
        p.name for p in base.iterdir()
        if p.name not in seen and p.name not in {".git", "__pycache__", ".pytest_cache", ".venv", ".server.pid", ".arena-reports", ".ruff_cache"}
    )
    if extras:
        lines.append(c(C_GRAY, "[OTHER]"))
        for n in extras:
            p = base / n
            tag = "/" if p.is_dir() else ""
            lines.append(f"  {c(C_GRAY, n + tag):<34} {c(C_DIM, _human_size(p))}")
        lines.append("")

    return "\n".join(lines).rstrip()


if __name__ == "__main__":
    print(render_tree())
