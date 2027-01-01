from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zimil.ops import project_review
from scripts import project_review as project_review_cli


class TestProjectReview(unittest.TestCase):
    def _root(self, base: Path) -> Path:
        root = base / "repo"
        (root / "zimil" / "core").mkdir(parents=True)
        (root / "ui").mkdir()
        (root / "zimil" / "core" / "config.py").write_text(
            'APP_VERSION = "test-version"\n', encoding="utf-8"
        )
        (root / "ui" / "zimil-v2.js").write_text("const zimil = true;\n", encoding="utf-8")
        return root

    def test_review_is_read_only_and_persists_private_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self._root(base)
            config = root / "zimil" / "core" / "config.py"
            original = config.read_text(encoding="utf-8")
            state_file = base / "state" / "project_review.json"
            with mock.patch.object(project_review, "_STATE_FILE", state_file):
                report = project_review.review_project(root)
            self.assertFalse(report["blocking_findings"])
            self.assertTrue(report["state_persisted"])
            self.assertEqual(config.read_text(encoding="utf-8"), original)
            self.assertEqual(json.loads(state_file.read_text(encoding="utf-8"))["app_version"], "test-version")
            self.assertEqual(state_file.stat().st_mode & 0o777, 0o600)

    def test_syntax_error_is_blocking_and_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self._root(base)
            (root / "zimil" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            state_file = base / "state" / "project_review.json"
            with mock.patch.object(project_review, "_STATE_FILE", state_file):
                report = project_review.review_project(root)
            self.assertTrue(report["blocking_findings"])
            self.assertTrue(any("broken.py" in item for item in report["details"]["syntax_errors"]))

    def test_secret_shaped_value_is_reported_without_value_disclosure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self._root(base)
            secret_file = root / "zimil" / "core" / "credential_probe.py"
            secret_file.write_text('api_key = "long-private-test-value-12345"\n', encoding="utf-8")
            state_file = base / "state" / "project_review.json"
            with mock.patch.object(project_review, "_STATE_FILE", state_file):
                report = project_review.review_project(root)
            self.assertTrue(report["blocking_findings"])
            self.assertIn("zimil/core/credential_probe.py", report["details"]["secret_shaped_files"])
            self.assertNotIn("long-private-test-value-12345", json.dumps(report, ensure_ascii=False))

    def test_cli_strict_returns_nonzero_for_blocking_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = self._root(base)
            (root / "zimil" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            state_file = base / "state" / "project_review.json"
            output = io.StringIO()
            with mock.patch.object(project_review, "_STATE_FILE", state_file), contextlib.redirect_stdout(output):
                code = project_review_cli.main(["--root", str(root), "--strict"])
            self.assertEqual(code, 1)
            self.assertIn("أخطاء صياغة", output.getvalue())


if __name__ == "__main__":
    unittest.main()
