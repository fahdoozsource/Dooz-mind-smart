from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
