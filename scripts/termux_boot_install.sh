#!/usr/bin/env bash
set -euo pipefail

# Install Termux:Boot auto-start script for Zimil Ai + optional cloudflared tunnel + daily backup.
# Usage: dooz boot-install
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
BOOT_DIR="$HOME/.termux/boot"
BOOT_FILE="$BOOT_DIR/start_zimil.sh"

mkdir -p "$BOOT_DIR" "$REPO_DIR/data"

cat > "$BOOT_FILE" << EOF
#!/data/data/com.termux/files/usr/bin/bash
# Auto-started on Android boot by Termux:Boot (install Termux:Boot from F-Droid & open it once).
termux-wake-lock 2>/dev/null || true
cd "$REPO_DIR" || exit 1
mkdir -p data

# 1) Start Zimil Ai server locally (keep 127.0.0.1 for safety unless user overrides DOOZ_HOST)
DOOZ_HOST="\${DOOZ_HOST:-127.0.0.1}" DOOZ_PORT="\${DOOZ_PORT:-8080}" bash scripts/start.sh >> data/boot.log 2>&1 || true

# 2) Optional free HTTPS tunnel via cloudflared (writes live URL to data/tunnel.log)
if command -v cloudflared >/dev/null 2>&1; then
  sleep 4
  if ! pgrep -f '[c]loudflared tunnel' >/dev/null 2>&1; then
    nohup cloudflared tunnel --url http://127.0.0.1:8080 > data/tunnel.log 2>&1 &
  fi
fi

# 3) Crash-consistent local daily backup (never copies .env)
if [ -x scripts/daily_backup_rclone.sh ]; then
  bash scripts/daily_backup_rclone.sh >> data/backup.log 2>&1 || true
fi
EOF

chmod +x "$BOOT_FILE"
echo "[OK] Installed Termux:Boot script: $BOOT_FILE"
echo "[NEXT] 1) Install Termux:Boot from F-Droid and open it once."
echo "[NEXT] 2) Disable Android battery optimization for Termux & Termux:Boot."
echo "[NEXT] 3) Restart phone (or run: bash $BOOT_FILE) and check ~/zimil/data/tunnel.log"
