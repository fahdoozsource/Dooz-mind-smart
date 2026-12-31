#!/usr/bin/env bash
set -euo pipefail
umask 077

# Local memory snapshot. Remote upload is allowed only through an rclone crypt remote.
# This is NOT the encrypted full-project backup; that separate workflow remains disabled.
# Usage: dooz backup
REPO_DIR="${DOOZ_HOME:-$HOME/zimil}"
cd "$REPO_DIR"

DATA_DIR="${DOOZ_DATA_DIR:-$REPO_DIR/data}"
BACKUP_ROOT="$DATA_DIR/backups"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
DEST="$BACKUP_ROOT/zimil_$STAMP"
REMOTE="${DOOZ_RCLONE_REMOTE:-gdrive:zimil-backups}"

mkdir -p "$BACKUP_ROOT"
chmod 700 "$BACKUP_ROOT"
mkdir -p "$DEST"
chmod 700 "$DEST"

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
for item in dest.iterdir():
    if item.is_file():
        item.chmod(0o600)
print("[OK] Local memory snapshot created.")
PY

# Keep only the 7 most recent local snapshots.
if [ -d "$BACKUP_ROOT" ]; then
  ls -1dt "$BACKUP_ROOT"/zimil_* 2>/dev/null | tail -n +8 | xargs -r rm -rf --
fi

if command -v rclone >/dev/null 2>&1; then
  REMOTE_NAME="${REMOTE%%:*}"
  if rclone listremotes 2>/dev/null | grep -Fxq "$REMOTE_NAME:"; then
    REMOTE_TYPE="$(rclone config get "$REMOTE_NAME" type 2>/dev/null || true)"
    if [ "$REMOTE_TYPE" = "crypt" ]; then
      rclone copy "$DEST" "$REMOTE/zimil_$STAMP"
      echo "[OK] Snapshot synced through an rclone crypt remote."
    else
      echo "[WARN] Refusing plaintext remote backup: configure DOOZ_RCLONE_REMOTE to an rclone crypt remote." >&2
    fi
  else
    echo "[INFO] Local memory snapshot complete; configured rclone remote was not found."
  fi
else
  echo "[INFO] Local memory snapshot complete; rclone is not installed."
fi
