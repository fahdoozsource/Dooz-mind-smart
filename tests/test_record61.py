"""Record 61 (owner): telegram webhook split out of web_app.py; TRUE
token streaming (provider SSE + hold-back emitter + generate wiring
+ SSE route); far-call (wake word) starts the live overlay and the
ball lives only for the session; live audible cues; HQ project
status (self-check report + Drive freshness + weekly restore test);
read-only developer terminal; design tokens single-sourced."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class _FakeResp:
    """Minimal urlopen response: context manager + line iteration."""

    def __init__(self, lines, blow_after=None):
        self._lines = lines
        self._blow_after = blow_after

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for i, line in enumerate(self._lines):
            if self._blow_after is not None and i == self._blow_after:
                raise RuntimeError("connection reset mid-stream")
            yield line


def _sse(objs, blow_after=None):
    lines = [("data: " + json.dumps(o) + "\n").encode("utf-8") for o in objs]
    lines.append(b"data: [DONE]\n")
    return _FakeResp(lines, blow_after=blow_after)


class TestRecord61Split(unittest.TestCase):
    def test_telegram_webhook_extracted(self) -> None:
        mod = _read("zimil/web/telegram_webhook.py")
        self.assertIn("def handle_telegram_webhook(", mod)
        self.assertIn("_verify_owner_voice_b64", mod)
        self.assertIn("evaluate_wake_intent(txt_tg)", mod)
        web = _read("web_app.py")
        self.assertIn("handle_telegram_webhook as _tgwh61", web)
        self.assertNotIn("convert_audio_to_wav16(_raw", web)


class TestRecord61ProviderStreaming(unittest.TestCase):
    def test_openai_compatible_sse(self) -> None:
        from zimil.providers import router_providers as rp

        chunks = [
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "أهلا "}}]},
            {"choices": [{"delta": {"content": "بالعالم"}}]},
            {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7,
                                      "prompt_tokens_details": {"cached_tokens": 3}}},
        ]
        got = []
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k1"}, clear=False), \
                mock.patch("urllib.request.urlopen", return_value=_sse(chunks)):
            text = rp._stream_openai_compatible(
                "openrouter", "some/model",
                [{"role": "user", "content": "hi"}], "sys", 5, got.append)
        self.assertEqual(text, "أهلا بالعالم")
        self.assertEqual(got, ["أهلا ", "بالعالم"])
        self.assertEqual(rp._USAGE_TLS.last["input_tokens"], 11)
        self.assertEqual(rp._USAGE_TLS.last["cached_tokens"], 3)

    def test_openai_partial_on_midstream_error(self) -> None:
        from zimil.providers import router_providers as rp

        chunks = [{"choices": [{"delta": {"content": "جزء أول "}}]}]
        got = []
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k1"}, clear=False), \
                mock.patch("urllib.request.urlopen", return_value=_sse(chunks, blow_after=1)):
            text = rp._stream_openai_compatible(
                "openrouter", "some/model",
                [{"role": "user", "content": "hi"}], "sys", 5, got.append)
        self.assertEqual(text, "جزء أول")
        self.assertEqual(got, ["جزء أول "])

    def test_gemini_sse(self) -> None:
        from zimil.providers import router_providers as rp

        chunks = [
            {"candidates": [{"content": {"parts": [{"text": "مرحبا "}]}}]},
            {"candidates": [{"content": {"parts": [{"thought": True, "text": "فكرت"},
                                                    {"text": "بك"}]}}],
             "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 9}},
        ]
        got = []
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k1"}, clear=False), \
                mock.patch("urllib.request.urlopen", return_value=_sse(chunks)):
            text, thought = rp._stream_gemini(
                "gemini-2.0-flash", [{"role": "user", "content": "hi"}], "sys",
                "medium", 5, True, got.append)
        self.assertEqual(text, "مرحبا بك")
        self.assertIn("فكرت", thought)
        self.assertEqual(rp._USAGE_TLS.last["output_tokens"], 9)

    def test_anthropic_sse(self) -> None:
        from zimil.providers import router_providers as rp

        chunks = [
            {"type": "message_start", "message": {"usage": {"input_tokens": 13}}},
            {"type": "content_block_delta", "delta": {"text": "أهلا"}},
            {"type": "content_block_delta", "delta": {"text": " بيك"}},
            {"type": "message_delta", "usage": {"output_tokens": 4}},
        ]
        got = []
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k1"}, clear=False), \
                mock.patch("urllib.request.urlopen", return_value=_sse(chunks)):
            text = rp._stream_anthropic(
                "claude-x", [{"role": "user", "content": "hi"}], "sys", 5, got.append)
        self.assertEqual(text, "أهلا بيك")
        self.assertEqual(rp._USAGE_TLS.last["input_tokens"], 13)
        self.assertEqual(rp._USAGE_TLS.last["output_tokens"], 4)


class TestRecord61Emitter(unittest.TestCase):
    def test_holdback_and_flush(self) -> None:
        from zimil.memory.router_memory import _DeltaEmitter

        sent = []
        e = _DeltaEmitter(sent.append)
        e.feed("قصير")
        self.assertEqual(sent, [])
        e.feed("x" * 60)
        e.flush()
        text = "".join(sent)
        self.assertEqual(text, "قصير" + "x" * 60)

    def test_tool_marker_suppressed_even_split(self) -> None:
        from zimil.memory.router_memory import _DeltaEmitter

        sent = []
        e = _DeltaEmitter(sent.append)
        e.feed("تمام هبحث لك <")
        e.feed("<TOOL>>" + '{"name":"x"}' + "باقي مخفي")
        e.flush()
        joined = "".join(sent)
        self.assertNotIn("TOOL", joined)
        self.assertTrue(joined.strip().startswith("تمام هبحث لك"))


class TestRecord61GenerateStreaming(unittest.TestCase):
    def _router(self, td: Path):
        from zimil.memory.router_memory import MemoryStore, ModelRouter, RuntimeConfigStore
        from tools.registry import ToolRegistry

        mem = MemoryStore(td / "mem.sqlite3", td / "log.md")
        rc = RuntimeConfigStore(td / "rt.json")
        rc.update({"active_model": "auto"})
        router = ModelRouter(mem, rc, ToolRegistry())
        router._candidate_models = lambda **kw: ["test-model"]  # type: ignore[attr-defined]
        router._provider_is_configured = lambda prov: True  # type: ignore[attr-defined]
        return router

    def test_generate_streams_final_text(self) -> None:
        from tools.registry import ToolContext

        full = "مرحبا بالعالم هذا رد طويل للبث المباشر في المحادثة اليوم"

        def fake_invoke(model_id, messages, system_prompt, thinking_level,
                        include_thoughts=True, on_delta=None):
            if on_delta is not None:
                on_delta(full[:20])
                on_delta(full[20:])
            return full, ""

        with tempfile.TemporaryDirectory() as td:
            router = self._router(Path(td))
            with mock.patch.object(router, "_invoke_model_once", fake_invoke):
                ctx = ToolContext(source="web", allow_write=False, memory_api=None,
                                  chats_api=None, session_repo="", user_id="owner",
                                  user_role="owner")
                got = []
                res = router.generate(
                    [{"role": "user", "content": "اهلا"}], "اهلا", ctx,
                    allow_cache=False, stream_cb=got.append)
        self.assertIn("مرحبا بالعالم", res["reply"])
        self.assertEqual("".join(got).strip(), full.strip())

    def test_generate_suppresses_tool_syntax(self) -> None:
        from tools.registry import ToolContext

        calls = {"n": 0}
        tool_text = 'هبحث لك عن الطقس <<TOOL>>{"name": "nope_tool", "args": {}}<</TOOL>>'
        final_text = "الطقس النهاردة مشمس وحار على القاهرة طول اليوم بإذن الله"

        def fake_invoke(model_id, messages, system_prompt, thinking_level,
                        include_thoughts=True, on_delta=None):
            calls["n"] += 1
            if calls["n"] == 1:
                if on_delta is not None:
                    on_delta(tool_text[:30])
                    on_delta(tool_text[30:])
                return tool_text, ""
            if on_delta is not None:
                on_delta(final_text)
            return final_text, ""

        with tempfile.TemporaryDirectory() as td:
            router = self._router(Path(td))
            with mock.patch.object(router, "_invoke_model_once", fake_invoke):
                ctx = ToolContext(source="web", allow_write=False, memory_api=None,
                                  chats_api=None, session_repo="", user_id="owner",
                                  user_role="owner")
                got = []
                res = router.generate(
                    [{"role": "user", "content": "الطقس؟"}], "الطقس؟", ctx,
                    allow_cache=False, stream_cb=got.append)
        joined = "".join(got)
        self.assertNotIn("<<TOOL>>", joined)
        self.assertNotIn("nope_tool", joined)
        self.assertIn(final_text[:20], res["reply"])


class TestRecord61SseRoute(unittest.TestCase):
    def test_route_streams_for_owner_only(self) -> None:
        src = _read("zimil/web/v260_routes.py")
        self.assertIn("stream_cb=_on_delta61 if is_owner else None", src)
        self.assertIn('emit("delta", {"text": text})', src)
        self.assertIn('if not is_owner:', src)  # guest slicing preserved


class TestRecord61BallLifecycle(unittest.TestCase):
    def test_wake_starts_live_and_ball_not_autostarted(self) -> None:
        wake = _read("android/ZimilWakeService.template.java")
        self.assertIn("ZimilLiveOverlay.startLive(this)", wake)
        boot = _read("android/ZimilBootReceiver.template.java")
        self.assertNotIn("ZimilLiveOverlay", boot)
        ov = _read("android/ZimilLiveOverlay.template.java")
        self.assertIn("ToneGenerator", ov)
        self.assertIn("beep(ToneGenerator.TONE_PROP_BEEP)", ov)
        self.assertIn("beep(ToneGenerator.TONE_PROP_ACK)", ov)


class TestRecord61ProjectStatus(unittest.TestCase):
    def test_backup_meta_and_staleness(self) -> None:
        from zimil.ops import backup

        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            st = backup.project_backup_status(bdir)
            self.assertTrue(st["stale"])  # never uploaded
            backup.record_project_backup(True, "test.zip", bdir)
            st = backup.project_backup_status(bdir)
            self.assertFalse(st["stale"])
            meta = bdir / backup._PROJECT_META_NAME
            data = json.loads(meta.read_text(encoding="utf-8"))
            data["at"] -= 8 * 86400
            meta.write_text(json.dumps(data), encoding="utf-8")
            st = backup.check_drive_backup_staleness(bdir)
            self.assertTrue(st["stale"])
            self.assertTrue(st.get("alerted_now"))

    def test_weekly_test_skips_when_drive_off(self) -> None:
        from zimil.ops import backup

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(backup, "drive_status", return_value={"configured": False}):
                out = backup.maybe_weekly_restore_test(Path(td))
            self.assertTrue(out.get("skipped"))

    def test_endpoints_wired(self) -> None:
        web = _read("web_app.py")
        for needle in ("/api/hq/project-status", "/api/dev/terminal",
                       "/api/backups/drive-project-now", "start_maintenance_watcher()"):
            self.assertIn(needle, web)
        hq = _read("ui/hq.html")
        self.assertIn("حالة المشروع الشاملة", hq)
        self.assertIn("طرفية المطوّر", hq)


class TestRecord61DevTerminal(unittest.TestCase):
    def test_allowlist_and_rejection(self) -> None:
        from zimil.ops.dev_terminal import run_terminal_command

        out = run_terminal_command("version")
        self.assertIn("ZiMiL", out["output"])
        self.assertEqual(out["cmd"], "version")
        with self.assertRaises(ValueError):
            run_terminal_command("rm -rf /")
        with self.assertRaises(ValueError):
            run_terminal_command("status; rm -rf /")


class TestRecord61DesignTokens(unittest.TestCase):
    def test_hub_tokens_synced_to_app_css(self) -> None:
        pages = _read("ui/zimil-pages.css")
        self.assertIn("--text: #edf7fc", pages)
        self.assertIn("--muted: #9ac3d8", pages)
        self.assertNotIn("#f1f5f9", pages)
        self.assertIn("SINGLE SOURCE", _read("ui/app.css"))


if __name__ == "__main__":
    unittest.main()


class TestTelegramVoiceprintConsent61(unittest.TestCase):
    def test_telegram_voice_autolearning_is_behind_separate_approval(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        source = (root / "zimil/web/telegram_webhook.py").read_text(encoding="utf-8")
        start = source.index('if tg_is_owner and parsed_tg.get("input_type") == "voice"')
        end = source.index("conf_tg =", start)
        block = source[start:end]
        self.assertIn('get_settings(_voice_uid)', block)
        self.assertIn('_voice_settings.get("approved")', block)
        self.assertLess(block.index('_voice_settings.get("approved")'), block.index("app_state.voice.enroll("))

    def test_owner_ui_explains_and_requests_independent_voiceprint_opt_in(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        html = (root / "ui/index.html").read_text(encoding="utf-8")
        js = (root / "ui/app.js").read_text(encoding="utf-8")
        self.assertIn('id="owner-voiceprint-consent"', html)
        self.assertIn("موافقة منفصلة عن موافقة تدريب الصوت العام", html)
        self.assertIn("fetch('/api/voice/approve'", js)
        self.assertIn("bioState.voiceConsentApproved", js)
        self.assertIn('id="owner-voiceprint-revoke-btn"', html)
        self.assertIn("fetch('/api/voice/revoke'", js)
