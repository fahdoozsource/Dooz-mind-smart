# ZiMiL Architecture and Engineering Standards

This document describes the repository's current code boundaries and the rules used when changing it. It is a living map, not a claim that every runtime path or external integration has been exercised.

## Runtime architecture

```text
Browser / Android WebView / Telegram / Termux CLI
                     |
                     v
          web_app.py (HTTP entry point)
                     |
          auth + actor resolution
                     |
          +----------+-----------+
          |                      |
          v                      v
     web routes             chat/runtime state
          |                      |
          +----------+-----------+
                     |
                     v
       zimil/brain + unified_commands
                     |
          +----------+-----------+
          |          |           |
          v          v           v
        memory     providers    tool registry
          |          |           |
          +----------+-----------+
                     |
              response + events
                     |
                     v
              UI / voice / client
```

The diagram is a conceptual overview. Individual features can enter through dedicated route modules, scheduled jobs, Telegram handlers, or Termux scripts.

## Repository boundaries

- `web_app.py`: HTTP server, request/response handling, session/actor resolution, application state, and route dispatch. It is currently a large integration point; split only behind tested interfaces.
- `zimil/brain/`: task understanding, orchestration, agent coordination, planning, verification, and learning loops.
- `zimil/providers/`: model/provider selection, outbound model calls, retries, health and streaming.
- `zimil/memory/`: SQLite-backed conversation and knowledge persistence, retrieval, indexing, and memory branches.
- `zimil/core/`: shared configuration, privacy/security primitives, text utilities, and cross-cutting invariants.
- `zimil/ops/`: authentication, owner controls, backups, monitoring, maintenance, audits, and device operations.
- `zimil/web/`: web and Telegram route/command adapters.
- `zimil/voice/`: speech, wake intent, voice correction, and biometric verification.
- `zimil/knowledge/`: subject-specific learning and coaching features.
- `zimil/studio/`: tool catalog and content/build studios.
- `tools/registry.py`: central tool registration, permission checks, privacy checks, and plugin loading. Duplicate tool names are rejected so a plugin cannot silently shadow a built-in. If argument inspection or output/error scrubbing fails, execution/results fail closed. External Python plugins are off by default; enabling them requires a local owner opt-in, and plugin manifests default to owner-only audience.
- Workspace file edits are staged beside the target, checked before commit (Python AST/duplicate definitions; JavaScript syntax (a JavaScript edit is rejected if Node validation is unavailable)), guarded against concurrent content changes, and atomically replaced while preserving file mode. Invalid code, binary files, oversized files, or failed replacement leave the original untouched.
- `tools/builtin_register.py` + `tools/builtin.py`: built-in tool metadata/handlers. The current test suite asserts 62 built-in registrations; update that assertion and this count together if the registry changes.
- `ui/`: browser UI, styles, service worker, HQ dashboard and shared client scripts.
- `android/`: Android/Capacitor templates and native service integrations.
- `scripts/`: Termux entry points, CLI helpers, backups, self-checks, screenshot tests and maintenance. `encrypted_project_backup.py` streams the project archive through age without persisting a plaintext ZIP; `configure_android_build.py` validates server origins and aligns native API clients.
- `tests/`: unit and integration regression coverage.
- `system_directive.txt`: assistant behavior, owner/privacy boundaries, tool-use policy and operational rules.

## Main request paths

1. **Web chat:** HTTP handler resolves the actor and role, builds a `ToolContext`, then routes the request through the brain/router and memory/provider/tool layers.
2. **Tool execution:** `ToolRegistry.execute` checks tool existence, enabled state, permission tier, audience, owner identity for workspace writes, argument privacy, invokes the handler, then scrubs the result before returning it.
3. **Owner recovery:** owner login password, owner mode, owner phrase, and self-edit password changes/resets are local Termux-only operations. Account recovery uses `scripts/owner_reset_cli.py`; self-edit password recovery uses `dooz rest edit chat` with hidden prompts. Web/email reset endpoints deny owner credential changes. Combined owner password + mode reset is performed in one SQLite transaction across auth, face and voice tables.
4. **Backups:** memory backups and full-project backups are distinct. A streaming age-encrypted full-project backup plus manifest/hash/SQLite restore-test path is implemented but remains disabled until explicit owner opt-in. Legacy plaintext full-project and Google Drive memory uploads are gated off by default.
5. **UI:** browser pages call the HTTP API; static assets are served through the allowlist in `web_app.py`. HQ immersive assets and dashboard styling are separate from the public pages.
6. **Android:** native templates bridge device features to the app; device permission and lifecycle behavior requires Android/device testing, not only Python CI.

## Root-cause repair standard

For every confirmed defect:

1. Capture a redacted failure and identify the exact affected path.
2. Reproduce it with a focused test or a deterministic scenario.
3. Trace the data/control flow to the invariant that was violated.
4. Fix that invariant at the narrowest responsible layer; do not merely suppress the symptom.
5. Add a regression test that fails on the old behavior.
6. Test adjacent callers, roles, platforms and failure modes.
7. Run relevant checks and the full CI suite.
8. Record the root cause, fix, evidence and remaining limitations.

A mitigation is explicitly labelled temporary. No one can promise that a defect will never recur; the engineering goal is to make the known failure reproducible, fixed, and guarded by a regression test.

## Permission and approval boundaries

- Tool contexts default to a non-owner role. Owner-only tools require an explicitly resolved owner role.
- Read-only, workspace-write and CLI-confirmed actions are separate permission tiers. A write permission is not equivalent to owner approval for destructive/external actions.
- Owner credential and owner-mode resets remain Termux-local.
- Code changes authorized for a task are made on an isolated work branch. Do not merge to `main`, publish releases, activate full-project backups, upload backups, overwrite live databases, or send external communications without explicit approval for that action.
- Never expose API keys, passwords, tokens, private keys, or raw environment files in prompts, logs, reports, or tool output.

## Modular change rules

- Keep business logic out of HTTP handlers where a stable service module can own it.
- Keep route adapters thin; validate inputs at boundaries and enforce authorization server-side.
- Avoid circular imports and implicit global mutable state.
- Use typed, narrow interfaces between modules; do not couple unrelated features through shared mega-functions.
- Add tests at the module boundary and at least one integration test for cross-module behavior.
- Treat dynamically imported plugins, reflection, registry entries and runtime configuration as real references when checking for dead code.
- Do not delete code based only on text-search absence.
- Do not weaken or skip tests to make a change green.

## Known audit limitations

Static project review is a heuristic. It cannot prove semantic correctness, dead-code status, external provider availability, SMTP/Telegram/Drive credentials, Android permission behavior, or device-specific UI behavior. Each needs its own focused review and, where possible, a real integration/device test.
