"""Record 37 tests: tool-call leak elimination (variant spellings, nested
JSON, cut-off calls), transient provider retry before failover (Gemini
503/504, connection resets), key pool organizer status, pasted-secret
redaction + warning rule, full self-inspection, security scan with safe
auto-fix, video research scoring, Egyptian own-voice TTS styles, strict
seeds 18+19, hub-tab hardening + TTS save wiring in the UI sources."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class TestToolLeak37(unittest.TestCase):
    def test_extract_variants(self) -> None:
        from zimil.providers.router_providers import _extract_tool_call

        self.assertEqual(
            _extract_tool_call('أهلاً TOOL>>{"name":"file_read","args":{"path":"CONTIN"}}</TOOL> تمام'),
            {"name": "file_read", "args": {"path": "CONTIN"}},
        )
        self.assertEqual(
            _extract_tool_call('x <<TOOL>>{"name":"web_search","args":{"q":"طويل","n":3}}<</TOOL>> y'),
            {"name": "web_search", "args": {"q": "طويل", "n": 3}},
        )
        # Nested braces + brace inside a string value.
        got = _extract_tool_call('x <TOOL>{"name":"t","args":{"a":{"b":[1,2]},"c":"}py"}}</TOOL> y')
        self.assertEqual(got["args"]["c"], "}py")
        # Trailing comma repaired.
        self.assertEqual(
            _extract_tool_call('x TOOL>>{"name":"t","args":{},} y'),
            {"name": "t", "args": {}},
        )
        self.assertIsNone(_extract_tool_call("plain answer, no tools"))
        self.assertIsNone(_extract_tool_call('broken TOOL>>{"name":"t","args":{"a":'))

    def test_strip_remnants_never_leaks(self) -> None:
        from zimil.core.router_text_utils import sanitize_output, strip_tool_remnants

        cases = [
            'قبل <<TOOL>>{"name":"t","args":{}}<</TOOL>> بعد',
            'x TOOL>>{"name":"file_read","args":{"path":"CONTINUITY.md"}}</TOOL> y',
            'مكسور TOOL>>{"name":"t","args":{"a":',
            'قبل <<TOOL>>{"name":"t","args":{}}<</TOOL>> وسط <<TOOL>>{"name":"u","args":{}}<</TOOL>> آخر',
        ]
        for c in cases:
            out = strip_tool_remnants(c)
            self.assertNotIn("TOOL", out, c)
            self.assertNotIn(">>{", out, c)
            self.assertNotIn('"name"', out, c)
        self.assertIn("بعد", strip_tool_remnants(cases[0]))
        self.assertIn("وسط", strip_tool_remnants(cases[3]))
        self.assertIn("آخر", strip_tool_remnants(cases[3]))
        # sanitize_output integrates the strip (final user-visible reply path).
        self.assertEqual(sanitize_output(cases[1]), "x  y")

    def test_clean_text_untouched(self) -> None:
        from zimil.core.router_text_utils import strip_tool_remnants

        txt = "شرح عن الأدوات واستدعاء <<TOOLS>> بشكل عام بدون تنفيذ"
        # <<TOOLS>> (plural, prose) is not a call marker for the singular tool.
        self.assertEqual(strip_tool_remnants(txt), txt)


class TestTransientRetry37(unittest.TestCase):
    def test_transient_classification(self) -> None:
        from zimil.providers.router_providers import _is_transient_text

        for msg in (
            "HTTP 503: model is experiencing high demand",
            "504 DEADLINE_EXCEEDED",
            "Errno 104 Connection reset by peer",
            "request timed out after 45s",
            "UNAVAILABLE: temporarily unavailable",
        ):
            self.assertTrue(_is_transient_text(msg), msg)
        self.assertFalse(_is_transient_text("HTTP 400 bad request: invalid argument"))
        self.assertFalse(_is_transient_text("model not found"))

    def _pool_env(self):
        return mock.patch.dict(
            os.environ,
            {"TESTPOOL_API_KEY": "key-alpha-1111", "TESTPOOL_API_KEY_2": "key-beta-2222"},
            clear=False,
        )

    def test_transient_same_key_retry_then_success(self) -> None:
        from zimil.providers import router_providers as rp

        rp._KEY_COOLDOWN.clear()
        calls = {"n": 0}

        def flaky(_key: str) -> str:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("HTTP 503 high demand")
            return "ok"

        with self._pool_env():
            with mock.patch.object(rp.time, "sleep", lambda *_a: None):
                out = rp._pool_call("testpool", "TESTPOOL_API_KEY", flaky)
        self.assertEqual(out, "ok")
        self.assertEqual(calls["n"], 2)  # one quick same-key retry

    def test_quota_cools_key_and_rotates(self) -> None:
        from zimil.providers import router_providers as rp

        rp._KEY_COOLDOWN.clear()
        rp._KEY_CURSOR.clear()

        def by_key(k: str) -> str:
            if k.endswith("1111"):
                raise RuntimeError("429 quota exceeded")
            return "second-key"

        with self._pool_env():
            out = rp._pool_call("testpool", "TESTPOOL_API_KEY", by_key)
        self.assertEqual(out, "second-key")
        self.assertGreater(rp._KEY_COOLDOWN.get("testpool:key-alpha-1111", 0), 0)

    def test_key_pool_status_masks_secrets(self) -> None:
        from zimil.providers import router_providers as rp

        rp._KEY_COOLDOWN.clear()
        with self._pool_env():
            st = rp.key_pool_status()
        blob = json.dumps(st, ensure_ascii=False)
        self.assertNotIn("key-alpha-1111", blob)
        self.assertNotIn("key-beta-2222", blob)
        self.assertEqual(st["providers"]["gemini"]["env_base"], "GEMINI_API_KEY")
        self.assertIn("deepseek", st["providers"])


class TestPastedSecretGuard37(unittest.TestCase):
    def test_redaction_variants(self) -> None:
        from web_app import _redact_pasted_secrets

        # Fake secrets are assembled at runtime so no key-shaped literal ever
        # sits in the source (push-protection secret scanning stays green).
        fake_sk = "sk-" + "proj" + "AbCdEfGhIjKlMnOpQrStUvWx"
        fake_gh = "ghp" + "_" + "1234567890abcdefghijABCD"
        fake_ai = "AIza" + "SyD1234567890abcdefghijklmnopqrstu"
        cases = [
            f"خد المفتاح {fake_sk}",
            f"token {fake_gh}",
            f"GEMINI_API_KEY={fake_ai}",
            "password: SuperSecret99xyz",
            "Authorization Bearer abcdef0123456789token",
            "-----BEGIN PRIVATE KEY-----",
        ]
        for c in cases:
            out, n = _redact_pasted_secrets(c)
            self.assertGreaterEqual(n, 1, c)
            self.assertNotIn("AbCdEfGh", out)
            self.assertNotIn("abcdefghijABCD", out)
            self.assertNotIn("SyD12345", out)
            self.assertNotIn("SuperSecret99", out)
            self.assertNotIn("abcdef0123", out)
            self.assertNotIn("BEGIN PRIVATE", out)

    def test_normal_text_untouched(self) -> None:
        from web_app import _redact_pasted_secrets

        txt = "اشرح لي البايثون والمفاتيح العامة في التشفير بشكل مبسط"
        out, n = _redact_pasted_secrets(txt)
        self.assertEqual(n, 0)
        self.assertEqual(out, txt)

    def test_warning_text_exists(self) -> None:
        from web_app import _KEY_WARNING_TEXT

        self.assertIn("تنبيه أمني", _KEY_WARNING_TEXT)
        self.assertIn(".env", _KEY_WARNING_TEXT)


class TestInspectSecurity37(unittest.TestCase):
    def test_self_inspect_finds_syntax_and_duplicates(self) -> None:
        from zimil.ops.inspect_security import run_self_inspect

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "good.py").write_text("def a():\n    return 1\n\ndef a():\n    return 2\n", encoding="utf-8")
            (root / "bad.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
            res = run_self_inspect(root)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["syntax_errors"]), 1)
        self.assertEqual(len(res["duplicate_definitions"]), 1)
        self.assertEqual(res["duplicate_definitions"][0]["name"], "a")

    def test_security_scan_finds_secret_and_autofixes_gitignore(self) -> None:
        from zimil.ops.inspect_security import run_security_scan

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fake_key = "sk-" + "proj" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
            (root / "app.py").write_text(f'KEY = "{fake_key}"\n', encoding="utf-8")
            (root / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            res = run_security_scan(root, auto_fix=True)
            gi = (root / ".gitignore").read_text(encoding="utf-8")
        crits = [f for f in res["findings"] if f["severity"] == "critical"]
        self.assertTrue(crits, res["findings"])
        self.assertIn(".env", gi)
        self.assertTrue(any(".gitignore" in x for x in res["auto_fixed"]))
        self.assertGreaterEqual(res["counts"]["critical"], 1)

    def test_security_scan_placeholder_ignored(self) -> None:
        from zimil.ops.inspect_security import run_security_scan

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text('KEY = "sk-your-api-key-here-example"\n', encoding="utf-8")
            res = run_security_scan(root, auto_fix=False)
        secret_hits = [f for f in res["findings"] if "سرّ محتمل" in f["title"]]
        self.assertEqual(secret_hits, [])


class TestVideoAndTools37(unittest.TestCase):
    def test_video_score_ordering(self) -> None:
        from tools.builtin import _video_score

        rich = _video_score(10_000, 1_500, 600, True)
        plain = _video_score(50_000, 10, 0, False)
        self.assertGreater(rich, plain)
        self.assertEqual(_video_score(100, 0, 0, False), 100)
        self.assertEqual(_video_score(100, 0, 0, True), 125)

    def test_new_tools_registered(self) -> None:
        from tools.builtin import register_builtin_tools
        from tools.registry import ToolRegistry

        reg = ToolRegistry()
        register_builtin_tools(reg)
        names = {str(t.get("name") or "") for t in reg.list_tools()}
        for expected in ("video_research", "self_inspect", "security_scan", "key_status"):
            self.assertIn(expected, names)
        self.assertEqual(len(names), 62)  # 52: +humanlike_check/browser_check/project_review  # 51: +agent_move  # 50: +project_preview  # 39: +sandbox_profiles/credential/knowledge/router

    def test_owner_gates(self) -> None:
        from tools.builtin import _tool_key_status, _tool_security_scan, _tool_self_inspect
        from tools.registry import ToolContext

        ctx = ToolContext(user_id="u1", user_role="user", chat_id="c1")
        for handler in (_tool_self_inspect, _tool_security_scan, _tool_key_status):
            res = handler({}, ctx)
            self.assertFalse(res.get("ok", True), handler.__name__)


class TestVoiceAndSeeds37(unittest.TestCase):
    def test_egyptian_tts_styles(self) -> None:
        from zimil.core import config as config

        self.assertIn("egyptian_authentic", config.DEFAULT_TTS_STYLES)
        self.assertIn("zimil_voice", config.DEFAULT_TTS_STYLES)
        self.assertIn("Egyptian", config.DEFAULT_TTS_STYLES["egyptian_authentic"])
        self.assertIn("ZiMiL", config.DEFAULT_TTS_STYLES["zimil_voice"])

    def test_strict_seeds_18_and_19(self) -> None:
        from zimil.web.rules_guard import RulesStore

        with tempfile.TemporaryDirectory() as td:
            store = RulesStore(Path(td) / "rules.sqlite3")
            store.ensure_defaults()
            titles = {str(r.get("title") or "") for r in store.list_rules(include_deleted=True)}
        self.assertTrue(any("تحذير فوري عند إرسال مفتاح" in t for t in titles))
        self.assertTrue(any("الدفاع السيبراني ذاتي" in t for t in titles))
        self.assertGreaterEqual(len(titles), 19)

    def test_owner_lessons_seeded_sources(self) -> None:
        src = (ROOT / "web_app.py").read_text(encoding="utf-8")
        self.assertIn("قاموس اللهجة المصرية", src)
        self.assertIn("الأمن السيبراني: دفاع زميل عن نفسه", src)
        self.assertIn("Record 37", src)


class TestUiWiring37(unittest.TestCase):
    def test_hub_hardening_and_tts_save(self) -> None:
        v2 = (ROOT / "ui" / "zimil-v2.js").read_text(encoding="utf-8")
        self.assertIn("async function _renderHubTabInner", v2)
        self.assertIn("async function renderHubTab", v2)
        self.assertIn("z37-retry", v2)
        self.assertIn("hubTabsBar.addEventListener", v2)
        self.assertIn("btn-drive-latest", v2)
        self.assertIn("zaud-inspect", v2)
        self.assertIn("zaud-security", v2)
        self.assertIn("tab === 'keys'", v2)
        self.assertIn("decodeSafe(x.source_url)", v2)
        self.assertNotIn('onclick="window.zimilDriveLatest', (ROOT / "ui" / "index.html").read_text(encoding="utf-8"))

        appjs = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn("saveTtsNow", appjs)
        self.assertIn("tts-save-btn", appjs)

        idx = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="tts-save-btn"', idx)
        self.assertIn('value="zimil_voice"', idx)
        self.assertIn('value="egyptian_authentic"', idx)
        self.assertIn('data-ztab="keys"', idx)
        self.assertIn('id="btn-archivist-open"', idx)
        self.assertIn('id="btn-hunter-open"', idx)

        sw = (ROOT / "ui" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("offline-navigation", sw)

        css = (ROOT / "ui" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".wrap-any", css)
        self.assertIn("#modal-zimil-hub .modal-card", css)


if __name__ == "__main__":
    unittest.main(verbosity=2)
