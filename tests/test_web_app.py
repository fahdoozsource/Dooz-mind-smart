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


class TestWebAppServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.server, self.state = create_server(host="127.0.0.1", port=0, data_dir=Path(self.tmp.name))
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
            return exc.code, exc.read().decode("utf-8"), exc.headers

    def test_static_and_health_endpoints(self) -> None:
        status, html, hdrs = self._req("/")
        self.assertEqual(status, 200)
        self.assertIn("Dooz Mind Smart", html)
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
        self.assertIn("tools_count", health)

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
