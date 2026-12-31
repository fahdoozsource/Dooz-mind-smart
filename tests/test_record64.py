"""Record 64 — owner orders: alerts never cover the screen (small top
toasts), voice root fixes (one resolution everywhere + speech lock +
pinned browser/Android voices), ZiMiL's built-in Claude-style deep
audit (static + JS runtime smoke + Docker coverage + HQ + chat)."""
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("DOOZ_DATA_DIR", tempfile.mkdtemp(prefix="dooz-r64-"))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestRecord64TopToasts(unittest.TestCase):
    def test_both_toasts_are_top_strips(self):
        css = _read("ui/app.css")
        self.assertIn("top: calc(10px + env(safe-area-inset-top", css)
        self.assertNotIn("bottom: 84px", css)

    def test_toasts_clamped(self):
        css = _read("ui/app.css")
        self.assertIn("max-width: min(94vw, 560px)", css)
        self.assertIn("max-height: 3.4em", css)


class TestRecord64VoiceRoots(unittest.TestCase):
    def test_js_defaults_defer_to_server_settings(self):
        app = _read("ui/app.js")
        self.assertIn("ttsVoice: '',", app)
        self.assertNotIn("ttsVoice: 'Kore'", app)
        self.assertIn('cfg.get("tts_voice")', _read("web_app.py"))

    def test_cross_engine_speech_lock(self):
        app = _read("ui/app.js")
        v2 = _read("ui/zimil-v2.js")
        self.assertIn("zimilStopAllSpeech", app)
        self.assertIn("zimilStopLiveSpeech", app)
        self.assertIn("window.zimilStopLiveSpeech =", v2)
        self.assertIn("zimilStopChatSpeech", v2)

    def test_browser_voice_pinned_once(self):
        app = _read("ui/app.js")
        self.assertIn("pickBrowserVoice", app)
        self.assertIn("zimil_browser_voice_", app)
        self.assertIn("voiceschanged", app)

    def test_no_nonexistent_android_color_constant(self):
        # The first real APK build (2.9.1) caught Color.TRANSLUCENT —
        # a constant that does not exist in android.graphics.Color.
        for tpl in (ROOT / "android").glob("*.java"):
            self.assertNotIn("Color.TRANSLUCENT", tpl.read_text(encoding="utf-8"), tpl.name)

    def test_android_overlay_voice_pinned_and_stops(self):
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn("setVoice(chosen)", ov)
        self.assertIn("tts.stop()", ov)


class TestRecord64DeepAudit(unittest.TestCase):
    def test_harness_catches_scope_bug(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        with tempfile.TemporaryDirectory() as td:
            broken = pathlib.Path(td) / "broken.js"
            broken.write_text(
                "(function(){ async function api(u){return {};} api('/x'); })();\napi('/api/goals');\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [node, str(ROOT / "scripts" / "js_runtime_smoke.js"), str(broken)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertIn("RUNTIME-ERROR", proc.stdout)
            self.assertIn("api is not defined", proc.stdout)

    def test_deep_audit_report_shape(self):
        from zimil.ops.inspect_security import run_deep_audit

        rep = run_deep_audit()
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["summary_ar"])
        self.assertTrue(rep["strengths_ar"])
        self.assertIn("critical", rep["counts"])
        self.assertGreater(rep["checks"]["test_count"], 500)
        # The repo must stay clean of the exact bug classes Claude
        # found externally: Docker coverage, JS runtime, secrets.
        self.assertEqual(rep["counts"]["critical"], 0, rep["issues"][:3])
        self.assertEqual(rep["counts"]["high"], 0, rep["issues"][:3])

    def test_deep_audit_wired_everywhere(self):
        self.assertIn("run_deep_audit", _read("zimil/ops/inspect_security.py"))
        self.assertIn("/api/hq/deep-audit", _read("web_app.py"))
        hq = _read("ui/hq.html")
        self.assertIn("deepAuditBtn", hq)
        self.assertIn("فحص شامل زي كلود", hq)
        self.assertIn("js_runtime_smoke", _read(".github/workflows/ci.yml"))

    def test_chat_intent_runs_audit_owner_only(self):
        from zimil.web.unified_commands import handle_unified_command

        with tempfile.TemporaryDirectory() as td:
            db = pathlib.Path(td) / "m.sqlite3"
            r = handle_unified_command("افحص المشروع كله وقولي عيوبك ومميزاتك", db_path=db, channel="web", is_owner=True)
            self.assertIsNotNone(r)
            self.assertEqual(r.get("command"), "deep-audit")
            self.assertIn("المميزات", r["reply"])
            rg = handle_unified_command("افحص المشروع", db_path=db, channel="web", is_owner=False)
            self.assertTrue(rg is None or rg.get("command") != "deep-audit")


if __name__ == "__main__":
    unittest.main(verbosity=2)
