# Dooz Mind Smart — Project Map

This map describes the repository at the current integration-review branch. It is a responsibility and data-flow map, not a claim that every line in every tracked file has already received manual review.

## Repository inventory

The branch currently contains 302 tracked files:

| Area | Files | Responsibility |
|---|---:|---|
| `zimil/` | 150 | ZiMiL runtime: brain, memory, providers, operations, web routes, voice and orchestration |
| `tests/` | 59 | Unit, security, regression, integration and UI wiring tests |
| `scripts/` | 29 | Termux CLI, lifecycle, maintenance, backup and build helpers |
| `ui/` | 25 | Browser/HQ interface, assets, styles and service worker |
| `android/` | 14 | Capacitor/Android templates, native services, permissions and overlay |
| `tools/` | 5 | Tool definitions, registry, built-ins and plugin loading |
| `.github/` | 4 | CI, UI screenshots and Android build workflows |
| `docs/` | 5 | Architecture, project map and engineering standards |
| `allowed_external/` | 2 | External-service allowlist and secret-boundary support |
| `cloudflare/` | 1 | Cloudflare deployment/configuration support |
| root files | 8 | Project entry points, dependency/configuration and top-level directives |

## Main runtime paths

### Web and chat request

1. Browser or Android WebView loads the assets under `ui/`.
2. `web_app.py` is the HTTP server entry point. It handles sessions, authentication, static assets and API routing.
3. Specialized endpoints are delegated to modules under `zimil/web/` (including `v260_routes.py` and `unified_commands.py`).
4. Chat/orchestration enters the brain layer under `zimil/brain/`.
5. The model router in `zimil/memory/router_memory.py` selects a provider/model, applies configured fallback and cache behavior, and returns a normalized response.
6. Provider-specific request handling is under `zimil/providers/`.
7. Tool calls go through `tools/registry.py`; the registry checks audience, permission, owner context, arguments and privacy boundaries before a built-in or approved plugin handler runs.
8. Results return through the orchestration layer to the web client.

### Authentication and session lifecycle

- `POST /api/auth/login` is handled by `web_app.py`, which delegates account/password verification and session creation to `AuthStore` in `zimil/ops/auth.py`.
- Passwords use PBKDF2-HMAC-SHA256 with a per-password random salt; raw passwords are not stored.
- A successful login creates a random session token. SQLite stores only its SHA-256 digest and expiry; the raw token is returned in the HttpOnly `dooz_session` cookie.
- User sessions last up to 30 days; owner sessions last 6 hours. Logout and password reset revoke database-backed sessions.
- Email verification/reset codes are short-lived and attempt-limited. Email reset is for ordinary users only; owner recovery remains local to Termux.
- Login lockout state is stored in SQLite and updated under an immediate write transaction to avoid cross-process lost updates.
- The legacy `DOOZ_ACCESS_TOKEN` / `dooz_token` compatibility path still exists and is not a database-backed expiring session; rotate its environment secret and plan its eventual retirement.

### Termux and owner operations

- `scripts/dooz.sh` is the operator command surface for starting/stopping, status, updates, owner recovery, maintenance and `dooz review` structural auditing.
- `scripts/owner_reset_cli.py` performs owner login-password, recognition phrase and owner-mode recovery locally. It requires the server to be stopped, interactive Termux input and explicit confirmation.
- `zimil/ops/selfedit_unlock.py` protects text-based self-editing. Its password can only be created/changed/reset locally with `dooz stop` followed by `dooz rest edit chat`; hidden input is required, all prior unlocks and queued edits are invalidated, and web/email reset endpoints deny the operation.
- Regular user account verification/reset may use SMTP; owner credentials never use that path.

### Android

- The Android project is assembled from templates in `android/` by the APK workflow.
- The Capacitor WebView hosts the same `ui/` frontend.
- Native bridge, wake service, boot receiver and live overlay are separate Android components.
- Boot/unlock broadcasts record a resume hint; microphone foreground-service startup remains a user-initiated action subject to Android permissions and platform restrictions.

## Security and data boundaries

- Owner login password, owner mode, owner recognition phrase and self-edit password are Termux-local operations; there is no owner web/email reset.
- The owner-only `project_review` tool and `dooz review` CLI run a bounded read-only structural audit; they do not delete or rewrite project files.
- Tool write operations require an owner context and explicit write permission. CLI-confirmed and external/destructive operations remain separate permission tiers.
- Duplicate tool names are rejected; a plugin cannot silently shadow a built-in.
- External Python plugins require both explicit enablement and a per-file SHA-256 allowlist in `DOOZ_PLUGIN_TRUSTED_SHA256`; unapproved or modified bytes are blocked before execution.
- Forwarded Cloudflare client-IP/protocol headers are trusted only when the TCP peer matches `ZIMIL_TRUSTED_PROXY_CIDRS`; the default is to trust no forwarded proxy headers.
- If privacy inspection or error scrubbing fails, tool execution/results fail closed rather than exposing raw secret-bearing text.
- Workspace edits are staged, checked, compared against the original content and atomically replaced. Invalid Python/JavaScript, binary or oversized files and failed replacements leave the original untouched.
- The old unencrypted full-project backup path is retired/blocked. The encrypted age-based project backup is prepared but disabled unless the owner explicitly opts in; creation requires the server to be stopped, and no upload or activation is performed by this branch work.
- Encrypted backup policy excludes `.env`, provider/platform key material, credential files, logs, caches and prior backups. The archive includes a manifest and integrity checks and has a staging restore-test path.

## External integrations

The codebase has boundaries for AI model providers, SMTP (regular-user email only), Telegram, GitHub, Cloudflare, Google Drive/rclone and Android native services. Runtime credentials are expected from local environment/secret storage, not committed source. Live availability of external accounts and SMTP cannot be inferred from repository code alone.

## Quality gates

The GitHub CI workflow checks Python compilation, Ruff, version consistency, shell syntax, JavaScript syntax/runtime smoke, module-tree mapping, bounded structural project review, design regressions, encrypted-backup round-trip tests and the unit suite; it also builds the Docker image and checks that the app imports/starts. The UI workflow captures public pages and owner HQ at mobile widths. The Android build workflow is separate, reusable by the integration wrapper, and reports its own Gradle build result.

## Root-cause repair standard

For every defect: reproduce it, trace the complete call/data path, identify the originating invariant or state transition, fix that source rather than masking the symptom, add a regression test, update the relevant documentation, and rerun the narrow test plus the full CI gates. A green test suite is evidence for covered behavior, not proof that every possible runtime or external-service failure is impossible.

## Review limitations

This map is a navigation aid. It does not certify that all 302 files have been manually read line-by-line, that every external integration is configured, or that all dead code has been conclusively identified. Those require staged module-by-module review and, for live integrations, owner-provided test environments without sharing secrets.
