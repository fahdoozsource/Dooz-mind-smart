"""Task checkpoints for stop/resume (Record 32c, the owner strict requirement).

When a generation is stopped by the user (or the connection dies), ZiMiL
saves a checkpoint: the original prompt + the steps completed so far.
Later the task RESUMES from exactly that point — with any new instruction
the user sends in the meantime folded in — instead of starting over.
Storage: one active (non-done) checkpoint per chat in the shared DB.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _slim_steps(steps: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(steps, list):
        return out
    for s in steps:
        if not isinstance(s, dict):
            continue
        out.append(
            {
                "phase": str(s.get("phase") or "")[:40],
                "status": str(s.get("status") or "")[:20],
                "title": str(s.get("title") or "")[:120],
                "detail": str(s.get("detail") or "")[:160],
            }
        )
    return out[-40:]


def capture_git_snapshot(repo_root: Path | None = None) -> dict[str, Any]:
    """Record 32g (task-start snapshot): git HEAD + dirty files at task start,
    so a later review can diff exactly what this task changed. Guarded — a
    non-git dir simply reports {"git": False}."""
    snap: dict[str, Any] = {"git": False, "ts": time.time()}
    try:
        root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[2]
        if not (root / ".git").exists():
            return snap
        import subprocess

        def _git(*args: str) -> str:
            proc = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True, text=True, timeout=6,
            )
            return (proc.stdout or "").strip() if proc.returncode == 0 else ""

        head = _git("rev-parse", "--short", "HEAD")
        status = _git("status", "--porcelain")
        lines = [ln for ln in status.splitlines() if ln.strip()]
        snap.update({
            "git": bool(head),
            "head": head,
            "dirty_count": len(lines),
            "dirty_files": [ln[3:] if len(ln) > 3 else ln for ln in lines[:20]],
        })
    except Exception:
        pass
    return snap


class CheckpointStore:
    """Per-chat task checkpoints (stop now, resume later from the spot)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS task_checkpoints (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id TEXT NOT NULL,
                        user_id TEXT NOT NULL DEFAULT '',
                        prompt TEXT NOT NULL DEFAULT '',
                        steps_json TEXT NOT NULL DEFAULT '[]',
                        note TEXT NOT NULL DEFAULT '',
                        snapshot_json TEXT NOT NULL DEFAULT '{}',
                        status TEXT NOT NULL DEFAULT 'paused',
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_task_cp_chat ON task_checkpoints (chat_id, status, updated_at)"
                )
                # Record 32g migration: task-start snapshot column (idempotent).
                _cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(task_checkpoints)").fetchall()}
                if "snapshot_json" not in _cols:
                    conn.execute(
                        "ALTER TABLE task_checkpoints ADD COLUMN snapshot_json TEXT NOT NULL DEFAULT '{}'"
                    )
                conn.commit()

    def save(
        self,
        *,
        chat_id: str,
        user_id: str = "",
        prompt: str = "",
        steps: Any = None,
        note: str = "",
        status: str = "paused",
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Upsert the active checkpoint for a chat (one live slot per chat)."""
        now = time.time()
        slim = _slim_steps(steps)
        cid = str(chat_id or "")
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id FROM task_checkpoints WHERE chat_id = ? AND status != 'done' ORDER BY updated_at DESC, id DESC LIMIT 1",
                    (cid,),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE task_checkpoints SET user_id = ?, prompt = ?, steps_json = ?, note = ?, status = ?, updated_at = ? WHERE id = ?",
                        (
                            str(user_id or ""),
                            str(prompt or "")[:4000],
                            json.dumps(slim, ensure_ascii=False),
                            str(note or "")[:300],
                            str(status or "paused")[:20],
                            now,
                            int(row["id"]),
                        ),
                    )
                    cid_row = int(row["id"])
                else:
                    # Task START: freeze the git snapshot (explicit or auto).
                    _snap = snapshot if isinstance(snapshot, dict) else capture_git_snapshot()
                    cur = conn.execute(
                        "INSERT INTO task_checkpoints (chat_id, user_id, prompt, steps_json, note, snapshot_json, status, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            cid,
                            str(user_id or ""),
                            str(prompt or "")[:4000],
                            json.dumps(slim, ensure_ascii=False),
                            str(note or "")[:300],
                            json.dumps(_snap, ensure_ascii=False),
                            str(status or "paused")[:20],
                            now,
                            now,
                        ),
                    )
                    cid_row = int(cur.lastrowid or 0)
                conn.commit()
        got = self.get_active(cid)
        return got if got and got.get("id") == cid_row else (got or {"id": cid_row})

    def get_active(self, chat_id: str) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT * FROM task_checkpoints WHERE chat_id = ? AND status != 'done' ORDER BY updated_at DESC, id DESC LIMIT 1",
                    (str(chat_id or ""),),
                ).fetchone()
        if not row:
            return None
        out = dict(row)
        try:
            out["steps"] = json.loads(out.pop("steps_json") or "[]")
        except Exception:
            out["steps"] = []
        return out

    def clear(self, chat_id: str) -> bool:
        """Mark the chat's active checkpoint done (task finished/resumed)."""
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE task_checkpoints SET status = 'done', updated_at = ? WHERE chat_id = ? AND status != 'done'",
                    (time.time(), str(chat_id or "")),
                )
                conn.commit()
        return bool(cur.rowcount)

    def list_active(self, limit: int = 20) -> list[dict[str, Any]]:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT * FROM task_checkpoints WHERE status != 'done' ORDER BY updated_at DESC LIMIT ?",
                    (max(1, min(int(limit or 20), 100)),),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            try:
                d["steps"] = json.loads(d.pop("steps_json") or "[]")
            except Exception:
                d["steps"] = []
            out.append(d)
        return out
