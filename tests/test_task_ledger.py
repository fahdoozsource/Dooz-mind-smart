from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from zimil.ops.task_ledger import TaskLedger


class TaskLedgerTests(unittest.TestCase):
    def test_migrates_legacy_json_once_without_deleting_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "task_pipeline.json"
            original = json.dumps(
                {"runs": [{"ts": 100, "task_ar": "legacy task", "verdict": "fix_needed"}]},
                ensure_ascii=False,
            )
            legacy.write_text(original, encoding="utf-8")
            ledger = TaskLedger(root / "ledger.sqlite3", legacy)

            status = ledger.status()
            self.assertEqual(status["runs_total"], 1)
            self.assertEqual(status["last_runs"][0]["task_ar"], "legacy task")
            self.assertTrue(legacy.exists())
            self.assertEqual(legacy.read_text(encoding="utf-8"), original)

            TaskLedger(root / "ledger.sqlite3", legacy)
            self.assertEqual(ledger.status()["runs_total"], 1)

    def test_corrupt_legacy_json_fails_closed_and_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "task_pipeline.json"
            legacy.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                TaskLedger(root / "ledger.sqlite3", legacy)
            self.assertEqual(legacy.read_text(encoding="utf-8"), "{not-json")

    def test_concurrent_writes_are_not_lost(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.sqlite3"
            legacy = Path(tmp) / "missing.json"

            def add(index: int) -> str:
                return TaskLedger(db, legacy).append(
                    {"ts": time.time(), "task_ar": f"task-{index}", "verdict": "recorded"}
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                ids = list(pool.map(add, range(40)))

            self.assertEqual(len(set(ids)), 40)
            self.assertEqual(TaskLedger(db, legacy).status(limit=50)["runs_total"], 40)

    def test_claim_recovery_and_retry_are_transactional(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TaskLedger(Path(tmp) / "ledger.sqlite3", Path(tmp) / "missing.json")
            task_id = ledger.enqueue({"task_ar": "recoverable"})
            claimed = ledger.claim_next("worker-1")
            self.assertEqual(claimed["task_id"], task_id)
            self.assertEqual(claimed["status"], "running")
            self.assertIsNone(ledger.claim_next("worker-2"))

            with sqlite3.connect(str(ledger.db_path)) as conn:
                conn.execute(
                    "UPDATE task_runs SET updated_at = ? WHERE task_id = ?",
                    (time.time() - 1200, task_id),
                )
                conn.commit()

            self.assertEqual(ledger.recover_stale_tasks(stale_after_seconds=30), 1)
            self.assertTrue(ledger.requeue_interrupted(task_id))
            retried = ledger.claim_next("worker-2")
            self.assertEqual(retried["task_id"], task_id)
            self.assertEqual(retried["attempt_count"], 2)
            self.assertTrue(ledger.update_status(task_id, "completed"))
            self.assertEqual(ledger.status()["status_counts"]["completed"], 1)


if __name__ == "__main__":
    unittest.main()
