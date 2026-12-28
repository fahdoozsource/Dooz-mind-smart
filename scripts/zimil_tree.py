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
    ("CORE AI & BRAIN", C_CYAN, ["zimil/brain/agent.py", "zimil/brain/agents.py", "zimil/brain/logic_brain.py", "zimil/brain/decision_lab.py", "zimil/memory/knowledge_tools.py", "zimil/memory/sync_reminders.py", "zimil/providers/provider_health.py", "zimil/brain/self_eval.py", "zimil/brain/smart_router.py", "zimil/memory/memory_linker.py", "zimil/memory/memory_fts.py", "zimil/brain/cross_verify.py", "zimil/knowledge/study_coach.py", "zimil/studio/music_studio.py", "zimil/brain/goal_radar.py", "zimil/brain/accuracy_guard.py", "zimil/core/privacy_shield.py", "zimil/ops/security_sentinel.py", "zimil/memory/conversation_memory.py", "zimil/brain/deep_thinker.py", "zimil/memory/offline_vault.py", "zimil/ops/termux_helper.py", "zimil/voice/greeting_engine.py", "zimil/brain/agent_arena.py", "zimil/ops/quota_guard.py", "zimil/web/unified_commands.py", "zimil/voice/wake_intent.py", "zimil/studio/trend_radar.py", "zimil/studio/tools_radar.py", "zimil/studio/ad_studio.py", "zimil/memory/knowledge_autopilot.py", "zimil/studio/builder_studio.py", "zimil/studio/builder_architect.py", "zimil/ops/apk_updater.py", "zimil/studio/v241_toolkit.py", "zimil/memory/router_memory.py", "zimil/core/router_text_utils.py", "zimil/providers/router_providers.py", "zimil/brain/zimil_suite.py", "zimil/knowledge/analyze_me.py", "zimil/knowledge/coaches_hub.py", "zimil/brain/shared_brain.py", "zimil/brain/goal_hub.py", "zimil/ops/phone_actions.py", "zimil/voice/voice_guard.py", "zimil/providers/providers_extra.py", "system_directive.txt"]),
    ("WEB SERVER & UI", C_BLUE, ["web_app.py", "zimil/web/web_routes_hub.py", "zimil/web/v250_routes.py", "zimil/web/v260_routes.py", "zimil/web/telegram_bot.py", "zimil/studio/tool_catalog.py", "zimil/web/rules_guard.py", "zimil/ops/task_state.py", "zimil/brain/think_loop.py", "zimil/web/digest_reports.py", "ui", "tools"]),
    ("SECURITY & CONFIG", C_YELLOW, ["zimil/ops/auth.py", "zimil/voice/owner_biometrics.py", "zimil/ops/backup.py", "zimil/core/privacy_packs.py", "zimil/core/config.py", ".env", ".env.example", ".gitignore", ".dockerignore", "Dockerfile", "requirements.txt", "allowed_external"]),
    ("ANDROID & CI", C_GREEN, ["android", ".github"]),
    ("SCRIPTS & CLI", C_GREEN, ["scripts"]),
    ("CLOUDFLARE & EDGE", C_MAGENTA, ["cloudflare"]),
    ("DATA & MEMORY", C_MAGENTA, ["data"]),
    ("TESTS & QA", C_RED, ["tests"]),
    ("DOCS & NOTES", C_GRAY, ["README.md", "HANDOFF.md", "HANDOFF_PROMPT.md", "DOOZ_WORKFLOW.md", "CONTINUITY.md", "PHOTO_CHAT_PROMPT.md", "docs"]),
    ("COMPAT SHIMS", C_GRAY, ["zimil", "accuracy_guard.py", "ad_studio.py", "agent.py", "agent_arena.py", "agents.py", "analyze_me.py", "apk_updater.py", "auth.py", "backup.py", "book_brain.py", "builder_architect.py", "builder_studio.py", "coaches_hub.py", "config.py", "conversation_memory.py", "cross_verify.py", "decision_lab.py", "deep_thinker.py", "digest_reports.py", "goal_hub.py", "goal_radar.py", "greeting_engine.py", "hunter.py", "knowledge_autopilot.py", "knowledge_tools.py", "logic_brain.py", "memory_fts.py", "memory_linker.py", "music_studio.py", "offline_stt.py", "offline_vault.py", "owner_biometrics.py", "phone_actions.py", "privacy_packs.py", "privacy_shield.py", "provider_health.py", "providers_extra.py", "quota_guard.py", "router_memory.py", "router_providers.py", "router_text_utils.py", "rules_guard.py", "security_sentinel.py", "self_eval.py", "shared_brain.py", "smart_router.py", "study_coach.py", "sync_reminders.py", "task_state.py", "telegram_bot.py", "termux_helper.py", "think_loop.py", "tool_catalog.py", "tools_radar.py", "trend_radar.py", "unified_commands.py", "v241_toolkit.py", "v250_routes.py", "v260_routes.py", "voice_guard.py", "wake_intent.py", "web_routes_hub.py", "zimil_suite.py"]),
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
