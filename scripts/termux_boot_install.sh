#!/usr/bin/env bash
set -euo pipefail

# Install battery-safe Termux:Boot auto-start + auto-reconnect watchdog for ZiMiL & cloudflared.
# Usage: dooz boot-install
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
BOOT_DIR="$HOME/.termux/boot"
BOOT_FILE="$BOOT_DIR/start_zimil.sh"
WATCH_FILE="$REPO_DIR/scripts/zimil_watchdog.sh"

mkdir -p "$BOOT_DIR" "$REPO_DIR/data"

# Lightweight low-CPU watchdog (checks every 60s, reconnects cloudflared when net returns, respects eco mode)
cat > "$WATCH_FILE" << 'WEOF'
#!/data/data/com.termux/files/usr/bin/bash
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
cd "$REPO_DIR" || exit 1
mkdir -p data

while true; do
  # Respect manual stop or eco mode (battery saver)
  if [ -f data/.stopped ]; then
    sleep 60
    continue
  fi

  # Keep local Zimil server alive + Telegram-alert the owner when it died & recovered (record 25)
  if ! pgrep -f '[p]ython3 web_app.py' >/dev/null 2>&1; then
    touch data/.zimil_was_down
    DOOZ_HOST="${DOOZ_HOST:-127.0.0.1}" DOOZ_PORT="${DOOZ_PORT:-8080}" bash scripts/start.sh >> data/boot.log 2>&1 || true
  elif [ -f data/.zimil_was_down ]; then
    rm -f data/.zimil_was_down
    python3 - <<'PYEOF' >> data/watchdog.log 2>&1 || true
import json, urllib.request
vals = {}
try:
    for line in open(".env", encoding="utf-8"):
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip()
except Exception:
    vals = {}
tok = vals.get("TELEGRAM_BOT_TOKEN", "")
chat = vals.get("TELEGRAM_OWNER_CHAT_ID", "")
if tok and chat:
    body = json.dumps({"chat_id": chat, "text": "⚠️ سيرفر ZiMiL كان واقع ورجع شغال دلوقتي تلقائياً (الواتش دوج)."}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()
PYEOF
  fi

  # Keep Telegram poller alive (record 24: a silent bot usually = dead poller)
  if ! pgrep -f '[t]g_poll.py' >/dev/null 2>&1; then
    if [ -f .env ] && grep -qE '^TELEGRAM_BOT_TOKEN=.+' .env; then
      nohup python3 scripts/tg_poll.py >> data/tg_poll.log 2>&1 < /dev/null &
      echo $! > data/tg_poll.pid
    fi
  fi

  # Keep cloudflared tunnel alive & auto-reconnecting (unless eco mode is ON)
  if [ ! -f data/.eco_mode ] && command -v cloudflared >/dev/null 2>&1; then
    # Auto-switch: if PUBLIC_BASE_URL (Named Tunnel) is set, skip quick trycloudflare mode (zero conflict!)
    if [ -f .env ] && grep -qE '^PUBLIC_BASE_URL=https://' .env; then
      :
    else
      if ! pgrep -f '[c]loudflared tunnel' >/dev/null 2>&1; then
        : > data/tunnel.log
        nohup cloudflared tunnel --retries 999 --url http://127.0.0.1:8080 > data/tunnel.log 2>&1 &
      fi
      # Auto-update Telegram webhook whenever free trycloudflare.com URL changes
      CUR_URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' data/tunnel.log 2>/dev/null | tail -n 1 || true)"
      LAST_URL="$(cat data/.last_tunnel_url 2>/dev/null || true)"
      if [ -n "$CUR_URL" ] && [ "$CUR_URL" != "$LAST_URL" ] && [ -f scripts/tg_setup.py ]; then
        if [ -f .env ] && grep -qE '^TELEGRAM_BOT_TOKEN=.+' .env; then
          python3 scripts/tg_setup.py --quiet >> data/watchdog.log 2>&1 || true
        fi
      fi
    fi
  fi

  # Gentle 60s interval = near-zero battery drain
  sleep 60
done
WEOF
chmod +x "$WATCH_FILE"

cat > "$BOOT_FILE" << EOF
#!/data/data/com.termux/files/usr/bin/bash
# Auto-started on Android boot by Termux:Boot (install Termux:Boot from F-Droid & open it once).
cd "$REPO_DIR" || exit 1
mkdir -p data
rm -f data/.stopped

# Hold wake-lock only when NOT in eco mode (saves battery in eco mode)
if [ ! -f data/.eco_mode ]; then
  termux-wake-lock 2>/dev/null || true
fi

# 1) Start ZiMiL server locally
DOOZ_HOST="\${DOOZ_HOST:-127.0.0.1}" DOOZ_PORT="\${DOOZ_PORT:-8080}" bash scripts/start.sh >> data/boot.log 2>&1 || true

# 2) Start lightweight 60s watchdog (auto-restarts server & cloudflared after network drops)
if ! pgrep -f '[z]imil_watchdog.sh' >/dev/null 2>&1; then
  nohup bash "$WATCH_FILE" >> data/watchdog.log 2>&1 &
fi

# 3) Crash-consistent local daily backup (never copies .env)
if [ -x scripts/daily_backup_rclone.sh ]; then
  bash scripts/daily_backup_rclone.sh >> data/backup.log 2>&1 || true
fi
EOF

chmod +x "$BOOT_FILE"
echo "[OK] Installed battery-safe Termux:Boot + auto-reconnect watchdog:"
echo "     Boot script : $BOOT_FILE"
echo "     Watchdog    : $WATCH_FILE"
echo "[NEXT] 1) Use 'dooz eco' to pause tunnel & wake-lock (battery saver)."
echo "[NEXT] 2) Use 'dooz turbo' to resume tunnel & wake-lock."
echo "[NEXT] 3) Use 'dooz stop' to stop server, tunnel & watchdog completely."
