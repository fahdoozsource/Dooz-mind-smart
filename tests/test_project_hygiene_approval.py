from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from zimil.ops import project_hygiene


class ProjectHygieneApprovalTests(unittest.TestCase):
    def test_scan_is_read_only_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / "old-review-notes.md"
            candidate.write_text("keep until owner approves", encoding="utf-8")

            result = project_hygiene.clean_project(root)

            self.assertTrue(candidate.exists())
            self.assertFalse(result["deleted"])
            self.assertEqual(result["proposed"], [candidate.name])
            self.assertIn("مقترح", result["report_ar"])

    def test_apply_without_owner_approval_never_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / "old-review-notes.md"
            candidate.write_text("owner decision required", encoding="utf-8")

            result = project_hygiene.clean_project(root, apply=True)

            self.assertTrue(candidate.exists())
            self.assertFalse(result["deleted"])
            self.assertIn("محظور", result["report_ar"])

    def test_explicit_owner_approval_deletes_unchanged_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / "old-review-notes.md"
            candidate.write_text("approved candidate", encoding="utf-8")

            result = project_hygiene.clean_project(
                root, apply=True, owner_approved=True
            )

            self.assertFalse(candidate.exists())
            self.assertEqual(result["deleted"], [candidate.name])

    def test_daily_sweep_never_deletes_and_does_not_fake_five_round_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            candidate = root / "review-notes.md"
            candidate.write_text("review", encoding="utf-8")
            old_state = project_hygiene._STATE_FILE
            project_hygiene._STATE_FILE = Path(tmp) / "state" / "hygiene.json"
            try:
                result = project_hygiene.daily_hygiene(root=root)
            finally:
                project_hygiene._STATE_FILE = old_state

            self.assertTrue(candidate.exists())
            self.assertEqual(result["deleted"], [])
            self.assertFalse(result["ok"] is False)
            self.assertIn("التدقيق الخماسي: غير مكتمل", result["report_ar"])
            self.assertNotIn("100/100", result["report_ar"])

    def test_daily_sweep_surfaces_state_persistence_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            bad_parent = Path(tmp) / "not-a-directory"
            bad_parent.write_text("file", encoding="utf-8")
            old_state = project_hygiene._STATE_FILE
            project_hygiene._STATE_FILE = bad_parent / "hygiene.json"
            try:
                result = project_hygiene.daily_hygiene(root=root)
            finally:
                project_hygiene._STATE_FILE = old_state

            self.assertFalse(result["ok"])
            self.assertFalse(result["state_persisted"])
            self.assertIn("تعذر حفظ سجل", result["error"])


if __name__ == "__main__":
    unittest.main()
