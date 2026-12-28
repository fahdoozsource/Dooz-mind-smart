# ZiMiL structure (Record 32h — Phase-3 restructure)

The codebase is grouped by domain under the `zimil/` package. Each file's
canonical home is listed below; a thin **compat shim** with the old name
stays at the repo root, so `import router_memory`, the test suite, scripts,
and the phone launcher keep working unchanged. New code should import the
canonical `zimil.*` path (internal imports already do).

| Package | Holds | Examples (old root name → canonical) |
|---|---|---|
| `zimil/core/` | config, shared text utils, privacy | `config.py`, `router_text_utils.py`, `privacy_shield.py`, `privacy_packs.py` |
| `zimil/memory/` | memory store, FTS, conversation, sync | `router_memory.py`, `memory_fts.py`, `sync_reminders.py`, `knowledge_autopilot.py` |
| `zimil/brain/` | thinking, agents, routing of thought | `shared_brain.py`, `smart_router.py`, `think_loop.py`, `agent.py`, `agents.py` |
| `zimil/providers/` | model providers & health | `router_providers.py`, `providers_extra.py`, `provider_health.py` |
| `zimil/voice/` | voice print, wake, offline STT | `voice_guard.py`, `wake_intent.py`, `offline_stt.py`, `greeting_engine.py` |
| `zimil/knowledge/` | BookBrain and learning content | `book_brain.py`, `study_coach.py`, `coaches_hub.py`, `analyze_me.py` |
| `zimil/studio/` | generators & radars | `ad_studio.py`, `music_studio.py`, `builder_studio.py`, `tools_radar.py` |
| `zimil/ops/` | tasks, security, device ops, hunter | `task_state.py`, `auth.py`, `quota_guard.py`, `hunter.py`, `backup.py` |
| `zimil/web/` | web routes, commands, bot, rules, digest | `telegram_bot.py`, `unified_commands.py`, `rules_guard.py`, `digest_reports.py`, `v250_routes.py` |

Entry points that intentionally stay at the repo root:

- `web_app.py` — the HTTP server (`python3 web_app.py`, used by Termux scripts).
- `tools/` — tool registry package (`tools/builtin.py`, `tools/registry.py`).
- `scripts/` — operator scripts (`dooz.sh`, `bump_version.py`, `tg_poll.py`, …).
- `android/` — APK templates; `ui/` — web frontend; `tests/` — test suite.

Notes for editors:

- Shims re-export the canonical module and alias `sys.modules[old]` to it, so
  `mock.patch("telegram_bot.…")` style tests keep patching the real module.
- `config.BASE_DIR` resolves to the repo root from `zimil/core/`
  (`parents[2]`); keep that in mind when adding path helpers.
- To move a file later: `git mv` it into its package, regenerate its shim
  (explicit name list), and rewrite internal imports — the suite verifies.
