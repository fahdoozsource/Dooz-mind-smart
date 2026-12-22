"""Integration tests for web_app.py HTTP/SSE server."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import config
from web_app import create_server


_ISOLATED_ENV = {
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GROQ_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "OLLAMA_BASE_URL": "",
    "DOOZ_ACCESS_TOKEN": "",
    "GITHUB_TOKEN": "",
}


class TestWebAppServer(unittest.TestCase):
    def setUp(self) -> None:
        env_patch = mock.patch.dict("os.environ", _ISOLATED_ENV, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.server, self.state = create_server(host="127.0.0.1", port=0, data_dir=Path(self.tmp.name), load_env=False)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8"), resp.headers
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read().decode("utf-8"), exc.headers
            finally:
                exc.close()

    def _req_bytes(self, path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read(), exc.headers
            finally:
                exc.close()

    def test_static_and_health_endpoints(self) -> None:
        status, html, hdrs = self._req("/")
        self.assertEqual(status, 200)
        self.assertIn("Dooz Mind Smart", html)
        self.assertIn('placeholder="اكتب رسالتك"', html)
        self.assertNotIn("نطق مصري", html)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))

        status, svg, _ = self._req("/icon.svg")
        self.assertEqual(status, 200)
        self.assertIn("<svg", svg)

        status, manifest_raw, _ = self._req("/manifest.json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(manifest_raw)["display"], "standalone")

        status, health_raw, _ = self._req("/health/mind")
        self.assertEqual(status, 200)
        health = json.loads(health_raw)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["version"], "2.4.1")
        self.assertIn("tools_count", health)
        self.assertIn("verified_lessons", health)
        self.assertIn("pending_lessons", health)
        self.assertIn("include_thoughts", health)
        self.assertIn("خطوات التفكير", html)
        self.assertIn("بانتظار الاعتماد", html)
        self.assertIn("تصدير الذاكرة", html)
        self.assertIn("owner-mem-panel", html)
        self.assertIn("استيراد JSON", html)
        self.assertIn("تصدير JSON", html)
        self.assertIn("mem-filter-kind", html)
        self.assertIn('placeholder="وسوم..."', html)
        # Regression check: stopSpeaking must clear handlers before removing src (no double-voice echo)
        self.assertIn("oldAudio.onerror = null;", html)
        self.assertIn("oldAudio.removeAttribute('src');", html)
        self.assertNotIn("activeAudio.src = '';", html)
        self.assertIn("ttsSeq", html)

    def test_chat_lifecycle_and_sse_stream(self) -> None:
        status, raw, _ = self._req("/chat", "POST", {"prompt": "/calc 2**3**2"})
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertIn("512", data["reply"])

        status, sse, hdrs = self._req("/chat/stream", "POST", {"prompt": "مرحبا"})
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream", hdrs.get("Content-Type", ""))
        self.assertIn("event: delta", sse)
        self.assertIn("event: done", sse)

        # Save chat and open a new session
        status, new_raw, _ = self._req("/api/chats/new", "POST", {"title": "جلسة اختبار"})
        self.assertEqual(status, 200)
        chats_data = json.loads(new_raw)
        self.assertEqual(len(chats_data["chats"]), 2)

        # Export Markdown
        first_id = chats_data["chats"][1]["id"]
        status, md, _ = self._req(f"/api/chats/export?id={first_id}")
        self.assertEqual(status, 200)
        self.assertIn("512", md)

    def test_models_tools_memory_and_github_routes(self) -> None:
        status, models_raw, _ = self._req("/api/models")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(json.loads(models_raw)["models"]), 3)

        status, add_raw, _ = self._req("/api/models", "POST", {"add_model": "groq/llama-3.3-70b"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(add_raw)["active_model"], "groq/llama-3.3-70b")

        status, tools_raw, _ = self._req("/api/tools")
        self.assertEqual(status, 200)
        tool_names = [t["name"] for t in json.loads(tools_raw)["tools"]]
        self.assertIn("calc_eval", tool_names)
        self.assertIn("github_status", tool_names)

        status, run_raw, _ = self._req("/api/tools/run", "POST", {"name": "calc_eval", "args": {"expression": "sqrt(81)"}})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(run_raw)["result"], 9)

        status, mem_raw, _ = self._req(
            "/api/memory",
            "POST",
            {"title": "درس اختبار", "root_cause": "سبب", "fix": "حل عملي"},
        )
        self.assertEqual(status, 200)
        lesson_id = json.loads(mem_raw)["items"][0]["id"]

        status, del_raw, _ = self._req(f"/api/memory?id={lesson_id}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(del_raw)["ok"])

        status, gh_raw, _ = self._req("/api/github/status")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(gh_raw)["ok"])

        status, link_raw, _ = self._req("/api/github/link", "POST", {"repo": "https://github.com/fahdoozsource/dooz-fix-phone"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(link_raw)["github_repo"], "fahdoozsource/dooz-fix-phone")

        status, gh2_raw, _ = self._req("/api/github/status")
        self.assertEqual(json.loads(gh2_raw)["linked_repo"], "fahdoozsource/dooz-fix-phone")

        status, bad_link, _ = self._req("/api/github/link", "POST", {"repo": "invalid"})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(bad_link)["ok"])

    def test_tts_route_fallback_and_wav_output(self) -> None:
        # Without GEMINI_API_KEY, returns 503 with fallback flag cleanly.
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
            status, raw, _ = self._req("/api/tts", "POST", {"text": "مرحباً فهد"})
            self.assertEqual(status, 503)
            self.assertTrue(json.loads(raw)["fallback"])

        # With mocked Gemini TTS WAV synthesis, returns raw audio/wav bytes.
        fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt "
        with mock.patch(
            "web_app.synthesize_tts_gemini",
            return_value=(fake_wav, "audio/wav", {"model": "gemini-3.8-flash-lite-tts", "voice": "Kore", "style": "msa_modern"}),
        ):
            status, body_bytes, hdrs = self._req_bytes("/api/tts", "POST", {"text": "اختبار الصوت العربي"})
            self.assertEqual(status, 200)
            self.assertEqual(body_bytes, fake_wav)
            self.assertIn("audio/wav", hdrs.get("Content-Type", ""))
            self.assertEqual(hdrs.get("X-Dooz-TTS-Voice"), "Kore")

    def test_validation_and_directive_loaded(self) -> None:
        status, _, _ = self._req("/chat", "POST", {"prompt": "   "})
        self.assertEqual(status, 400)

        status, settings_raw, _ = self._req("/api/settings")
        self.assertEqual(status, 200)
        settings = json.loads(settings_raw)
        self.assertIn("بوابة التحقق قبل الرد", settings["system_directive"])

        # Oversized Content-Length must return 413 cleanly
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("POST", "/chat")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(config.MAX_REQUEST_BYTES + 100))
        conn.endheaders()
        resp = conn.getresponse()
        self.assertEqual(resp.status, 413)
        conn.close()

    def test_v23_memory_verify_export_auto_and_thinking(self) -> None:
        # 'auto' model reports configured=True when a live key exists, False otherwise.
        with mock.patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "", "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "ANTHROPIC_API_KEY": "", "OLLAMA_BASE_URL": ""},
            clear=False,
        ):
            status, m_raw, _ = self._req("/api/models")
            self.assertEqual(status, 200)
            auto_off = next(m for m in json.loads(m_raw)["models"] if m["id"] == "auto")
            self.assertFalse(auto_off["configured"])

        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "dummy-live"}, clear=False):
            status, m_raw2, _ = self._req("/api/models")
            self.assertEqual(status, 200)
            auto_on = next(m for m in json.loads(m_raw2)["models"] if m["id"] == "auto")
            self.assertTrue(auto_on["configured"])

        # Candidate memory -> filter -> verify -> export
        status, add_raw, _ = self._req(
            "/api/memory",
            "POST",
            {"title": "درس مقترح", "root_cause": "سبب", "fix": "حل", "status": "candidate", "source_model": "gemini-3.8-flash"},
        )
        self.assertEqual(status, 200)
        stats = json.loads(add_raw)["stats"]
        self.assertEqual(stats["candidates"], 1)
        self.assertEqual(stats["verified"], 0)

        status, cand_raw, _ = self._req("/api/memory?status=candidate")
        cand_items = json.loads(cand_raw)["items"]
        self.assertEqual(len(cand_items), 1)
        cid = cand_items[0]["id"]

        status, ver_raw, _ = self._req("/api/memory?status=verified")
        self.assertEqual(len(json.loads(ver_raw)["items"]), 0)

        status, bad_v, _ = self._req("/api/memory/verify", "POST", {"id": "abc"})
        self.assertEqual(status, 400)
        status, miss_v, _ = self._req("/api/memory/verify", "POST", {"id": 999999})
        self.assertEqual(status, 404)

        status, ok_v, _ = self._req("/api/memory/verify", "POST", {"id": cid})
        self.assertEqual(status, 200)
        ok_data = json.loads(ok_v)
        self.assertTrue(ok_data["ok"])
        self.assertEqual(ok_data["stats"]["verified"], 1)
        self.assertEqual(ok_data["stats"]["candidates"], 0)

        status, exp_raw, exp_hdrs = self._req("/api/memory/export")
        self.assertEqual(status, 200)
        self.assertIn("dooz-memory.json", exp_hdrs.get("Content-Disposition", ""))
        exported = json.loads(exp_raw)
        self.assertEqual(len(exported["verified"]), 1)

        # Toggle include_thoughts in /api/settings
        status, s_raw, _ = self._req("/api/settings", "POST", {"include_thoughts": False})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(s_raw)["include_thoughts"])
        status, s2_raw, _ = self._req("/api/settings", "POST", {"include_thoughts": True})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(s2_raw)["include_thoughts"])

        # /chat and /chat/stream pass through thinking, routing_reason, learned_candidates
        fake_res = {
            "reply": "الرد النهائي",
            "model": "gemini-3.8-flash",
            "source": "gemini",
            "cached": False,
            "latency_ms": 120,
            "tools_used": [],
            "thinking": "فكرت أولاً ثم تحققت",
            "routing_reason": "deep: code/analysis",
            "learned_candidates": 1,
        }
        with mock.patch.object(self.state.router, "generate", return_value=fake_res):
            status, chat_raw, _ = self._req("/chat", "POST", {"prompt": "راجع هذا الكود"})
            self.assertEqual(status, 200)
            c_meta = json.loads(chat_raw)["meta"]
            self.assertEqual(c_meta["thinking"], "فكرت أولاً ثم تحققت")
            self.assertEqual(c_meta["routing_reason"], "deep: code/analysis")
            self.assertEqual(c_meta["learned_candidates"], 1)

            status, sse_raw, _ = self._req("/chat/stream", "POST", {"prompt": "راجع هذا الكود"})
            self.assertEqual(status, 200)
            self.assertIn("event: thinking", sse_raw)
            self.assertIn("فكرت أولاً ثم تحققت", sse_raw)
            self.assertIn("deep: code/analysis", sse_raw)

    def test_v24_import_tags_inline_panel_and_owner_gating(self) -> None:
        # Save a verified lesson with category & tags
        status, m_raw, _ = self._req(
            "/api/memory",
            "POST",
            {"kind": "github", "title": "قراءة المستودعات", "root_cause": "رابط", "fix": "github_read_file", "tags": "github,read-only"},
        )
        self.assertEqual(status, 200)
        self.assertIn("github", json.loads(m_raw)["tags"])

        # Filter by kind & tag
        status, f_raw, _ = self._req("/api/memory?kind=github&tag=read-only")
        self.assertEqual(status, 200)
        f_data = json.loads(f_raw)
        self.assertTrue(f_data["is_owner"])
        self.assertEqual(len(f_data["items"]), 1)
        self.assertEqual(f_data["items"][0]["tags"], "github,read-only")
        self.assertTrue(any(c["id"] == "security" for c in f_data["categories"]))

        # Import JSON lessons -> forced into candidate queue!
        status, imp_raw, _ = self._req(
            "/api/memory/import",
            "POST",
            {
                "verified": [
                    {
                        "kind": "bug",
                        "title": "عزل الاختبارات عن .env",
                        "root_cause": "اتصال شبكي حي في Termux",
                        "fix": "load_env=False في الاختبارات",
                        "status": "verified",
                        "confidence": 1.0,
                        "tags": ["termux", "tests"],
                    }
                ]
            },
        )
        self.assertEqual(status, 200)
        imp_data = json.loads(imp_raw)
        self.assertEqual(imp_data["imported"], 1)
        self.assertEqual(imp_data["stats"]["candidates"], 1)
        self.assertEqual(imp_data["stats"]["verified"], 1)

        # Bad import payload returns 400
        status, bad_imp, _ = self._req("/api/memory/import", "POST", {"items": []})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(bad_imp)["ok"])

        # Export includes categories & tags
        status, exp_raw, _ = self._req("/api/memory/export")
        self.assertEqual(status, 200)
        exp = json.loads(exp_raw)
        self.assertIn("categories", exp)
        self.assertEqual(exp["candidates"][0]["tags"], "termux,tests")

        # Simulate non-owner remote visitor (no token, non-local IP): cannot see candidates or mutate!
        cand_id = exp["candidates"][0]["id"]
        with mock.patch.object(self.server.RequestHandlerClass, "_is_local_or_authed", return_value=False):
            status, rem_raw, _ = self._req("/api/memory?status=candidate")
            self.assertEqual(status, 200)
            rem = json.loads(rem_raw)
            self.assertFalse(rem["is_owner"])
            self.assertTrue(all(item["status"] == "verified" for item in rem["items"]))

            status, v_forb, _ = self._req("/api/memory/verify", "POST", {"id": cand_id})
            self.assertEqual(status, 403)
            status, i_forb, _ = self._req("/api/memory/import", "POST", {"items": [{"title": "x", "fix": "y"}]})
            self.assertEqual(status, 403)
            status, e_forb, _ = self._req("/api/memory/export")
            self.assertEqual(status, 403)
            status, d_forb, _ = self._req(f"/api/memory?id={cand_id}", "DELETE")
            self.assertEqual(status, 403)

    def test_access_token_auth_protection(self) -> None:
        with mock.patch.dict("os.environ", {"DOOZ_ACCESS_TOKEN": "secret-token-123"}, clear=False):
            status, _, _ = self._req("/api/chats")
            self.assertEqual(status, 401)
            status, _, _ = self._req("/api/chats", headers={"Authorization": "Bearer secret-token-123"})
            self.assertEqual(status, 200)
            # /health/mind remains accessible for uptime probes
            status, _, _ = self._req("/health/mind")
            self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
