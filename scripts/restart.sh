#!/usr/bin/env bash
# ZiMiL thin restart wrapper: stop then start (same logic as `dooz restart` minus auto-update).
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$SCRIPT_DIR/stop.sh"
DOOZ_HOST="${DOOZ_HOST:-127.0.0.1}" DOOZ_PORT="${DOOZ_PORT:-8080}" bash "$SCRIPT_DIR/start.sh"
