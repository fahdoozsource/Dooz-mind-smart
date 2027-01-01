#!/usr/bin/env bash
set -euo pipefail

# Resolve repository directory safely even when invoked through a symlink (canonical folder: ~/zimil).
SOURCE_PATH="${BASH_SOURCE[0]}"
while [ -L "$SOURCE_PATH" ]; do
  LINK_DIR="$(cd -P "$(dirname "$SOURCE_PATH")" && pwd)"
  SOURCE_PATH="$(readlink "$SOURCE_PATH")"
  [[ "$SOURCE_PATH" != /* ]] && SOURCE_PATH="$LINK_DIR/$SOURCE_PATH"
done
REPO_DIR="${DOOZ_HOME:-$(cd -P "$(dirname "$SOURCE_PATH")/.." && pwd)}"
if [ ! -f "$REPO_DIR/web_app.py" ] && [ -f "$HOME/zimil/web_app.py" ]; then
  REPO_DIR="$HOME/zimil"
fi
cd "$REPO_DIR"

CMD="${1:-start}"
HOST="${DOOZ_HOST:-127.0.0.1}"
PORT="${DOOZ_PORT:-8080}"
URL="http://${HOST}:${PORT}/"

auto_update() {
  if [ "${DOOZ_NO_PULL:-0}" = "1" ]; then
    return 0
  fi
  if ! command -v git >/dev/null 2>&1 || [ ! -d .git ]; then
    return 0
  fi
  local branch
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  if [ -z "$branch" ] || [ "$branch" = "HEAD" ]; then
    return 0
  fi
  if [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null || true)" ]; then
    echo "[INFO] Local changes detected - skipping auto-pull to keep them safe."
    return 0
  fi
  echo "[SYNC] Checking GitHub updates for branch: ${branch} ..."
  local before after pull_err
  before="$(git rev-parse HEAD 2>/dev/null || true)"
  # Record 40 FAST UPDATE (owner strict rule): update + restart must be quick.
  # Hard timeouts so a dead/slow network can never hang the update for minutes:
  # git aborts when slower than ~1.5KB/s for 6s, and `timeout` caps the pull.
  export GIT_HTTP_LOW_SPEED_LIMIT=1500 GIT_HTTP_LOW_SPEED_TIME=6
  local pull_cmd=(git pull -q --ff-only origin "$branch")
  if command -v timeout >/dev/null 2>&1; then
    pull_cmd=(timeout 30 git pull -q --ff-only origin "$branch")
  fi
  if pull_err="$("${pull_cmd[@]}" 2>&1)"; then
    after="$(git rev-parse HEAD 2>/dev/null || true)"
    if [ -n "$before" ] && [ "$before" != "$after" ]; then
      echo "[OK] Updated from GitHub (${after:0:7})."
      chmod +x scripts/*.sh scripts/*.py 2>/dev/null || true
      bash scripts/stop.sh >/dev/null 2>&1 || true
    else
      echo "[OK] Already up to date (${after:0:7})."
    fi
  else
    echo "[WARN] GitHub pull skipped (network slow/unreachable — update continued locally, nothing hung)"
    echo "[INFO] Starting with local version; retry 'dooz update' when the network is back."
  fi
  if [ -f web_app.py ]; then
    local ver
    ver="$(python3 -c 'from zimil.core import config as config; print(config.APP_VERSION)' 2>/dev/null || true)"
    [ -n "$ver" ] && printf "\033[38;5;74m[VER] Local ZiMiL: v%s\033[0m  \033[38;5;160m▬\033[37m▬\033[38;5;234m▬\033[0m\n" "$ver"
  fi
}

open_browser_hint() {
  echo "[URL] Arabic RTL Web Panel: ${URL}"
  if command -v termux-open-url >/dev/null 2>&1; then
    echo "[TIP] Run 'dooz panel' to open the crisp Arabic RTL UI in your browser."
    if [ "${DOOZ_OPEN_BROWSER:-0}" = "1" ]; then
      termux-open-url "$URL" || true
    fi
  fi
}

case "$CMD" in
  start)
    auto_update
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  panel|open)
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    if command -v termux-open-url >/dev/null 2>&1; then
      termux-open-url "$URL" || true
      echo "[OK] Opened Arabic RTL panel in browser: ${URL}"
    else
      echo "[URL] Open in browser: ${URL}"
    fi
    ;;
  no-pull)
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    open_browser_hint
    ;;
  restart)
    auto_update
    bash scripts/stop.sh
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    if [ -f .env ] && grep -qE '^TELEGRAM_BOT_TOKEN=.+' .env && ! grep -qE '^PUBLIC_BASE_URL=https://' .env; then
      if [ -f data/tg_poll.pid ]; then kill "$(cat data/tg_poll.pid)" 2>/dev/null || true; rm -f data/tg_poll.pid; fi
      nohup python3 scripts/tg_poll.py >> data/tg_poll.log 2>&1 < /dev/null &
      echo $! > data/tg_poll.pid
      echo "[OK] Background tg-poll auto-restarted (terminal stays FREE)."
    fi
    open_browser_hint
    ;;
  update)
    shift || true
    DOOZ_NO_PULL=0 auto_update
    if [ "${1:-}" = "full" ] || [ "${1:-}" = "--full" ]; then
      python3 -m unittest discover -s tests -q
    else
      echo "[FAST] Running quick syntax check (use 'dooz test' or 'dooz update full' for all tests)..."
      python3 -m compileall -q web_app.py zimil tools && bash -n scripts/*.sh
      echo "[OK] Quick check passed."
      echo "[CHK] Running ZiMiL self-check (dooz check) after update..."
      python3 scripts/selfcheck.py || true
    fi
    bash scripts/stop.sh
    DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    if [ -f .env ] && grep -qE '^TELEGRAM_BOT_TOKEN=.+' .env && ! grep -qE '^PUBLIC_BASE_URL=https://' .env; then
      if [ -f data/tg_poll.pid ]; then kill "$(cat data/tg_poll.pid)" 2>/dev/null || true; rm -f data/tg_poll.pid; fi
      nohup python3 scripts/tg_poll.py >> data/tg_poll.log 2>&1 < /dev/null &
      echo $! > data/tg_poll.pid
      echo "[OK] Background tg-poll auto-synced & running (terminal stays FREE)."
    fi
    echo "[INFO] Full-project backup remains disabled until the owner enables the encrypted flow and completes a restore test."
    open_browser_hint
    ;;
  test)
    python3 -W default -m unittest discover -s tests -q
    ;;
  stop)
    touch data/.stopped
    pkill -f '[z]imil_watchdog.sh' 2>/dev/null || true
    pkill -f '[c]loudflared tunnel' 2>/dev/null || true
    if [ -f data/tg_poll.pid ]; then
      kill "$(cat data/tg_poll.pid)" 2>/dev/null || true
      rm -f data/tg_poll.pid
    fi
    termux-wake-unlock 2>/dev/null || true
    bash scripts/stop.sh
    echo "[OK] Stopped Zimil server, tg-poll, cloudflared tunnel, watchdog & released wake-lock."
    ;;
  rest)
    if [ "${2:-}" = "edit" ] && [ "${3:-}" = "chat" ]; then
      python3 -m zimil.ops.selfedit_unlock
    else
      echo "[ERR] For owner recovery use: dooz owner password | phrase | mode | reset"
      echo "[TIP] For text self-edit password use: dooz stop, then dooz rest edit chat (hidden Termux prompt)"
      exit 1
    fi
    ;;
  reset)
    python3 scripts/owner_reset_cli.py reset
    ;;
  owner)
    shift || true
    python3 scripts/owner_reset_cli.py "$@"
    ;;
  eco)
    mkdir -p data
    touch data/.eco_mode
    pkill -f '[c]loudflared tunnel' 2>/dev/null || true
    termux-wake-unlock 2>/dev/null || true
    echo "[ECO] Tunnel stopped & wake-lock released to save battery. Local Zimil stays ready at http://127.0.0.1:${PORT}/"
    echo "[TIP] Run 'dooz turbo' whenever you want public cloudflared access back."
    ;;
  turbo)
    mkdir -p data
    rm -f data/.eco_mode data/.stopped
    termux-wake-lock 2>/dev/null || true
    if ! pgrep -f '[p]ython3 web_app.py' >/dev/null 2>&1; then
      DOOZ_HOST="$HOST" DOOZ_PORT="$PORT" bash scripts/start.sh
    fi
    if [ -f .env ] && grep -qE '^PUBLIC_BASE_URL=https://' .env; then
      echo "[TURBO] Named Tunnel mode active (PUBLIC_BASE_URL set — skipping quick trycloudflare tunnel)."
    elif command -v cloudflared >/dev/null 2>&1; then
      if ! pgrep -f '[c]loudflared tunnel' >/dev/null 2>&1; then
        : > data/tunnel.log
        nohup cloudflared tunnel --retries 999 --url "http://127.0.0.1:${PORT}" > data/tunnel.log 2>&1 &
        for _i in 1 2 3 4 5 6 7 8; do
          sleep 2
          NEW_URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' data/tunnel.log | tail -n 1 || true)"
          [ -n "$NEW_URL" ] && break
        done
      fi
      LIVE_URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' data/tunnel.log | tail -n 1 || true)"
      [ -n "$LIVE_URL" ] && echo "[TUNNEL] Live URL: ${LIVE_URL}" || echo "[WARN] Tunnel URL still starting — check data/tunnel.log"
    fi
    echo "[TURBO] Full auto-reconnect mode active."
    ;;
  status)
    bash scripts/status.sh
    ;;
  logs)
    tail -n 50 -f data/server.log
    ;;
  cli)
    python3 agent.py
    ;;
  ask)
    shift || true
    python3 scripts/dooz_ask.py "$@"
    ;;
  safe-pip)
    shift || true
    bash scripts/safe_install.sh "$@"
    ;;
  ls|map)
    python3 scripts/zimil_tree.py
    ;;
  key|keys|env)
    shift || true
    python3 scripts/dooz_key.py "$@"
    ;;
  mcp)
    python3 scripts/mcp_server.py
    ;;
  backup)
    bash scripts/daily_backup_rclone.sh
    ;;
  backup-encrypted)
    shift || true
    python3 scripts/encrypted_project_backup.py "$@"
    ;;
  widget-install)
    mkdir -p "$HOME/.shortcuts"
    chmod +x scripts/termux_voice_shortcut.sh
    cp scripts/termux_voice_shortcut.sh "$HOME/.shortcuts/Zimil_Voice"
    chmod +x "$HOME/.shortcuts/Zimil_Voice"
    echo "[OK] Installed Termux:Widget shortcut: ~/.shortcuts/Zimil_Voice"
    ;;
  boot-install)
    chmod +x scripts/termux_boot_install.sh
    bash scripts/termux_boot_install.sh
    ;;
  tg-hook)
    shift || true
    python3 scripts/tg_setup.py "$@"
    ;;
  tg-link)
    python3 scripts/tg_setup.py --link-only
    ;;
  logo)
    if [ -d /sdcard/Download ]; then
      cp -f "$REPO_DIR/ui/icon-512.png" /sdcard/Download/ZiMiL-logo.png 2>/dev/null && \
      echo "[OK] Saved ZiMiL logo straight to Downloads/Gallery: /sdcard/Download/ZiMiL-logo.png" || \
      echo "[TIP] Run 'termux-setup-storage' once, then run 'zimil logo' again."
    else
      echo "[TIP] Run 'termux-setup-storage' once, then run 'zimil logo' again."
    fi
    echo "[DIRECT URL] https://raw.githubusercontent.com/fahdoozsource/Dooz-mind-smart/main/ui/icon-512.png"
    ;;
  arena)
    python3 -c "import zimil.core.config as config, json; from zimil.brain.agent_arena import get_arena_board; d=get_arena_board(config.DB_PATH); print('\n'.join(f\"{b['rank_icon']} {b['name']}: {b['points']} ({b['rank']})\" + (' [مراقبة]' if b['probation'] else '') for b in d['board']))"
    ;;
  clean)
    if [ "${2:-}" = "yes" ] || [ "${2:-}" = "confirm" ]; then
      python3 -c "import zimil.core.config as config; from zimil.ops.quota_guard import execute_multi_cleanup; print(execute_multi_cleanup(config.DB_PATH, summary_notes='تنظيف عبر dooz/zimil clean'))"
    else
      python3 -c "import zimil.core.config as config; from zimil.ops.quota_guard import preview_multi_cleanup; print(preview_multi_cleanup(config.DB_PATH)['message']); print('للتنفيذ: dooz clean yes  (أو zimil clean yes)')"
    fi
    ;;
  trends)
    GEO_ARG="${2:-EG}"
    MODE_ARG="${3:-daily}"
    if [ "$GEO_ARG" = "tech" ] || [ "$GEO_ARG" = "hn" ]; then MODE_ARG="tech"; GEO_ARG="US"; fi
    python3 -c "import sys; from zimil.studio.trend_radar import fetch_trends; r=fetch_trends(geo=sys.argv[1], mode=sys.argv[2], limit=10); print(f'[{r[\"source_status\"]}] {r[\"geo\"]} ({r[\"mode\"]}) - {r[\"owner_agent\"]}'); print('\n'.join(f'{i}. {t[\"title\"]} ({t[\"traffic\"]}) [{t[\"intent\"]}]' for i,t in enumerate(r['trends'],1)) or r['note'])" "$GEO_ARG" "$MODE_ARG"
    ;;
  wake)
    shift || true
    python3 -c "import sys, config, json; from zimil.voice.wake_intent import check_wake_intent; print(json.dumps(check_wake_intent(' '.join(sys.argv[1:]), db_path=config.DB_PATH), ensure_ascii=False, indent=2))" "$@"
    ;;
  tools)
    python3 -c "from zimil.studio.tools_radar import scan_tools_radar; r=scan_tools_radar(); print(f'Installed: {r[\"installed_count\"]} | Missing: {r[\"missing_count\"]} | APK planned: {r[\"apk_planned_count\"]}'); print('\n'.join(f'[{t[\"status\"]}] {t[\"name\"]} ({t[\"source\"]}) -> {t[\"install_cmd\"]}' for t in r['tools'])); print('\nCombined install (owner approval required):\n' + r['combined_install_cmd'])"
    ;;
  ads)
    shift || true
    python3 -c "import sys, config, json; from zimil.studio.ad_studio import build_ad_campaign; p=build_ad_campaign(' '.join(sys.argv[1:]) or 'مشروعك', db_path=config.DB_PATH); print(p['hooks'][0] + '\n\n' + p['short_copy'] + '\n\n[Policy] ' + p['compliance']['note'])" "$@"
    ;;
  know)
    shift || true
    python3 -c "import sys, config, json; from zimil.memory.knowledge_autopilot import lookup_local_knowledge; print(json.dumps(lookup_local_knowledge(config.DB_PATH, ' '.join(sys.argv[1:])), ensure_ascii=False, indent=2))" "$@"
    ;;
  security)
    python3 -c "import zimil.core.config as config, json; from zimil.ops.security_sentinel import get_security_events; print(json.dumps(get_security_events(config.DB_PATH, 15), ensure_ascii=False, indent=2))"
    ;;
  build)
    B_KIND="${2:-website}"
    shift 2 2>/dev/null || shift || true
    B_TITLE="${*:-مشروعي الجديد}"
    python3 -c "import sys, config; from zimil.studio.builder_studio import create_project; p=create_project(config.DB_PATH, kind=sys.argv[1], title=sys.argv[2]); print(f'[OK] {p[\"kind_label\"]}: {p[\"title\"]} -> http://127.0.0.1:8080{p[\"download_url\"]}')" "$B_KIND" "$B_TITLE"
    ;;
  architect)
    A_TGT="${2:-website}"
    shift 2 2>/dev/null || shift || true
    python3 -c "import sys, config, json; from zimil.studio.builder_architect import build_agent_prompt; print(json.dumps(build_agent_prompt(' '.join(sys.argv[2:]), target=sys.argv[1]), ensure_ascii=False, indent=2))" "$A_TGT" "$@"
    ;;
  apk)
    python3 -c "from zimil.ops.apk_updater import get_apk_update_info; i=get_apk_update_info(allow_network=True); print(f'ZiMiL APK v{i[\"latest_version\"]} -> {i[\"download_url\"]}\nBackup build: {i[\"actions_build_url\"]}')"
    ;;
  err)
    shift || true
    python3 -c "import sys, config; from zimil.ops.termux_helper import log_termux_error; r=log_termux_error(config.DB_PATH, 'manual', ' '.join(sys.argv[1:])); print(f'[LOGGED #{r[\"id\"]}] {r[\"importance_label\"]}\nFix: {r[\"fix_cmd\"]}')" "$@"
    ;;
  errors)
    python3 -c "import zimil.core.config as config; from zimil.ops.termux_helper import list_active_termux_errors; es=list_active_termux_errors(config.DB_PATH); print('\n'.join(f'#{e[\"id\"]} [{e[\"importance_score\"]}%] {e[\"where\"]} | Fix: {e[\"fix_cmd\"]}' for e in es) or '[OK] Zero open Termux errors!')"
    ;;
  think)
    shift || true
    python3 -c "import sys, config, json; from zimil.brain.deep_thinker import deep_analyze; r=deep_analyze(' '.join(sys.argv[1:]), db_path=config.DB_PATH); print(f'Confidence: {int(r[\"confidence\"]*100)}% | API saved: {r[\"api_saved\"]}'); print('\n'.join('- ' + x for x in r['sub_questions'] + r['risks_and_checks']))" "$@"
    ;;
  testpublic)
    shift || true
    python3 -c "import sys, config; from zimil.core.privacy_shield import guard_identity_reply; print(guard_identity_reply(' '.join(sys.argv[1:]) or 'انت شغال ازاي', 'preview_stranger', config.DB_PATH, is_owner=False) or '(normal non-probe query)')" "$@"
    ;;
  digest)
    python3 -c "import zimil.core.config as config; from zimil.memory.memory_fts import weekly_digest; d=weekly_digest(config.DB_PATH, vault_path=config.DB_PATH.parent/'learning_vault.jsonl'); print(f'[OK] Engine: {d[\"engine\"]} | Indexed: {d[\"total_indexed\"]}')"
    ;;
  study)
    python3 -c "import zimil.core.config as config; from zimil.knowledge.study_coach import generate_cards_from_knowledge, list_due_study_cards; g=generate_cards_from_knowledge(config.DB_PATH); print(f'[OK] New cards: {g[\"created\"]} | Total due: {len(list_due_study_cards(config.DB_PATH))}')"
    ;;
  music)
    shift || true
    python3 -c "import sys, config; from zimil.studio.music_studio import draft_song; d=draft_song(config.DB_PATH, ' '.join(sys.argv[1:]) or 'night travel', genre='romantic'); print(f'[OK] Draft: {d[\"id\"]} | {d[\"bpm\"]} BPM | {d[\"scale\"]}'); print(d['lyrics'])" "$@"
    ;;
  goals)
    python3 -c "import zimil.core.config as config; from zimil.brain.goal_radar import build_daily_priorities; g=build_daily_priorities(config.DB_PATH); print('\n'.join(f'- [{p[\"kind\"]}] {p[\"title\"]}' for p in g['priorities']))"
    ;;
  rules)
    python3 -c "import zimil.core.config as config; from zimil.brain.accuracy_guard import list_correction_rules; rs=list_correction_rules(config.DB_PATH); print('\n'.join(f'- [{r[\"topic\"]}] {r[\"right_rule\"]}' for r in rs) or 'No saved correction rules yet.')"
    ;;
  theme)
    python3 -c "import zimil.core.config as config; t=config.BRAND_THEME; print('ZiMiL brand theme:'); [print(f'  {k} = {v}') for k,v in t.items()]"
    ;;
  tg-poll)
    sub="${2:-start}"
    PID_POLL="$REPO_DIR/data/tg_poll.pid"
    LOG_POLL="$REPO_DIR/data/tg_poll.log"
    mkdir -p "$REPO_DIR/data"
    if [ "$sub" = "stop" ]; then
      if [ -f "$PID_POLL" ]; then
        kill "$(cat "$PID_POLL")" 2>/dev/null || true
        rm -f "$PID_POLL"
        echo "[OK] Stopped background tg-poll."
      else
        echo "[INFO] tg-poll is not running."
      fi
    elif [ "$sub" = "status" ]; then
      if [ -f "$PID_POLL" ] && kill -0 "$(cat "$PID_POLL")" 2>/dev/null; then
        echo "[OK] tg-poll running in background (PID: $(cat "$PID_POLL")). Log: data/tg_poll.log"
      else
        echo "[OFF] tg-poll is not running. Start with: dooz tg-poll"
      fi
    elif [ "$sub" = "fg" ]; then
      python3 scripts/tg_poll.py
    else
      if [ -f "$PID_POLL" ] && kill -0 "$(cat "$PID_POLL")" 2>/dev/null; then
        echo "[OK] tg-poll already running in background (PID: $(cat "$PID_POLL")). Terminal is FREE!"
      else
        nohup python3 scripts/tg_poll.py >> "$LOG_POLL" 2>&1 < /dev/null &
        echo $! > "$PID_POLL"
        sleep 1
        echo "[OK] Telegram bot running in BACKGROUND (PID: $(cat "$PID_POLL")) — your Termux terminal is FREE!"
        echo "[LOG] View logs anytime: tail -n 20 data/tg_poll.log   |   Stop: dooz tg-poll stop"
      fi
    fi
    ;;
  backup-drive)
    echo "[ERR] Legacy plaintext full-project backup is retired. Use: dooz backup-encrypted --create"
    exit 2
    ;;
  help|-h|--help)
    cat << 'EOF'
dooz commands (Termux clean English output - use 'dooz panel' for full Arabic RTL UI):
  dooz              Auto-update from GitHub and start server on http://127.0.0.1:8080/
  dooz panel        Start server and open the Arabic RTL web panel in Android browser
  dooz map          Show color-coded grouped map of Zimil project files
  dooz key          Quick safe .env key manager (set/gen/list/check - hidden input)
  dooz owner password  Reset owner login password locally (hidden input; old sessions revoked)
  dooz owner mode      Reset owner phrase/face/voice/device binding, keep account and password
  dooz owner phrase    Set/change owner recognition phrase locally (hidden input)
  dooz owner reset     Reset owner password + mode, keep owner account and all user data
  dooz mcp          Run Zimil stdio MCP server (for VS Code / Cursor)
  dooz backup       Run local memory snapshot (rclone upload only through a crypt remote)
  dooz widget-install  Install 1-tap Termux:Widget voice shortcut (~/.shortcuts/Zimil_Voice)
  dooz boot-install    Install Termux:Boot auto-start script (~/.termux/boot/start_zimil.sh)
  dooz tg-hook [URL]   Link Telegram Bot webhook (text + voice + commands) & print t.me link
  dooz tg-poll         Run Telegram bot in BACKGROUND (terminal stays FREE, no tunnel!)
  dooz rules           Show accuracy-guard correction rules (read-only)
  dooz tg-poll status  Check/stop background Telegram bot (or: tg-poll stop | tg-poll fg)
  dooz tg-link         Show clear Telegram Bot link + QR code immediately
  dooz theme           Show ZiMiL brand theme colors (read-only)
  dooz logo            Save ZiMiL logo straight to Phone Downloads (/sdcard/Download)
  dooz arena           Show 18-agent Ranks & Probation scoreboard right in Termux
  dooz clean [yes]     Preview/clean temp files after saving summary offline (alias: zimil)
  dooz trends [EG|tech] Live trends & search-intent radar (alias: zimil trends)
  dooz wake "<text>"   Test strict wake-word filter (بقولك يازميل only)
  dooz tools           Owner-only Trusted Tools Radar + 1-block missing installer
  dooz ads "<product>" Generate ready-to-publish ad campaign pack (hooks/copy/script)
  dooz know "<query>"  Search 5-round verified local knowledge vault (0 API)
  dooz security        Owner-only anti-fraud / jailbreak audit log (حارس)
  dooz no-pull      Start immediately without checking GitHub
  dooz update       Fast update from GitHub + syntax check (<2s) + restart server
  dooz update full  Pull updates + run full test suite + restart server
  dooz test         Run full offline unit test suite
  dooz backup-encrypted --init-key   Create a separate offline age recovery identity\n  dooz backup-encrypted --create     Create encrypted full-project archive (owner opt-in required)\n  dooz backup-encrypted --create --upload  Upload via rclone crypt remote only\n  dooz backup-encrypted --restore-test FILE  Verify decryption, manifest, hashes and SQLite
  dooz restart      Restart server with update check
  dooz status       Show server status and recent logs
  dooz eco          Battery saver: stop tunnel & wake-lock (keeps local Zimil ready)
  dooz turbo        Resume public cloudflared tunnel + wake-lock + auto-reconnect
  dooz stop         Stop server, tunnel, watchdog & free port 8080
  dooz logs         Follow live server logs
  dooz ask "..."    Translate plain English/Arabic request into a safe Termux command
  dooz safe-pip X   Safe wheel-only pip install (blocks heavy native pkgs like numpy)
  dooz cli          Run CLI agent (agent.py)
  dooz rest edit chat  Reset self-edit password locally (run dooz stop first)
  dooz check           Self-check report after update (server, voice, ffmpeg, versions)
  dooz review          Structural project review (syntax, duplicates, secrets, possible dead modules)
  dooz fix             Auto-fix simple self-check issues (e.g. install ffmpeg)
EOF
    ;;
  check)
    python3 scripts/selfcheck.py
    ;;
  review)
    python3 scripts/project_review.py --strict
    ;;
  fix)
    python3 scripts/selfcheck.py --fix
    ;;
  *)
    python3 -c "import sys, config; from zimil.ops.termux_helper import log_termux_error; log_termux_error(config.DB_PATH, 'zimil ' + sys.argv[1], 'Unknown command: ' + sys.argv[1])" "$CMD" >/dev/null 2>&1 || true
    echo "[ERR] Unknown command: ${CMD} (logged to ZiMiL Error Inbox)"
    echo "Run: zimil help"
    exit 1
    ;;
esac
