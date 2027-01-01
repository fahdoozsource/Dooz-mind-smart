# Project map and runtime boundaries

This document describes the repository as it exists on the integration-review branch. It is an architectural map, not a claim that every line in every file has already received a manual line-by-line audit.

## 1. Entry points

| Entry point | Responsibility |
|---|---|
| `web_app.py` | HTTP server, static asset allowlist, API routing, authentication/session resolution, app state and background task wiring. |
| `scripts/dooz.sh` | Main Termux command surface: start/stop/restart/status, diagnostics, owner-local operations, memory backup and encrypted project-backup command. |
| `scripts/start.sh`, `stop.sh`, `restart.sh`, `status.sh` | Process lifecycle helpers used by the Termux launcher. |
| `scripts/owner_reset_cli.py` | Local owner password, owner mode and owner phrase reset. Owner reset is not exposed as a public web reset. |
| `scripts/encrypted_project_backup.py` | Full project/data archive creation, age encryption, authenticated staging restore-test, and optional rclone-crypt upload. Creation is opt-in and currently not activated. |
| `scripts/mcp_server.py` | MCP server adapter for exposing selected project tools to compatible clients. |
| `scripts/tg_poll.py`, `scripts/tg_setup.py` | Telegram polling/setup helpers. Webhook and bot handlers live under `zimil/web/`. |
| `android/` | Capacitor/native Android application templates, services, receivers, activities and platform permissions. |
| `ui/index.html` + `ui/app.js` | Main browser application shell and client logic. Other HTML files provide dedicated pages and HQ views. |

## 2. Main request and tool flow

A normal chat request follows this high-level path. Not every request uses every layer; direct API, local command, voice and scheduled paths can enter at different points.

```mermaid
flowchart TD
  A[Browser UI / Android / Telegram / MCP] --> B[web_app.py or integration adapter]
  B --> C[Authentication and actor resolution]
  C --> D[DoozAppState]
  D --> E[Unified command and intent routing]
  E --> F[zimil brain / suite / task router]
  F --> G[Memory and context stores]
  F --> H[ModelRouter and provider plan]
  H --> I[Provider adapters]
  I --> J[ToolRegistry when a tool is requested]
  J --> K[Built-in tool handler or explicitly enabled plugin]
  K --> L[Ops / knowledge / memory / external service]
  L --> M[Result, audit and response formatting]
  M --> A
```

Key boundaries:

- `web_app.py` owns transport, sessions, route authorization and response serialization; it should not become the implementation home for every feature.
- `zimil/web/unified_commands.py` translates natural-language commands into structured intents and dispatches feature modules.
- `zimil/brain/` owns task interpretation, orchestration, reasoning strategies, agent rosters and verification-oriented workflows.
- `zimil/memory/router_memory.py` provides shared memory, chat, runtime configuration and model-routing stores.
- `zimil/providers/` owns provider-specific network calls, failover, streaming and TTS adapters.
- `tools/registry.py` owns tool registration, access checks, privacy handling and execution. Tool implementations are registered from `tools/builtin.py` and `tools/builtin_register.py`.
- Feature implementations belong in their package (`zimil/ops`, `zimil/knowledge`, `zimil/studio`, `zimil/voice`, `zimil/web`) rather than adding more branches to the main HTTP handler.

## 3. Package map

| Path | Responsibility |
|---|---|
| `zimil/brain/` | Agent orchestration, smart routing, task intake, deep thinking, research, study cycles, accuracy checks and shared reasoning. |
| `zimil/core/` | Runtime configuration, privacy firewall/shield, text utilities, style checks and shared primitives. |
| `zimil/knowledge/` | Coaches hub, study coach, book knowledge and user-facing knowledge workflows. |
| `zimil/memory/` | Chat history, conversation memory, SQLite-backed memory, FTS, linking, offline vault, reminders and memory tools. |
| `zimil/ops/` | Authentication, backups, device links, task guards, security scans, maintenance, diagnostics, media/browser/Termux operations and admin workflows. |
| `zimil/providers/` | Provider health and adapters for Gemini, OpenAI-compatible services, Anthropic and supported speech endpoints. |
| `zimil/studio/` | Tool catalog/proposals, builders, music/ad studios, trend radar and creation workflows. |
| `zimil/voice/` | Wake intent, voice guards, biometrics, offline STT, streaming TTS and correction/self-edit gates. |
| `zimil/web/` | HTTP feature routes, Telegram handlers, unified commands, rules guard, digests and voice verification. |
| `tools/` | Tool context/definitions, registry, built-in implementations and registration. External Python plugins are opt-in, not implicitly trusted. |
| `ui/` | Main SPA, HQ, hub, analysis/coaching/legal pages, CSS systems, service worker and bundled visual assets. |
| `android/` | Native bridge, live overlay, wake/bubble/accessibility/share services, boot receiver, manifest and network-security configuration. |
| `cloudflare/` | Optional FAQ edge worker; it is separate from the Python application runtime. |
| `scripts/` | Termux lifecycle, CLI, diagnostics, build helpers, screenshot/audit tools, Telegram/MCP helpers and backup utilities. |
| `tests/` | Unit, regression, security, web, tool, Android wiring, backup and UI checks. |
| `docs/` | Operational, architecture, Android, private-server and encrypted-backup documentation. |

## 4. UI page map

- `ui/index.html`: primary application shell.
- `ui/v250-hub.html` / `ui/v250-hub.js`: hub experience.
- `ui/analyze-me.html`: analysis page.
- `ui/coaches.html`: coaches page.
- `ui/hq.html`: owner headquarters.
- `ui/logic-lab.html`: logic lab.
- `ui/terms.html`: terms/legal page.
- `ui/app.js`, `ui/zimil-v2.js` and page-specific scripts: client behavior.
- `ui/app.css`, `ui/zimil-design-v4.css`, `ui/zimil-aurora-*.css`, `ui/zimil-pages.css`, `ui/hq-dashboard-v4.css`, `ui/hq-immersive.css`: scoped design systems and page styling.
- `ui/sw.js`: service worker/cache behavior.
- `ui/three.module.min.js`: bundled Three.js dependency; its license is in `ui/THREE-LICENSE.txt`.

The design audit and screenshot workflow cover important public pages and HQ at mobile widths. They do not replace manual interaction checks for every control and state.

## 5. Authentication and authority boundaries

- `zimil/ops/auth.py` owns the AuthStore, password hashing, session lifecycle, email verification and owner-local reset operations.
- `scripts/owner_reset_cli.py` is the supported local Termux path for owner password, owner mode and owner phrase resets.
- Web password-reset flows must not become an alternate owner-reset route.
- `web_app.py` resolves actors and applies route-level owner/user/guest checks.
- Remote voice verification requires a real authenticated owner/user session; a remote guest context is insufficient.
- `tools/registry.py` applies tool-level authority and privacy checks. A tool's presence in the catalog is not permission to execute it.
- `zimil/core/privacy_firewall.py` and related privacy modules inspect/scrub outbound data and tool results.
- `system_directive.txt` defines agent rules, root-cause-first repair, verification and approval boundaries.

## 6. Tools, agents, skills and rules

- Agent roles and rosters are defined under `zimil/brain/agents.py` and related brain modules.
- Tool definitions and runtime execution are under `tools/`; registration is intentionally separated from implementation.
- Tool proposals/catalog and trusted-source rules live in `zimil/studio/tool_catalog.py`.
- External Python plugins are loaded only through the registry's explicit plugin-loading path and should be treated as untrusted until reviewed.
- User/business rules are enforced by `zimil/web/rules_guard.py`; task safety is supported by `zimil/ops/task_guard.py`; voice-based self-edit permission is handled by `zimil/voice/selfedit_gate.py`.
- `system_directive.txt` is the top-level behavior/rule document. Changes to it should be versioned and tested against the corresponding runtime enforcement where possible.

## 7. Data and configuration

- `zimil/core/config.py` resolves the project root, data directory, database paths and environment configuration.
- Provider credentials are read from environment configuration; the project `.env` file is not included in the encrypted project archive.
- `platform_keys.json` and credential/key/token directories are excluded from the full-project archive; runtime provider keys must be re-entered from the owner's secure source after recovery.
- The data directory contains application state, memory, chat data and SQLite stores. The encrypted project-backup collector includes the configured data directory while excluding backups, secrets, keys and transient/cache files.
- Auth data, chat/memory data, rules, task state and other feature stores have their own persistence boundaries; do not assume every feature shares one SQLite database.
- The local memory backup and the encrypted full-project backup are separate products. The former is not a full project restore point.

## 8. Backup state and safety

- `scripts/drive_backup.py` is retired; the old plaintext full-project flow cannot be re-enabled by setting its former flag.
- Legacy Drive memory upload/restore and its watcher are disabled by default. Their compatibility flag is intentionally not placed in `.env.example`.
- `scripts/daily_backup_rclone.sh` is a separate memory-only path and refuses to use a non-crypt rclone remote.
- `scripts/encrypted_project_backup.py` uses age encryption and an identity key kept outside the project, plus an optional rclone crypt remote. Creation requires `DOOZ_ENABLE_ENCRYPTED_PROJECT_BACKUP=1`; this flag is blank by default and has not been activated.
- The encrypted restore-test validates archive paths, file hashes, SQLite snapshots and safe permissions in a private temporary staging directory. It does not overwrite the live installation.
- A live in-place restore is intentionally not implemented yet; it needs a separate owner-approved transaction, quiesce/lock, rollback and post-restore health-check workflow.

## 9. Integrations and services

- AI providers: provider adapters in `zimil/providers/`; actual availability depends on local environment credentials and provider status.
- Email: SMTP helper in `web_app.py`; actual delivery cannot be confirmed without runtime SMTP configuration.
- Telegram: bot/webhook code under `zimil/web/` with setup/polling helpers in `scripts/`.
- Google Drive: legacy plaintext backup/restore paths are disabled by default; encrypted project upload is a separate Termux/rclone-crypt operation.
- Android: Capacitor/native services and Android system permissions are defined under `android/`.
- Cloudflare: optional FAQ worker under `cloudflare/`.
- Private deployment: see `docs/TAILSCALE_PRIVATE_SERVER.md`.
- Browser, YouTube, media and device actions are implemented as opt-in or guarded operations under `zimil/ops/` and `zimil/studio/`.

## 10. Commands and operational checks

Use `scripts/dooz.sh` (or the installed `dooz` wrapper) as the main Termux command surface. The exact command set is defined by that script; do not duplicate operational logic in new wrappers.

Important distinctions:

- `dooz start/status/stop/restart`: application lifecycle.
- `dooz check` / self-check commands: diagnostics and health checks.
- `dooz review`: bounded structural repository review; it reports possible dead modules but never deletes them.
- `dooz owner password|phrase|mode|reset`: local owner administration.
- `dooz backup`: memory-only backup path; not a full project backup.
- `dooz backup-encrypted`: prepared full-project encrypted flow; requires explicit opt-in and recovery identity.
- `scripts/design_audit.py`: static UI/design checks.
- `scripts/ui_shot.py`: Playwright screenshot and viewport checks.
- `scripts/zimil_tree.py`: project structure/import inventory helper.
- `scripts/project_review.py` / `dooz review`: bounded structural review for Python syntax, duplicate definitions, secret-shaped strings, legacy traces and possible-dead-module candidates.
- GitHub Actions: CI, UI screenshots and Android APK build validation.

## 11. Change-isolation and root-cause rules

1. Reproduce the defect and capture the failing path before editing.
2. Trace the owning route, module, state store, caller and downstream consumers.
3. Fix the source of the defect; do not merely hide the error, add blind retries, or suppress an exception.
4. Add a regression test that fails on the old behavior and passes on the fix.
5. Run the narrow test first, then related integration tests, then the full CI matrix.
6. Inspect adjacent call sites and API contracts for regressions.
7. Keep feature-specific code in its owning module; keep route handlers thin; keep provider, memory, tools, UI and Android boundaries explicit.
8. Record remaining uncertainty. A green test suite is evidence, not proof that every runtime integration is configured or every possible defect is absent.

## 12. Known verification limits

- This map is not a completed manual line-by-line review of every tracked file.
- CI and UI screenshots validate the tested routes/viewports, not every interactive state on every device.
- Android APK compilation validates the build, not behavior on every OEM/Android version.
- SMTP, Telegram, Drive/rclone, provider credentials and Cloudflare deployment require owner-side runtime configuration to verify end-to-end.
- The encrypted project-backup flow is prepared but not activated; no full project archive has been uploaded.
