#!/usr/bin/env bash
set -euo pipefail

# Crash-consistent daily SQLite backup (+ optional rclone upload to Google Drive).
# Strictly excludes .env and secret tokens!
# Usage: dooz backup
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
cd "$REPO_DIR"

DATA_DIR="${DOOZ_DATA_DIR:-$REPO_DIR/data}"
BACKUP_ROOT="$DATA_DIR/backups"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
DEST="$BACKUP_ROOT/zimil_$STAMP"
REMOTE="${DOOZ_RCLONE_REMOTE:-gdrive:zimil-backups}"

mkdir -p "$DEST"

python3 - "$DATA_DIR" "$DEST" << 'PY'
import shutil, sqlite3, sys
from pathlib import Path

data_dir = Path(sys.argv[1])
dest = Path(sys.argv[2])
db_file = data_dir / "mind_memory.sqlite3"
if db_file.exists():
    src = sqlite3.connect(str(db_file))
    dst = sqlite3.connect(str(dest / "mind_memory.sqlite3"))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
for extra in ("chats_history.json", "runtime_config.json"):
    p = data_dir / extra
    if p.exists():
        shutil.copy2(p, dest / extra)
print(f"[OK] Snapshot created: {dest}")
PY

# Keep only the 7 most recent local backups
if [ -d "$BACKUP_ROOT" ]; then
  ls -1dt "$BACKUP_ROOT"/zimil_* 2>/dev/null | tail -n +8 | xargs -r rm -rf --
fi

if command -v rclone >/dev/null 2>&1 && rclone listremotes 2>/dev/null | grep -q "^${REMOTE%%:*}:$"; then
  rclone copy "$DEST" "$REMOTE/zimil_$STAMP"
  echo "[OK] Synced backup to $REMOTE/zimil_$STAMP (.env excluded)."
else
  echo "[INFO] Local backup complete (.env excluded). To auto-sync to Google Drive, run once: rclone config"
fi
