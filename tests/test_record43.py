"""Record 43 (owner corrections & directives):
- the versioning mistake (2.7.10 broke the owner's strict carry rule):
  current version is 2.8.0, the bump script REFUSES any two-digit part,
  and the strict seed carries the explicit 2.7.9 -> 2.8.0 example;
- backup verification after updates/edits: diagnose the real reason,
  auto-fix (local snapshot + Drive upload), notify + voice with reason,
  fix and prevention — silent when healthy, deduped against spam;
- training in ZiMiL's own sandbox (exam copied first, solved locally),
  hardest questions first in every field, research-verification pass;
- chat reload + compressed older messages with scroll-up chunk loading
  (nothing ever deleted) — UI pins."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _bump_module():
    spec = importlib.util.spec_from_file_location("bump_version_43", ROOT / "scripts" / "bump_version.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


class TestVersionRule43(unittest.TestCase):
    def test_current_version_is_281(self):
        from zimil.core.config import APP_VERSION

        self.assertEqual(APP_VERSION, "2.9.3")

    def test_valid_version_gate(self):
        bump = _bump_module()
        self.assertTrue(bump.valid_version("2.8.0"))
        self.assertTrue(bump.valid_version("2.9.9"))
        self.assertTrue(bump.valid_version("3.0.0"))
        self.assertFalse(bump.valid_version("2.7.10"))
        self.assertFalse(bump.valid_version("2.10.0"))
        self.assertFalse(bump.valid_version("2.8"))
        self.assertFalse(bump.valid_version("v2.8.0"))

    def test_next_version_carry(self):
        bump = _bump_module()
        self.assertEqual(bump.next_version("2.7.9"), "2.8.0")
        self.assertEqual(bump.next_version("2.8.0"), "2.8.1")
        self.assertEqual(bump.next_version("2.9.9"), "3.0.0")

    def test_cli_refuses_two_digit_part(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "bump_version.py"), "--set", "2.7.10"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("FIRST", proc.stdout + proc.stderr)

    def test_seed_carries_explicit_example(self):
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(db_path=Path(td) / "r.sqlite3")
            store.ensure_defaults()
            bodies = " ".join(str(r.get("body") or "") for r in store.list_rules())
        self.assertIn("2.7.9", bodies)
        self.assertIn("2.8.0", bodies)
        self.assertIn("2.7.10", bodies)


class _FakeMemory:
    def export_memory(self):
        return {"verified": [{"id": 1}], "candidates": [{"id": 2}]}


class _FakeNotify:
    def __init__(self):
        self.created = []

    def create(self, **kw):
        self.created.append(kw)
        return kw


class TestBackupWatch43(unittest.TestCase):
    def setUp(self):
        from zimil.ops import backup_watch

        backup_watch._STATE.update({"key": "", "at": 0.0})
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "backups"

    def test_diagnose_empty_dir_reports_reasons(self):
        from zimil.ops.backup_watch import diagnose

        diag = diagnose(backups_dir=self.dir)
        codes = {p["code"] for p in diag["problems"]}
        self.assertIn("no_local_backup", codes)
        self.assertNotIn("no_drive_upload", codes)
        self.assertTrue(diag["drive"]["disabled"])
        self.assertFalse(diag["ok"])

    def test_verify_fixes_local_reports_drive_reason_and_notifies(self):
        from zimil.ops import backup_watch

        state = type("S", (), {"memory": _FakeMemory(), "notify": _FakeNotify()})()
        voiced: list[str] = []

        def _boom(_mem, timeout=25):
            raise RuntimeError("Drive غير مصرح به على الجهاز ده")

        with mock.patch.dict("os.environ", {"DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": "1"}), \
             mock.patch.object(backup_watch, "drive_upload_backup", _boom):
            rep = backup_watch.verify_and_report(
                state, voice_fn=voiced.append, backups_dir=self.dir, force_report=True
            )
        self.assertFalse(rep["fixed_all"])
        self.assertTrue(rep["notified"])
        self.assertEqual(len(state.notify.created), 1)
        self.assertEqual(state.notify.created[0]["kind"], "backup")
        self.assertTrue(voiced)
        self.assertTrue(list(self.dir.glob("*.json")))
        self.assertIn("الوقاية", rep["report_ar"])
        self.assertIn("Drive", rep["report_ar"])
        fixmap = {f["action"]: f["ok"] for f in rep["fixes"]}
        self.assertTrue(fixmap.get("local_backup"))
        self.assertFalse(fixmap.get("drive_upload"))

    def test_legacy_drive_watch_is_disabled_without_optin(self):
        from zimil.ops import backup_watch

        state = type("S", (), {"memory": _FakeMemory(), "notify": _FakeNotify()})()
        with mock.patch.dict("os.environ", {"DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": ""}), \
             mock.patch.object(backup_watch, "drive_upload_backup", side_effect=AssertionError("must not upload")) as upload:
            diag = backup_watch.diagnose(backups_dir=self.dir)
            self.assertTrue(diag["drive"]["disabled"])
            rep = backup_watch.verify_and_report(state, backups_dir=self.dir, force_report=True)
        upload.assert_not_called()
        self.assertTrue(rep["fixed_all"])
        self.assertNotIn("drive_upload", {f["action"] for f in rep["fixes"]})

    def test_healthy_is_silent(self):
        from zimil.ops import backup_watch
        from zimil.ops.backup import create_local_backup

        create_local_backup(_FakeMemory(), self.dir)
        state = type("S", (), {"memory": _FakeMemory(), "notify": _FakeNotify()})()
        healthy = {"last_upload_at": 9999999999.0, "last_name": "x", "last_version": 1,
                   "age_hours": 1.0, "due": False}
        with mock.patch.dict("os.environ", {"DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": "1"}), \
             mock.patch.object(backup_watch, "drive_health_status", return_value=healthy):
            rep = backup_watch.verify_and_report(state, backups_dir=self.dir)
        self.assertTrue(rep["ok"])
        self.assertFalse(rep["notified"])
        self.assertEqual(state.notify.created, [])

    def test_identical_incident_deduped(self):
        from zimil.ops import backup_watch

        state = type("S", (), {"memory": _FakeMemory(), "notify": _FakeNotify()})()

        def _boom(_mem, timeout=25):
            raise RuntimeError("nope")

        with mock.patch.dict("os.environ", {"DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP": "1"}), \
             mock.patch.object(backup_watch, "drive_upload_backup", _boom):
            first = backup_watch.verify_and_report(state, backups_dir=self.dir)
            second = backup_watch.verify_and_report(state, backups_dir=self.dir)
        self.assertTrue(first["notified"])
        self.assertFalse(second["notified"])


_PAGE43 = """Practice Quiz
1. What color is the sky on a clear day?
A) Blue
B) Green
2. Prove by induction that for every integer n >= 10 the sum 1+2+...+n equals n(n+1)/2, and derive the tight bound for the harmonic series when n grows beyond 1000 terms in total?
A) Option Alpha
B) Option Beta
Answer Key:
1. A
2. A
"""


class TestTrainingSandbox43(unittest.TestCase):
    def setUp(self):
        from zimil.ops import training_lab

        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(training_lab, "_PROGRESS_FILE", root / "p.json"),
            mock.patch.object(training_lab, "_CERTIFIED_FILE", root / "c.json"),
            mock.patch.object(training_lab, "_LAST_REPORT_FILE", root / "l.json"),
            mock.patch.object(training_lab, "_SCHEDULE_FILE", root / "s.json"),
            mock.patch.object(training_lab, "DATA_DIR", root),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_difficulty_hard_beats_easy(self):
        from zimil.ops.training_lab import difficulty_of

        easy = difficulty_of("What color is the sky?", ["Blue", "Green"])
        hard = difficulty_of(
            "Prove by induction that for every integer n >= 10 the sum equals n(n+1)/2 and derive the tight bound?",
            ["Option Alpha", "Option Beta", "Option Gamma", "Option Delta"],
        )
        self.assertLess(easy, 40)
        self.assertGreaterEqual(hard, 60)

    def test_hardest_first_and_sandbox_copy_saved(self):
        from zimil.ops.training_lab import run_training

        res = run_training(
            skill="programming", url="https://example.test/hard",
            fetch_fn=lambda _u: _PAGE43, max_rounds=2,
            solver=lambda _q, choices, _r: choices[0],
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["final_score"], 100.0)
        self.assertIn("Prove by induction", res["answers"][0]["question"])
        self.assertGreaterEqual(res["hardest"][0]["difficulty"], 50)
        self.assertIn("الأصعب", res["report_ar"])
        self.assertTrue(res["sandbox_copy"])
        sandbox_files = list((Path(self._tmp.name) / "training_sandbox").glob("*.txt"))
        self.assertEqual(len(sandbox_files), 1)
        self.assertIn("صندوق", sandbox_files[0].read_text(encoding="utf-8")[:200])

    def test_nightly_covers_all_three_fields(self):
        from zimil.ops import training_lab

        notes: list[tuple[str, str]] = []
        with mock.patch.object(training_lab, "fetch_page", return_value=_PAGE43):
            reports = training_lab.run_nightly(_notify=lambda t, b: notes.append((t, b)))
        self.assertEqual([r["skill"] for r in reports], ["programming", "security", "general"])
        self.assertEqual(len(notes), 1)


class TestChatCompression43Ui(unittest.TestCase):
    def test_app_js_window_and_compression(self):
        js = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        for needle in ("_zLoadOlder", "_zCompressDom", "msg-compressed",
                       "msg-older-sentinel", "_MSG_WINDOW"):
            self.assertIn(needle, js)

    def test_css_compression_styles(self):
        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".msg-compressed", css)
        self.assertIn("line-clamp", css)
        self.assertIn(".msg-older-sentinel", css)


if __name__ == "__main__":
    unittest.main()
