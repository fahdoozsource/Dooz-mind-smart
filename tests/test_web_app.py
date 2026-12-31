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

import zimil.core.config as config
from web_app import _resolve_trusted_client_ip, create_server


_ISOLATED_ENV = {
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GROQ_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "OLLAMA_BASE_URL": "",
    "DOOZ_ACCESS_TOKEN": "",
    "GITHUB_TOKEN": "",
    "ZIMIL_TRUSTED_PROXY_CIDRS": "127.0.0.1/32",
}


class TestTrustedProxyClientIp(unittest.TestCase):
    def test_forwarded_ip_requires_an_allowlisted_proxy_peer(self) -> None:
        # A public/direct client can spoof both Cloudflare headers; ignore them
        # unless the actual TCP peer belongs to an explicitly trusted CIDR.
        self.assertEqual(
            _resolve_trusted_client_ip("203.0.113.10", "fake-ray", "198.51.100.7", ""),
            "203.0.113.10",
        )
        self.assertEqual(
            _resolve_trusted_client_ip("203.0.113.10", "fake-ray", "198.51.100.7", "10.0.0.0/8"),
            "203.0.113.10",
        )

    def test_forwarded_ip_is_used_for_allowlisted_proxy(self) -> None:
        self.assertEqual(
            _resolve_trusted_client_ip("10.0.0.2", "cloudflare-ray", "198.51.100.7", "10.0.0.0/8"),
            "198.51.100.7",
        )

    def test_invalid_forwarded_ip_falls_back_to_peer(self) -> None:
        self.assertEqual(
            _resolve_trusted_client_ip("10.0.0.2", "cloudflare-ray", "not-an-ip", "10.0.0.0/8"),
            "10.0.0.2",
        )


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
        self.assertIn("ZiMiL", html)
        self.assertIn('placeholder="اكتب رسالتك"', html)
        self.assertIn('id="btn-plus-menu"', html)
        self.assertIn('id="btn-top-menu"', html)
        self.assertIn('id="composer-action-sheet"', html)
        self.assertIn('id="btn-preview-user"', html)
        self.assertIn('id="preview-mode-bar"', html)
        self.assertIn('id="btn-open-tools-catalog"', html)
        self.assertIn('id="drawer-tools-catalog"', html)
        self.assertIn('id="owner-update-btn"', html)
        self.assertIn('id="auth-token-details"', html)
        self.assertNotIn('id="calc-run-btn"', html)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/zimil-v2.js", timeout=5) as rjs:
            v2_js = rjs.read().decode("utf-8")
        self.assertIn("if (m) m.classList.add('open');", v2_js)
        self.assertNotIn("if (m) m.classList.add('show');", html)
        self.assertIn('id="media-local-btn"', html)
        self.assertIn('id="media-yt-btn"', html)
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
        self.assertEqual(health["version"], "2.8.4")
        self.assertIn("tools_count", health)
        self.assertGreaterEqual(health["tools_count"], 13)
        self.assertIn("verified_lessons", health)
        self.assertIn("pending_lessons", health)
        self.assertIn("stale_lessons", health)
        self.assertIn("auth_setup_required", health)
        self.assertIn("include_thoughts", health)
        self.assertIn("خطوات التفكير", html)
        self.assertIn("بانتظار الاعتماد", html)
        self.assertIn("تصدير الذاكرة", html)
        self.assertIn("owner-mem-panel", html)
        self.assertIn("استيراد JSON", html)
        self.assertIn("تصدير JSON", html)
        self.assertIn("mem-filter-kind", html)
        self.assertIn("btn-session-repo", html)
        self.assertIn("drawer-usage", html)
        self.assertIn("mem-tab-stale", html)
        self.assertIn("mem-backup-card", html)
        self.assertIn("settings-auth-card", html)
        self.assertIn('placeholder="وسوم..."', html)
        # Regression check: stopSpeaking must clear handlers before removing src (no double-voice echo)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/app.js", timeout=5) as rjs2:
            app_js_src = rjs2.read().decode("utf-8")
        self.assertIn("oldAudio.onerror = null;", app_js_src)
        self.assertIn("oldAudio.removeAttribute('src');", app_js_src)
        self.assertNotIn("activeAudio.src = '';", app_js_src)
        self.assertIn("ttsSeq", app_js_src)

        # Regression: every stylesheet/script linked by the standalone pages and
        # owner HQ must be served by the live web_app handler, not just by a
        # static screenshot server.
        for asset in (
            "/zimil-pages.css",
            "/zimil-design-v4.css",
            "/hq-immersive.css",
            "/hq-immersive.js",
            "/three.module.min.js",
        ):
            asset_status, asset_body, asset_headers = self._req(asset)
            self.assertEqual(asset_status, 200, asset)
            expected_type = "text/css" if asset.endswith(".css") else "application/javascript"
            self.assertIn(expected_type, asset_headers.get("Content-Type", ""), asset)
            self.assertTrue(asset_body, asset)

        sw_status, sw_body, _ = self._req("/sw.js")
        self.assertEqual(sw_status, 200)
        for asset in ("/zimil-pages.css", "/zimil-design-v4.css", "/hq-immersive.css", "/hq-immersive.js", "/three.module.min.js"):
            self.assertIn(f"'{asset}'", sw_body)
        hq_status, hq_html, hq_headers = self._req("/hq")
        self.assertEqual(hq_status, 200)
        self.assertIn("no-store", hq_headers.get("Cache-Control", "").lower())
        self.assertNotIn("localStorage.setItem", hq_html)
        self.assertNotIn("localStorage.getItem", hq_html)
        self.assertIn('localStorage.removeItem("zimil-hq-cache-v1")', hq_html)
        self.assertIn("if (url.pathname === '/hq' || url.pathname === '/hq/') return;", sw_body)

    def test_login_throttle_uses_trusted_proxy_client_ip(self) -> None:
        headers = {"CF-Ray": "test-ray", "CF-Connecting-IP": "198.51.100.7"}
        for index in range(15):
            status, _, _ = self._req(
                "/api/auth/login",
                "POST",
                {"username": f"missing-user-{index}", "password": "invalid-password"},
                headers=headers,
            )
            self.assertEqual(status, 401)
        self.assertTrue(self.state.auth.login_locked("ipuser:198.51.100.7", max_failures=15))
        status, _, _ = self._req(
            "/api/auth/login",
            "POST",
            {"username": "another-missing-user", "password": "invalid-password"},
            headers=headers,
        )
        self.assertEqual(status, 429)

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

        # 6) /api/media/local document extraction endpoint
        import base64
        b64_txt = base64.b64encode("اختبار قراءة محلية v2.1.0".encode("utf-8")).decode("ascii")
        st, raw_m, _ = self._req(
            "/api/media/local",
            "POST",
            {"mode": "document", "filename": "test.txt", "data_b64": b64_txt},
        )
        self.assertEqual(st, 200)
        body_m = json.loads(raw_m)
        self.assertTrue(body_m["ok"])
        self.assertIn("قراءة محلية", body_m["text"])

        # 7) /api/memory/audit endpoint (محقّقكو) rejects unmeasured perf claims and explains simply
        st_add, raw_add, _ = self._req(
            "/api/memory",
            "POST",
            {
                "kind": "lesson",
                "title": "Cache Locality vs Big O",
                "root_cause": "Hash Map causes cache misses",
                "fix": "Use Sorted Array because it is faster in practice",
                "status": "candidate",
            },
        )
        self.assertEqual(st_add, 200)
        cand_list = json.loads(self._req("/api/memory?status=candidate")[1])["items"]
        target_id = next(it["id"] for it in cand_list if it["title"] == "Cache Locality vs Big O")
        st_aud, raw_aud, _ = self._req(
            "/api/memory/audit",
            "POST",
            {"id": target_id, "max_rounds": 1, "allow_web": False},
        )
        self.assertEqual(st_aud, 200)
        aud = json.loads(raw_aud)
        self.assertTrue(aud["ok"])
        self.assertEqual(aud["verdict"], "reject")
        self.assertLessEqual(aud["confidence"], 50)
        self.assertFalse(aud["auto_approved"])
        self.assertTrue(aud["item"]["plain_summary"])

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

        status, link_raw, _ = self._req("/api/github/link", "POST", {"repo": "https://github.com/exampleowner/dooz-fix-phone"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(link_raw)["github_repo"], "exampleowner/dooz-fix-phone")

        status, gh2_raw, _ = self._req("/api/github/status")
        self.assertEqual(json.loads(gh2_raw)["linked_repo"], "exampleowner/dooz-fix-phone")

        status, bad_link, _ = self._req("/api/github/link", "POST", {"repo": "invalid"})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(bad_link)["ok"])

    def test_tts_route_fallback_and_wav_output(self) -> None:
        # Without GEMINI_API_KEY, returns 503 with fallback flag cleanly.
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
            status, raw, _ = self._req("/api/tts", "POST", {"text": "مرحباً المالك"})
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
        self.assertIn("بوابة التحقق قبل أي رد", settings["system_directive"])
        self.assertIn("بروتوكول المراجعة الثلاثية", settings["system_directive"])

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
        self.assertEqual(stats["verified"], 16)  # 37: +2 owner lessons +1 master lesson

        status, cand_raw, _ = self._req("/api/memory?status=candidate")
        cand_items = json.loads(cand_raw)["items"]
        self.assertEqual(len(cand_items), 1)
        cid = cand_items[0]["id"]

        status, ver_raw, _ = self._req("/api/memory?status=verified")
        self.assertEqual(len(json.loads(ver_raw)["items"]), 16)  # 37 seeds

        status, bad_v, _ = self._req("/api/memory/verify", "POST", {"id": "abc"})
        self.assertEqual(status, 400)
        status, miss_v, _ = self._req("/api/memory/verify", "POST", {"id": 999999})
        self.assertEqual(status, 404)

        status, ok_v, _ = self._req("/api/memory/verify", "POST", {"id": cid})
        self.assertEqual(status, 200)
        ok_data = json.loads(ok_v)
        self.assertTrue(ok_data["ok"])
        self.assertEqual(ok_data["stats"]["verified"], 17)  # 37: 16 seeds + this one
        self.assertEqual(ok_data["stats"]["candidates"], 0)

        status, exp_raw, exp_hdrs = self._req("/api/memory/export")
        self.assertEqual(status, 200)
        self.assertIn("dooz-memory.json", exp_hdrs.get("Content-Disposition", ""))
        exported = json.loads(exp_raw)
        self.assertEqual(len(exported["verified"]), 17)  # 37: 16 seeds + verified candidate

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
        self.assertEqual(imp_data["stats"]["verified"], 17)  # 37: 16 seeds + 1 verified earlier in this test; import adds none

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

    def test_v15_per_session_repo_cross_session_and_live_steps(self) -> None:
        # Link repo A on session 1
        status, link1, _ = self._req("/api/github/link", "POST", {"repo": "exampleowner/Dooz-mind-smart"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(link1)["github_repo"], "exampleowner/Dooz-mind-smart")
        self._req("/chat", "POST", {"prompt": "احكيلي عن مشروع الذاكرة"})

        # Open session 2 -> MUST start empty with NO inherited repo!
        status, new_raw, _ = self._req("/api/chats/new", "POST", {"title": "مشروع تاني"})
        self.assertEqual(status, 200)
        new_data = json.loads(new_raw)
        self.assertEqual(new_data["active_chat"]["github_repo"], "")
        self.assertEqual(new_data["active_chat"]["messages"], [])

        # Link repo B on session 2 -> session 1 stays untouched
        status, link2, _ = self._req("/api/chats/repo", "POST", {"repo": "exampleowner/dooz-fix-phone"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(link2)["github_repo"], "exampleowner/dooz-fix-phone")
        chats = json.loads(self._req("/api/chats")[1])["chats"]
        repos_by_title = {c["title"]: c["github_repo"] for c in chats}
        self.assertEqual(repos_by_title["مشروع تاني"], "exampleowner/dooz-fix-phone")
        self.assertIn("exampleowner/Dooz-mind-smart", repos_by_title.values())

        # Cross-session lookup in session 2 finds session 1
        status, sse_raw, _ = self._req("/chat/stream", "POST", {"prompt": "إيه اللي كان في الجلسة السابقة عن الذاكرة"})
        self.assertEqual(status, 200)
        self.assertIn("event: step", sse_raw)
        self.assertIn("event: done", sse_raw)
        self.assertIn("Dooz-mind-smart", sse_raw)

        # /api/usage records demo-local requests
        status, u_raw, _ = self._req("/api/usage?days=7")
        self.assertEqual(status, 200)
        u_data = json.loads(u_raw)
        self.assertGreaterEqual(u_data["totals"]["requests"], 1)

    def test_v15_conflicts_feedback_stale_backups_and_owner_user_auth(self) -> None:
        # Conflict detection + merge
        self._req("/api/memory", "POST", {"title": "استخدام UTF-8", "root_cause": "ترميز", "fix": "استخدم ترميز UTF-8 في الملفات"})
        self._req("/api/memory", "POST", {"title": "استخدام UTF-8", "root_cause": "عربي", "fix": "تأكد من ضبط encoding=utf-8", "status": "candidate"})
        cands = json.loads(self._req("/api/memory?status=candidate")[1])["items"]
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["conflicts"]["status"], "conflict")
        cid = cands[0]["id"]
        old_id = cands[0]["conflicts"]["matches"][0]["id"]

        # require_clean=True returns 409 without force/merge/replace
        status, c409, _ = self._req("/api/memory/verify", "POST", {"id": cid, "require_clean": True})
        self.assertEqual(status, 409)
        self.assertTrue(json.loads(c409)["needs_confirmation"])

        # Merge resolves candidate into verified lesson
        status, m_ok, _ = self._req("/api/memory/verify", "POST", {"id": cid, "merge_into_id": old_id})
        self.assertEqual(status, 200)
        self.assertIn("encoding=utf-8", json.loads(m_ok)["verified"]["fix"])

        # Feedback votes trigger needs_review
        self._req("/api/memory/feedback", "POST", {"id": old_id, "vote": "unhelpful"})
        self._req("/api/memory/feedback", "POST", {"id": old_id, "vote": "unhelpful"})
        stale = json.loads(self._req("/api/memory?status=stale")[1])["items"]
        self.assertEqual(len(stale), 1)
        self.assertTrue(stale[0]["needs_review"])

        # Local backup snapshot + restore strictly into candidate queue
        status, bak_raw, _ = self._req("/api/backups/local", "POST", {})
        self.assertEqual(status, 200)
        fname = json.loads(bak_raw)["backup"]["filename"]
        status, dl_raw, _ = self._req(f"/api/backups/local/download?filename={fname}")
        self.assertEqual(status, 200)
        self.assertIn("استخدام UTF-8", dl_raw)
        status, b_list, _ = self._req("/api/backups")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(b_list)["drive"]["configured"])
        # Path traversal blocked
        status, bad_dl, _ = self._req("/api/backups/local/download?filename=../config.py")
        self.assertEqual(status, 400)

        # Owner vs User auth setup & strict isolation
        status, setup_raw, setup_hdrs = self._req("/api/auth/setup", "POST", {"username": "owner", "password": "owner-password-1"})
        self.assertEqual(status, 200)
        owner_cookie_header = setup_hdrs.get("Set-Cookie") or ""
        owner_cookie = owner_cookie_header.split(";", 1)[0]
        self.assertIn("dooz_session=", owner_cookie)
        self.assertIn("Max-Age=21600", owner_cookie_header)

        status, hq_html, hq_headers = self._req("/hq", headers={"Cookie": owner_cookie})
        self.assertEqual(status, 200)
        self.assertIn("no-store", hq_headers.get("Cache-Control", "").lower())
        self.assertIn('id="hq-immersive"', hq_html)
        self.assertIn('src="/hq-immersive.js?v=1"', hq_html)
        with mock.patch("zimil.ops.hq_state.build_hq_state", return_value={"ok": True, "probe": "owner-only"}):
            hq_api_status, hq_api_raw, _ = self._req("/api/hq/state", headers={"Cookie": owner_cookie})
        self.assertEqual(hq_api_status, 200)
        self.assertEqual(json.loads(hq_api_raw)["probe"], "owner-only")

        owner_build_status, owner_build_raw, _ = self._req(
            "/api/build/create", "POST", {"kind": "website", "title": "مشروع خاص للمالك"},
            headers={"Cookie": owner_cookie},
        )
        self.assertEqual(owner_build_status, 200)
        owner_build_id = json.loads(owner_build_raw)["id"]
        owner_music_status, owner_music_raw, _ = self._req(
            "/api/music/draft", "POST", {"idea": "أغنية خاصة بالمالك"},
            headers={"Cookie": owner_cookie},
        )
        self.assertEqual(owner_music_status, 200)
        owner_music_id = json.loads(owner_music_raw)["id"]

        # Voice HTTP API is local-only by default; cloud STT needs explicit opt-in.
        import base64
        from zimil.web import v260_routes as _v260
        audio_payload = base64.b64encode(b"test-audio-bytes").decode("ascii")
        _v260._VOICE_RATE_BUCKETS.clear()
        with mock.patch("zimil.web.telegram_bot.transcribe_voice_note", return_value=("", "offline-unavailable")) as stt:
            voice_status, _, _ = self._req(
                "/api/voice/transcribe", "POST",
                {"audio_base64": audio_payload, "ext": "../../unsafe"},
                headers={"Cookie": owner_cookie},
            )
            self.assertEqual(voice_status, 200)
            self.assertEqual(stt.call_args.kwargs["allow_cloud"], False)
            self.assertEqual(stt.call_args.kwargs["ext"], ".webm")
            voice_cloud_status, _, _ = self._req(
                "/api/voice/transcribe", "POST",
                {"audio_base64": audio_payload, "allow_cloud": True},
                headers={"Cookie": owner_cookie},
            )
            self.assertEqual(voice_cloud_status, 200)
            self.assertEqual(stt.call_args.kwargs["allow_cloud"], True)
            _v260._VOICE_RATE_BUCKETS.clear()
            for _ in range(8):
                self.assertEqual(
                    self._req(
                        "/api/voice/transcribe", "POST", {"audio_base64": audio_payload},
                        headers={"Cookie": owner_cookie},
                    )[0],
                    200,
                )
            self.assertEqual(
                self._req(
                    "/api/voice/transcribe", "POST", {"audio_base64": audio_payload},
                    headers={"Cookie": owner_cookie},
                )[0],
                429,
            )

        # Native live voice commands are loopback-only and always non-owner.
        with mock.patch("zimil.web.v260_routes.handle_unified_command", return_value={"reply": "local live ok"}) as live_cmd:
            live_status, live_raw, _ = self._req(
                "/api/command", "POST",
                {"command": "اختبر الأمر الصوتي", "channel": "live", "voice_command": True},
            )
            self.assertEqual(live_status, 200)
            self.assertTrue(json.loads(live_raw).get("ok"))
            self.assertEqual(live_cmd.call_args.kwargs["user_id"], "android-live")
            self.assertFalse(live_cmd.call_args.kwargs["is_owner"])
            self.assertIs(live_cmd.call_args.kwargs["voice_verified"], False)

        # Unauthenticated now gets 401
        status, _, _ = self._req("/api/chats")
        self.assertEqual(status, 401)

        # Owner creates a regular user
        status, cu_raw, _ = self._req("/api/auth/users", "POST", {"username": "guest1", "password": "user-password-1"}, headers={"Cookie": owner_cookie})
        self.assertEqual(status, 200)
        guest_id = next(u["id"] for u in json.loads(cu_raw)["users"] if u["username"] == "guest1")

        # Owner saves a private chat
        self._req("/chat", "POST", {"prompt": "سر المالك الخاص جدا"}, headers={"Cookie": owner_cookie})

        # Regular user logs in
        status, lg_raw, lg_hdrs = self._req("/api/auth/login", "POST", {"username": "guest1", "password": "user-password-1"})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(lg_raw)["is_owner"])
        user_cookie = (lg_hdrs.get("Set-Cookie") or "").split(";", 1)[0]

        # Regular user cannot see owner's chat or owner-only endpoints
        u_chats = json.loads(self._req("/api/chats", headers={"Cookie": user_cookie})[1])["chats"]
        self.assertTrue(all("سر المالك" not in (c.get("summary") or "") for c in u_chats))
        self.assertEqual(self._req("/api/usage", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/backups", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/memory/export", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/auth/users", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/decisions", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/memory/digest", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/models/radar", headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/benchmark", headers={"Cookie": user_cookie})[0], 403)
        for private_path in (
            "/api/hq/state", "/api/memory/fts?q=owner", "/api/memory/weekly",
            "/api/study/cards", "/api/goals/daily", "/api/accuracy/rules",
        ):
            self.assertEqual(self._req(private_path, headers={"Cookie": user_cookie})[0], 403, private_path)
        self.assertEqual(self._req("/api/accuracy/correct", "POST", {"right_rule": "private"}, headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/study/generate", "POST", {}, headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req("/api/study/review", "POST", {"card_id": 1, "remembered": True}, headers={"Cookie": user_cookie})[0], 403)
        self.assertEqual(self._req(f"/api/build/download?id={owner_build_id}", headers={"Cookie": user_cookie})[0], 404)
        self.assertEqual(self._req("/api/music/produce", "POST", {"id": owner_music_id, "approved": True}, headers={"Cookie": user_cookie})[0], 400)
        self.assertEqual(self._req(f"/api/music/audio?id={owner_music_id}", headers={"Cookie": user_cookie})[0], 404)
        self.assertEqual(self._req(f"/api/music/colab-notebook?id={owner_music_id}", headers={"Cookie": user_cookie})[0], 404)
        with mock.patch("zimil.web.v260_routes.inspect_message_security", return_value={"blocked": False}) as check_security:
            self._req("/api/security/check", "POST", {"text": "test", "user_id": "owner"}, headers={"Cookie": user_cookie})
            self.assertEqual(check_security.call_args.kwargs["user_id"], guest_id)
        owner_produce_status, _, _ = self._req(
            "/api/music/produce", "POST", {"id": owner_music_id, "approved": True},
            headers={"Cookie": owner_cookie},
        )
        self.assertEqual(owner_produce_status, 200)
        owner_audio_status, _, _ = self._req_bytes(
            f"/api/music/audio?id={owner_music_id}", headers={"Cookie": owner_cookie},
        )
        self.assertEqual(owner_audio_status, 200)
        self.assertEqual(self._req(f"/api/build/download?id={owner_build_id}", headers={"Cookie": owner_cookie})[0], 200)
        self.assertEqual(
            self._req(
                "/api/auth/owner/update",
                "POST",
                {"current_password": "user-password-1", "new_username": "hacked"},
                headers={"Cookie": user_cookie},
            )[0],
            403,
        )

        # Owner can update own username/password (wrong current password rejected, valid returns fresh cookie)
        self.assertEqual(
            self._req(
                "/api/auth/owner/update",
                "POST",
                {"current_password": "wrong-password", "new_username": "owner_v2"},
                headers={"Cookie": owner_cookie},
            )[0],
            403,
        )
        upd_status, upd_raw, upd_hdrs = self._req(
            "/api/auth/owner/update",
            "POST",
            {"current_password": "owner-password-1", "new_username": "owner_v2", "new_password": "owner-password-2"},
            headers={"Cookie": owner_cookie},
        )
        self.assertEqual(upd_status, 200)
        self.assertEqual(json.loads(upd_raw)["user"]["username"], "owner_v2")
        owner_cookie = (upd_hdrs.get("Set-Cookie") or "").split(";", 1)[0]

        # Owner deletes regular user
        self.assertEqual(self._req(f"/api/auth/users?id={guest_id}", "DELETE", headers={"Cookie": owner_cookie})[0], 200)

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
