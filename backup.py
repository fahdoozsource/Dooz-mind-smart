"""Compat shim — canonical location: zimil.ops.backup (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import backup` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.backup`.
"""
import sys as _sys

from zimil.ops.backup import *  # noqa: F401,F403
from zimil.ops.backup import annotations, json, logging, re, secrets, time, urllib, datetime, timezone, Path, Any, config, MemoryStore, atomic_write_text, _BACKUP_FILENAME_RE, _DRIVE_FILE_ID_RE, _MAX_LOCAL_BACKUPS, _stamp, create_local_backup, list_local_backups, read_local_backup_bytes, restore_local_backup, drive_status, _drive_get_access_token, drive_upload_backup, drive_list_backups, drive_restore_backup  # noqa: F401
from zimil.ops import backup as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
