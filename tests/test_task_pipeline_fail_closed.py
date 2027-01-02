from __future__ import annotations

import unittest
from unittest import mock

from zimil.ops import task_pipeline


class TaskPipelineFailClosedTests(unittest.TestCase):
    def test_missing_verification_command_never_marks_task_ready(self):
        intake = {
            "ready_to_execute": True,
            "task_kind": "research",
            "task_kind_ar": "بحث",
            "questions": [],
        }
        with mock.patch.object(task_pipeline, "intake_card", return_value=intake), \
             mock.patch.object(task_pipeline, "_pick_agent", return_value=("", "")), \
             mock.patch.object(task_pipeline, "_append") as append:
            result = task_pipeline.run_pipeline("بحث تجريبي بدون أمر اختبار")

        self.assertFalse(result["ready_to_deliver"])
        self.assertEqual(result["verdict"], "fix_needed")
        self.assertFalse(result["verify"]["ran"])
        self.assertTrue(any("التحقق المعزول غير مكتمل" in item for item in result["fixes_ar"]))
        append.assert_called_once()


if __name__ == "__main__":
    unittest.main()
