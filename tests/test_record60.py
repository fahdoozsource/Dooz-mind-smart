"""Record 60 (owner): Claude live spec adopted onto the existing
native overlay, handoff feature removed entirely, distinct speaking
orb motion, Drive backup that can restore a fresh Termux, Drive
restore-test button, self-check on server start + network regain,
cost-cap auto model-switch. (SMS delivery removed entirely in Record 62.)
"""
import io
import json
import os
import re
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TestRecord60HandoffGone(unittest.TestCase):
    def test_handoff_feature_fully_removed(self) -> None:
        self.assertFalse((ROOT / "scripts/gen_handoff.py").exists())
        self.assertFalse((ROOT / "HANDOFF.md").exists())
        self.assertFalse((ROOT / "HANDOFF_PROMPT.md").exists())
        self.assertNotIn("/api/handoff", _read("zimil/web/v260_routes.py"))
        self.assertNotIn("/api/handoff", _read("ui/v250-hub.html"))
        self.assertNotIn("gen_handoff", _read("zimil/web/unified_commands.py"))
        self.assertNotIn("gen_handoff.py", _read("scripts/dooz.sh"))
        self.assertNotIn("dooz handoff", _read("scripts/dooz.sh"))


class TestRecord60OrbAndIdentity(unittest.TestCase):
    def test_speaking_animation_is_distinct(self) -> None:
        css = _read("ui/app.css")
        self.assertIn("@keyframes zl-speak", css)
        m = re.search(r"#zimil-live-overlay\.zl-speaking \.zlive-orb\s*\{([^}]*)\}", css)
        self.assertIsNotNone(m)
        self.assertIn("animation: zl-speak", m.group(1))
        self.assertIn("zl-breathe", css)  # listening keeps its own motion

    def test_live_identity_violet_magenta_amber(self) -> None:
        css = _read("ui/app.css")
        self.assertIn("#8b5cf6", css)   # violet
        self.assertIn("#d946ef", css)   # magenta
        self.assertIn("#f59e0b", css)   # amber
        self.assertIn("conic-gradient(from 210deg, #8b5cf6, #d946ef, #f59e0b", css)


class TestRecord60DriveBootstrap(unittest.TestCase):
    def test_zip_carries_restore_bootstrap(self) -> None:
        import importlib.util
        import tempfile

        spec = importlib.util.spec_from_file_location(
            "zimil_drive_backup_script60", ROOT / "scripts" / "drive_backup.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "web_app.py").write_text("# zi", encoding="utf-8")
            (root / "requirements.txt").write_text("", encoding="utf-8")
            out = root / "out.zip"
            count, _size = mod._build_zip(root, out)
            self.assertGreaterEqual(count, 2)
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
                setup = zf.read("zimil-bootstrap/setup.sh").decode("utf-8")
                start = zf.read("zimil-bootstrap/start.sh").decode("utf-8")
                guide = zf.read(mod.RESTORE_DOC_NAME).decode("utf-8")
        self.assertIn("zimil-bootstrap/setup.sh", names)
        self.assertIn("zimil-bootstrap/start.sh", names)
        self.assertIn("web_app.py", names)
        self.assertIn("pkg install", setup)
        self.assertIn("selfcheck", setup)
        self.assertLess(start.index("selfcheck.py"), start.index("web_app.py"))
        self.assertIn("zimil-backup-restore.zip", guide)


class TestRecord60SelfcheckTriggers(unittest.TestCase):
    def test_auto_check_and_wiring(self) -> None:
        import scripts.selfcheck as sc

        fake = [{"name_ar": "فحص", "level": "ok", "detail_ar": "تمام"}]
        with mock.patch.object(sc, "run_checks", return_value=(fake, "2.8.8")):
            res = sc.run_auto_check("بدء تشغيل السيرفر")
        self.assertTrue(res["ok"])
        self.assertIn("بدء تشغيل السيرفر", res["summary_ar"])
        from zimil.ops import selfcheck_triggers as trg

        self.assertTrue(callable(trg.run_startup_check))
        self.assertTrue(callable(trg.start_network_watcher))
        web = _read("web_app.py")
        self.assertIn("run_startup_check()", web)
        self.assertIn("start_network_watcher()", web)


class TestRecord60DriveRestoreTest(unittest.TestCase):
    def test_restore_test_validates_zip(self) -> None:
        from zimil.ops import backup

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("web_app.py", "# zi")
            zf.writestr("requirements.txt", "")
            zf.writestr("zimil-bootstrap/setup.sh", "#!/bin/bash\n")
            zf.writestr("zimil-bootstrap/start.sh", "#!/bin/bash\n")
            zf.writestr("استعادة-زميل-على-تيرمكس-جديد.txt", "guide")
        zip_bytes = buf.getvalue()
        listing = json.dumps({"files": [{
            "id": "AbCdEfGh12345678",
            "name": "ZiMiL — نسخة المشروع الكاملة — 2026-12-24.zip",
            "modifiedTime": "2026-12-24T00:00:00Z",
        }]}).encode("utf-8")

        class _Resp:
            def __init__(self, data):
                self._data = data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, _n=-1):
                return self._data

        with mock.patch.object(backup, "_drive_get_access_token", return_value="tok"), \
                mock.patch("urllib.request.urlopen", side_effect=[_Resp(listing), _Resp(zip_bytes)]):
            out = backup.drive_project_restore_test(timeout=5)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["entries"], 5)
        self.assertIn("drive-restore-test", _read("web_app.py"))
        hq = _read("ui/hq.html")
        self.assertIn("اختبار الاستعادة من Termux", hq)
        self.assertIn('id="driveTestBtn"', hq)
        self.assertRegex(hq, r'<button[^>]*id="driveTestBtn"[^>]*disabled')
        self.assertIn("dooz backup-encrypted --restore-test FILE", hq)
        self.assertNotIn("اختبر الاستعادة من Drive", hq)


class TestRecord60CostCapSwitch(unittest.TestCase):
    def test_cap_exceeded_detection_and_wiring(self) -> None:
        from zimil.ops.usage_watch import daily_cap_status

        class _Mem:
            def usage_summary(self, days=1):
                return {"today": {"cost_usd": 42.0}}

        with mock.patch.dict(os.environ, {"DOOZ_DAILY_COST_CAP_USD": "1"}):
            st = daily_cap_status(_Mem())
        self.assertTrue(st["exceeded"])
        router = _read("zimil/memory/router_memory.py")
        self.assertIn("cost-cap auto-switch", router)
        self.assertIn("daily_cap_status", router)
        self.assertIn("sorted(live_candidates", router)


class TestRecord60AndroidLive(unittest.TestCase):
    def test_overlay_upgraded_to_spec(self) -> None:
        ov = _read("android/ZimilLiveOverlay.template.java")
        for needle in ("MODE_SPEAKING", "MODE_THINKING", "CookieManager",
                       "startLive", "backdropView", "miniOrb", "orbSpeakBg"):
            self.assertIn(needle, ov)
        self.assertIn("onRmsChanged(float r) {", ov)
        self.assertIn("rmsLevel = v", ov)  # RMS now drives the orb
        native = _read("android/ZimilNative.template.java")
        self.assertIn("@JavascriptInterface", native)
        self.assertIn("startLive", native)
        self.assertIn("ZimilLiveOverlay.startLive(ZimilBubbleService.this)",
                      _read("android/ZimilBubbleService.template.java"))
        self.assertIn("ZimilNative", _read("ui/zimil-v2.js"))

    def test_build_wiring(self) -> None:
        wf = _read(".github/workflows/build-apk.yml")
        self.assertIn("ZimilNative.java", wf)
        self.assertIn("<queries>", wf)
        self.assertIn("networkSecurityConfig", wf)
        self.assertIn("addJavascriptInterface", wf)
        self.assertNotIn("ZimilLiveOverlay.startFromApp(this)", wf)
        self.assertIn("<queries>", _read("android/AndroidManifest.template.xml"))
        self.assertTrue((ROOT / "android/zimil_network_security.xml").exists())


class TestRecord60FreeSms(unittest.TestCase):
    def test_sms_and_email_recovery_services_removed_from_owner_selfedit(self) -> None:
        # Owner self-edit credentials are Termux-only. Regular-user email
        # verification remains in web_app.py, not in this owner reset module.
        src = _read("zimil/ops/selfedit_unlock.py").lower()
        self.assertNotIn("twi" + "lio", src)
        self.assertNotIn("text" + "belt", src)
        self.assertNotIn("_send_sms", src)
        self.assertNotIn("_send_email", src)
        self.assertNotIn("_deliver_code", src)
        self.assertNotIn("owner_phone", src)
        self.assertNotIn("smtp_", src)
        env = _read(".env.example").lower()
        self.assertNotIn("twi" + "lio", env)
        self.assertNotIn("text" + "belt", env)
        self.assertNotIn("owner_reset_email", env)


if __name__ == "__main__":
    unittest.main()
