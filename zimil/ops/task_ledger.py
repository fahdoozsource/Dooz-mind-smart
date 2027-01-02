"""Durable, process-safe task execution ledger.

SQLite/WAL replaces the old JSON read-modify-write file. The legacy JSON is
migrated once and retained untouched as a recovery source.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
import time
import uuid
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_JOURNAL_MODE_LOCK = threading.Lock()


class TaskLedger:
    def __init__(
        self,
        db_path: Path | None = None,
        legacy_json_path: Path | None = None,
    ) -> None:
        self.db_path = Path(db_path or (DATA_DIR / "task_pipeline.sqlite3"))
        self.legacy_json_path = Path(
            legacy_json_path or (DATA_DIR / "task_pipeline.json")
        )
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with _JOURNAL_MODE_LOCK:
            with self._connection() as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                if mode != "wal":
                    conn.execute("PRAGMA journal_mode=WAL")
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_runs (
                    task_id TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    status TEXT NOT NULL,
                    worker_id TEXT NOT NULL DEFAULT '',
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    error_text TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_runs_status_created "
                "ON task_runs(status, created_at)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_ledger_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            migrated = conn.execute(
                "SELECT value FROM task_ledger_meta WHERE key = 'legacy_json_migrated'"
            ).fetchone()
            if migrated is None:
                legacy_runs: list[Any] = []
                if self.legacy_json_path.exists():
                    try:
                        legacy = json.loads(
                            self.legacy_json_path.read_text(encoding="utf-8")
                        )
                    except (OSError, json.JSONDecodeError) as exc:
                        raise RuntimeError(
                            "ملف سجل المهام القديم تالف أو غير قابل للقراءة؛ "
                            "تم إيقاف الترحيل لحماية السجل الأصلي."
                        ) from exc
                    if not isinstance(legacy, dict) or not isinstance(
                        legacy.get("runs"), list
                    ):
                        raise RuntimeError(
                            "صيغة سجل المهام القديم غير صالحة؛ لم يتم استبداله."
                        )
                    legacy_runs = legacy["runs"]
                now = time.time()
                for item in legacy_runs:
                    if not isinstance(item, dict):
                        continue
                    payload = dict(item)
                    task_id = str(payload.get("task_id") or uuid.uuid4().hex)
                    try:
                        created = float(payload.get("ts") or now)
                    except (TypeError, ValueError):
                        created = now
                    status = str(payload.get("verdict") or "recorded")[:40]
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO task_runs(
                            task_id, created_at, updated_at, status, payload_json
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            task_id,
                            created,
                            created,
                            status,
                            json.dumps(payload, ensure_ascii=False),
                        ),
                    )
                conn.execute(
                    "INSERT INTO task_ledger_meta(key, value) VALUES ('legacy_json_migrated', '1')"
                )
                conn.commit()

    def append(self, record: dict[str, Any]) -> str:
        if not isinstance(record, dict):
            raise ValueError("سجل المهمة لازم يكون كائنًا.")
        payload = dict(record)
        task_id = str(payload.get("task_id") or uuid.uuid4().hex)
        payload["task_id"] = task_id
        now = time.time()
        try:
            created = float(payload.get("ts") or now)
        except (TypeError, ValueError):
            created = now
        status = str(payload.get("verdict") or "recorded")[:40]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO task_runs(
                    task_id, created_at, updated_at, status, payload_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    created,
                    now,
                    status,
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
        return task_id

    def enqueue(self, record: dict[str, Any]) -> str:
        if not isinstance(record, dict):
            raise ValueError("بيانات المهمة لازم تكون كائنًا.")
        payload = dict(record)
        task_id = str(payload.get("task_id") or uuid.uuid4().hex)
        payload["task_id"] = task_id
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO task_runs(
                    task_id, created_at, updated_at, status, payload_json
                ) VALUES (?, ?, ?, 'queued', ?)
                """,
                (task_id, now, now, json.dumps(payload, ensure_ascii=False)),
            )
        return task_id

    def requeue_interrupted(self, task_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE task_runs
                SET status = 'queued', updated_at = ?, error_text = ''
                WHERE task_id = ? AND status = 'interrupted'
                """,
                (time.time(), str(task_id or "")),
            )
            return cur.rowcount == 1

    def update_status(
        self,
        task_id: str,
        status: str,
        *,
        worker_id: str | None = None,
        error_text: str = "",
    ) -> bool:
        clean_status = str(status or "").strip()[:40]
        if not clean_status:
            raise ValueError("حالة المهمة مطلوبة.")
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE task_runs
                SET status = ?, updated_at = ?,
                    worker_id = COALESCE(?, worker_id),
                    error_text = ?
                WHERE task_id = ?
                """,
                (
                    clean_status,
                    time.time(),
                    worker_id,
                    str(error_text or "")[:1000],
                    str(task_id or ""),
                ),
            )
            return cur.rowcount > 0

    def claim_next(self, worker_id: str) -> dict[str, Any] | None:
        worker = str(worker_id or "").strip()[:100]
        if not worker:
            raise ValueError("معرّف مشغّل المهام مطلوب.")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT task_id, payload_json, attempt_count FROM task_runs "
                "WHERE status = 'queued' ORDER BY created_at, task_id LIMIT 1"
            ).fetchone()
            if row is None:
                conn.commit()
                return None
            cur = conn.execute(
                """
                UPDATE task_runs
                SET status = 'running', worker_id = ?, attempt_count = attempt_count + 1,
                    updated_at = ?
                WHERE task_id = ? AND status = 'queued'
                """,
                (worker, time.time(), row["task_id"]),
            )
            if cur.rowcount != 1:
                conn.rollback()
                return None
            conn.commit()
        payload = json.loads(str(row["payload_json"]))
        payload["task_id"] = str(row["task_id"])
        payload["status"] = "running"
        payload["worker_id"] = worker
        payload["attempt_count"] = int(row["attempt_count"] or 0) + 1
        return payload

    def recover_stale_tasks(self, *, stale_after_seconds: float = 300.0) -> int:
        cutoff = time.time() - max(30.0, float(stale_after_seconds))
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE task_runs
                SET status = 'interrupted', updated_at = ?,
                    error_text = 'انقطع العامل ولم يصل تحديث خلال المهلة.'
                WHERE status = 'running' AND updated_at < ?
                """,
                (time.time(), cutoff),
            )
            return int(cur.rowcount or 0)

    def status(self, limit: int = 5) -> dict[str, Any]:
        count = max(1, min(50, int(limit)))
        with self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM task_runs").fetchone()[0])
            rows = conn.execute(
                "SELECT task_id, created_at, updated_at, status, worker_id, "
                "attempt_count, error_text, payload_json FROM task_runs "
                "ORDER BY created_at DESC, task_id DESC LIMIT ?",
                (count,),
            ).fetchall()
            counts = {
                str(row["status"]): int(row["n"])
                for row in conn.execute(
                    "SELECT status, COUNT(*) AS n FROM task_runs GROUP BY status"
                ).fetchall()
            }
        recent: list[dict[str, Any]] = []
        for row in rows:
            payload = json.loads(str(row["payload_json"]))
            payload.update({
                "task_id": str(row["task_id"]),
                "status": str(row["status"]),
                "worker_id": str(row["worker_id"] or ""),
                "attempt_count": int(row["attempt_count"] or 0),
                "error_text": str(row["error_text"] or ""),
                "created_at": float(row["created_at"]),
                "updated_at": float(row["updated_at"]),
            })
            recent.append(payload)
        return {
            "ok": True,
            "runs_total": total,
            "status_counts": counts,
            "last_runs": recent,
        }
