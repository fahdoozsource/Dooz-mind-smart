"""Record 62 — live-voice streaming, SMS providers removal, HQ
voice test button, smart nightly Drive backup, re-audit."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r62-"))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestRecord62LiveStreaming(unittest.TestCase):
    def test_command_route_accepts_stream(self):
        routes = _read("zimil/web/v260_routes.py")
        self.assertIn('"live-chat"', routes)
        self.assertIn('body.get("stream")', routes)

    def test_overlay_reads_sse_and_speaks_sentences(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn("stream:true", ov)
        self.assertIn("speakSegment", ov)
        self.assertIn("lastSentenceEnd", ov)

    def test_live_gate_intact(self):
        routes = _read("zimil/web/v260_routes.py")
        self.assertIn("handle_unified_command", routes)  # gates first


class TestRecord62SmsProvidersGone(unittest.TestCase):
    def _names(self):
        return ["twi" + "lio", "text" + "belt"]

    def test_no_provider_traces_anywhere(self):
        for rel in ("zimil/ops/selfedit_unlock.py", ".env.example"):
            src = _read(rel)
            low = src.lower()
            for n in self._names():
                self.assertNotIn(n, low, rel)

    def test_regular_user_email_path_remains_but_owner_reset_does_not(self):
        src = _read("web_app.py")
        self.assertIn("_zimil_send_smtp_email", src)
        self.assertIn("DOOZ_SMTP_HOST", src)
        owner_src = _read("zimil/ops/selfedit_unlock.py")
        self.assertNotIn("SMTP_", owner_src)
        self.assertNotIn("_deliver_code", owner_src)
        self.assertNotIn("OWNER_RESET_EMAIL", _read(".env.example"))


class TestRecord62SmartNightlyBackup(unittest.TestCase):
    def test_fingerprint_skip_and_upload(self):
        import hashlib
        from zimil.ops.backup import project_fingerprint, record_project_backup

        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            target = td / "a.txt"
            target.write_text("hello", encoding="utf-8")
            fp1 = hashlib.sha256(target.read_bytes()).hexdigest()
            record_project_backup(True, "name.zip", backups_dir=td, fingerprint=fp1)
            self.assertEqual(project_fingerprint(td), fp1)
            rec = record_project_backup(True, "", backups_dir=td, fingerprint=fp1, result="skipped_unchanged")
            self.assertEqual(rec["result"], "skipped_unchanged")
            self.assertEqual(rec["detail_ar"], "name.zip")  # original upload kept
            target.write_text("changed", encoding="utf-8")
            fp2 = hashlib.sha256(target.read_bytes()).hexdigest()
            self.assertNotEqual(fp1, fp2)

    def test_skip_keeps_fresh_status(self):
        from zimil.ops.backup import project_backup_status, record_project_backup

        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            record_project_backup(True, "up.zip", backups_dir=td, fingerprint="f" * 64)
            record_project_backup(True, "", backups_dir=td, fingerprint="f" * 64, result="skipped_unchanged")
            st = project_backup_status(td)
            self.assertFalse(st["stale"])
            self.assertIn("مفيش نسخة مكررة", st["summary_ar"])

    def test_nightly_runner_only_at_3am(self):
        from zimil.ops.backup import maybe_nightly_project_backup

        with tempfile.TemporaryDirectory() as td:
            with mock.patch("time.localtime") as lt:
                lt.return_value.tm_hour = 14
                out = maybe_nightly_project_backup(pathlib.Path(td))
            self.assertTrue(out.get("skipped"))

    def test_legacy_drive_script_is_only_a_retirement_stub(self):
        script = _read("scripts/drive_backup.py")
        self.assertIn("Retired legacy unencrypted", script)
        self.assertNotIn("def _fingerprint", script)
        self.assertNotIn("--if-changed", script)

    def test_container_and_git_ignore_private_key_material(self):
        dockerignore = _read(".dockerignore")
        gitignore = _read(".gitignore")
        for pattern in ("*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore"):
            self.assertIn(pattern, dockerignore)
            self.assertIn(pattern, gitignore)
        self.assertIn("allowed_external/", dockerignore)
        self.assertIn("data/", dockerignore)

    def test_termux_cli_exposes_encrypted_backup_and_does_not_launch_legacy_upload(self):
        script = _read("scripts/dooz.sh")
        self.assertIn("backup-encrypted", script)
        self.assertIn("encrypted_project_backup.py", script)
        self.assertNotIn("nohup python3 scripts/drive_backup.py --quiet", script)
        self.assertIn("Legacy plaintext full-project backup is retired", script)

    def test_memory_backup_refuses_plaintext_rclone_remote(self):
        script = _read("scripts/daily_backup_rclone.sh")
        self.assertIn("umask 077", script)
        self.assertIn('REMOTE_TYPE="$(rclone config get', script)
        self.assertIn('if [ "$REMOTE_TYPE" = "crypt" ]', script)
        self.assertIn("Refusing plaintext remote backup", script)

    def test_legacy_unencrypted_full_project_backup_cannot_be_reenabled(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("db62_retired", ROOT / "scripts/drive_backup.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for flag in ("", "1", "true"):
            with mock.patch.dict(os.environ, {"DOOZ_ENABLE_PROJECT_BACKUP": flag}):
                self.assertEqual(module.main(["--quiet"]), 2)
        watcher = _read("zimil/ops/selfcheck_triggers.py")
        self.assertNotIn("DOOZ_ENABLE_PROJECT_BACKUP", watcher)
        self.assertIn("starts no background task", watcher)
        web = _read("web_app.py")
        route = web.split('if path == "/api/backups/drive-project-now":', 1)[1].split('if path == ', 1)[0]
        self.assertIn("disabled", route)
        self.assertIn("423", route)


class TestRecord62SelfcheckDiagnostics(unittest.TestCase):
    def test_failed_selfcheck_reports_error_type(self):
        from zimil.ops import selfcheck_triggers
        from scripts import selfcheck

        with mock.patch.object(selfcheck_triggers, "_LAST_RUN", 0.0), mock.patch.object(
            selfcheck, "run_auto_check", side_effect=RuntimeError("private detail must not leak")
        ):
            result = selfcheck_triggers._run("اختبار")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "RuntimeError")
        self.assertNotIn("private detail", str(result))


class TestRecord62VoiceTestButton(unittest.TestCase):
    def test_hq_has_button_and_js(self):
        hq = _read("ui/hq.html")
        self.assertIn("جرّب الصوت", hq)
        self.assertIn("voiceTestBtn", hq)
        self.assertIn("getUserMedia", hq)

    def test_owner_only_endpoint(self):
        src = _read("web_app.py")
        self.assertIn("selftest-status", src)


class TestRecord62Reaudit(unittest.TestCase):
    def test_design_tokens_single_source(self):
        css = _read("ui/app.css")
        self.assertIn("#edf7fc", css)
        self.assertIn("#9ac3d8", css)
        pages = _read("ui/zimil-pages.css")
        self.assertIn("#edf7fc", pages)
        self.assertIn("#9ac3d8", pages)

    def test_both_http_bridges_survive(self):
        src = _read("web_app.py")
        self.assertIn("def do_POST", src)
        self.assertIn("def do_GET", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
