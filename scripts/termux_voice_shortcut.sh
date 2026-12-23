#!/usr/bin/env bash
set -euo pipefail

# Termux:Widget 1-tap home-screen voice shortcut -> phone_actions.py
# Install via: dooz widget-install
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
if [ ! -f "$REPO_DIR/phone_actions.py" ]; then
  echo "[ERR] Zimil not found at $REPO_DIR"
  exit 1
fi

if ! command -v termux-speech-to-text >/dev/null 2>&1; then
  echo "[INFO] Install termux-api package + companion app from F-Droid first: pkg install -y termux-api"
  exit 1
fi

SPOKEN="$(termux-speech-to-text || true)"
if [ -z "$SPOKEN" ]; then
  command -v termux-notification >/dev/null 2>&1 && termux-notification --title "Zimil Ai" --content "No speech captured." || true
  exit 0
fi

MSG="$(cd "$REPO_DIR" && python3 -c "
import sys, config
from phone_actions import execute_phone_intent
res = execute_phone_intent(config.DB_PATH, 'owner', sys.argv[1])
print(res.get('message') or res.get('prompt_ar') or res.get('error') or 'Done')
" "$SPOKEN")"

echo "$MSG"
if command -v termux-notification >/dev/null 2>&1; then
  termux-notification --title "Zimil Ai Voice" --content "$MSG" || true
fi
