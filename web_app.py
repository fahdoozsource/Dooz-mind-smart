"""Dooz Mind Smart — clean, cloud-ready, zero-dependency HTTP/SSE server."""

from __future__ import annotations

import hmac
import json
import sys
import time
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import config
from router_memory import (
    ChatStore,
    MemoryStore,
    ModelRouter,
    RuntimeConfigStore,
    sanitize_output,
    synthesize_tts_gemini,
)
from tools import ToolContext, build_default_registry


class DoozAppState:
    """Holds shared thread-safe services for a server instance."""

    def __init__(self, data_dir: Path | None = None, load_env: bool = True) -> None:
        if load_env:
            config.load_env()
        if data_dir is not None:
            resolved = Path(data_dir).resolve()
            resolved.mkdir(parents=True, exist_ok=True)
            self.memory = MemoryStore(
                db_path=resolved / "mind_memory.sqlite3",
                md_log_path=resolved / "decisions_log.md",
            )
            self.chats = ChatStore(path=resolved / "chats_history.json")
            self.runtime_cfg = RuntimeConfigStore(path=resolved / "runtime_config.json")
        else:
            config.ensure_data_dir()
            self.memory = MemoryStore()
            self.chats = ChatStore()
            self.runtime_cfg = RuntimeConfigStore()

        cfg = self.runtime_cfg.get()
        self.registry = build_default_registry(disabled_names=cfg.get("disabled_tools"))
        self.router = ModelRouter(self.memory, self.runtime_cfg, self.registry)
        self.started_at = time.time()

    def build_health_payload(self) -> dict[str, Any]:
        cfg = self.runtime_cfg.get()
        mem_stats = self.memory.stats()
        providers = config.detect_configured_providers()
        live = config.has_live_provider()
        return {
            "status": "ok",
            "app": config.APP_NAME,
            "version": config.APP_VERSION,
            "mode": "live" if live else "demo",
            "active_model": cfg["active_model"],
            "thinking_level": cfg["thinking_level"],
            "include_thoughts": bool(cfg.get("include_thoughts", True)),
            "github_repo": cfg.get("github_repo") or "",
            "github_username": cfg.get("github_username") or config.get_github_username(),
            "tts_configured": bool((providers.get("gemini") or {}).get("configured")),
            "lessons": mem_stats["lessons"],
            "verified_lessons": mem_stats["verified"],
            "pending_lessons": mem_stats["candidates"],
            "total_memory_uses": mem_stats["total_uses"],
            "cache_entries": mem_stats["cache_entries"],
            "tools_count": len(self.registry.list_tools()),
            "providers_configured": [name for name, info in providers.items() if info["configured"]],
            "uptime_seconds": int(time.time() - self.started_at),
        }

    def build_status_payload(self) -> dict[str, Any]:
        health = self.build_health_payload()
        cfg = self.runtime_cfg.get()
        return {
            **health,
            "python_version": sys.version.split()[0],
            "auth_enabled": bool(config.get_access_token()),
            "auto_failover": bool(cfg.get("auto_failover", True)),
            "fallback_models": cfg.get("fallback_models") or [],
            "max_history": cfg.get("max_history", 20),
            "tts_model": cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"],
            "tts_voice": cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"],
            "tts_style": cfg.get("tts_style") or "msa_modern",
            "github_token_configured": bool(config.get_github_token()),
            "providers": config.detect_configured_providers(),
            "circuit_breakers": self.router.breaker.snapshot(),
            "plugin_errors": list(self.registry.plugin_errors),
        }

    def tool_context(self, allow_write: bool = False) -> ToolContext:
        return ToolContext(
            source="web",
            allow_write=allow_write,
            memory_api=self.memory,
            status_fn=self.build_health_payload,
        )


def _manifest_json() -> dict[str, Any]:
    return {
        "name": config.APP_NAME,
        "short_name": "Dooz Mind",
        "description": "مساعد ذكاء اصطناعي متعدد النماذج مع ذاكرة دائمة وأدوات قابلة للتوسعة.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#070d18",
        "theme_color": "#0ea5e9",
        "lang": "ar",
        "dir": "rtl",
        "icons": [
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any maskable",
            }
        ],
    }


def make_handler(app_state: DoozAppState):
    """Create a RequestHandler bound to the supplied DoozAppState."""

    index_path = config.UI_DIR / "index.html"
    icon_path = config.UI_DIR / "icon.svg"

    class DoozHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Suppress noisy per-request logs on Termux; print only critical errors.
            return

        def _safe_write(self, data: bytes) -> bool:
            try:
                self.wfile.write(data)
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        def _cors_headers(self) -> None:
            origin = self.headers.get("Origin") or ""
            allowed = config.get_allowed_origins()
            if origin and ("*" in allowed or origin in allowed):
                self.send_header("Access-Control-Allow-Origin", "*" if "*" in allowed else origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Dooz-Token")
                self.send_header("Vary", "Origin")

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")

        def _send_json(self, payload: Any, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self._cors_headers()
            self._security_headers()
            self.end_headers()
            self._safe_write(raw)

        def _send_bytes(self, data: bytes, content_type: str, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self._cors_headers()
            self._security_headers()
            self.end_headers()
            self._safe_write(data)

        def _read_json(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                return {}
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("قيمة Content-Length غير صالحة.") from exc
            if length < 0:
                raise ValueError("قيمة Content-Length غير صالحة.")
            if length > config.MAX_REQUEST_BYTES:
                raise OverflowError("حجم الطلب أكبر من الحد المسموح (1 MB).")
            if length == 0:
                return {}
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("بيانات JSON غير صالحة.") from exc
            if not isinstance(parsed, dict):
                raise ValueError("يجب إرسال كائن JSON.")
            return parsed

        def _is_authorized(self) -> bool:
            required = config.get_access_token()
            if not required:
                return True
            auth = (self.headers.get("Authorization") or "").strip()
            candidate = ""
            if auth.lower().startswith("bearer "):
                candidate = auth[7:].strip()
            if not candidate:
                candidate = (self.headers.get("X-Dooz-Token") or "").strip()
            if not candidate:
                cookie_header = self.headers.get("Cookie") or ""
                if cookie_header:
                    cookie = SimpleCookie()
                    cookie.load(cookie_header)
                    morsel = cookie.get("dooz_token")
                    if morsel:
                        candidate = morsel.value.strip()
            return bool(candidate) and hmac.compare_digest(candidate, required)

        def _is_local_or_authed(self) -> bool:
            if config.get_access_token():
                return self._is_authorized()
            client_ip = (self.client_address[0] if self.client_address else "").strip()
            return client_ip in ("127.0.0.1", "::1", "localhost")

        def _parsed_url(self) -> tuple[str, dict[str, list[str]]]:
            parsed = urllib.parse.urlparse(self.path)
            return parsed.path.rstrip("/") or "/", urllib.parse.parse_qs(parsed.query)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            path, query = self._parsed_url()

            if path == "/":
                if not index_path.exists():
                    self._send_json({"error": "ملف الواجهة ui/index.html غير موجود."}, 500)
                    return
                self._send_bytes(index_path.read_bytes(), "text/html; charset=utf-8")
                return

            if path == "/icon.svg":
                if not icon_path.exists():
                    self._send_json({"error": "الأيقونة غير موجودة."}, 404)
                    return
                self._send_bytes(icon_path.read_bytes(), "image/svg+xml; charset=utf-8")
                return

            if path == "/manifest.json":
                self._send_json(_manifest_json())
                return

            if path == "/health/mind":
                self._send_json(app_state.build_health_payload())
                return

            if not self._is_authorized():
                self._send_json({"error": "مطلوب رمز دخول صالح (DOOZ_ACCESS_TOKEN)."}, 401)
                return

            if path == "/api/status":
                self._send_json(app_state.build_status_payload())
                return

            if path == "/api/chats":
                self._send_json(app_state.chats.summary_payload())
                return

            if path == "/api/chats/export":
                cid = (query.get("id") or [None])[0]
                filename, md = app_state.chats.export_markdown(cid)
                quoted = urllib.parse.quote(filename)
                self._send_bytes(
                    md.encode("utf-8"),
                    "text/markdown; charset=utf-8",
                    extra_headers={
                        "Content-Disposition": f"attachment; filename=\"dooz-chat.md\"; filename*=UTF-8''{quoted}"
                    },
                )
                return

            if path == "/api/models":
                cfg = app_state.runtime_cfg.get()
                models = config.build_available_models(cfg.get("custom_models"))
                providers = config.detect_configured_providers()
                has_live = config.has_live_provider()
                for m in models:
                    if m["provider"] == "auto":
                        m["configured"] = has_live
                    else:
                        pinfo = providers.get(m["provider"]) or {}
                        m["configured"] = bool(pinfo.get("configured"))
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "models": models,
                        "providers": providers,
                    }
                )
                return

            if path == "/api/github/status":
                res = app_state.registry.execute("github_status", {}, app_state.tool_context())
                cfg = app_state.runtime_cfg.get()
                res["linked_repo"] = cfg.get("github_repo") or ""
                res["github_username"] = cfg.get("github_username") or config.get_github_username()
                res["token_configured"] = bool(config.get_github_token())
                self._send_json(res)
                return

            if path == "/api/github/repos":
                cfg = app_state.runtime_cfg.get()
                username = (query.get("user") or [cfg.get("github_username") or config.get_github_username()])[0].strip()
                res = app_state.registry.execute(
                    "github_list_account_repos",
                    {"username": username},
                    app_state.tool_context(),
                )
                res["token_configured"] = bool(config.get_github_token())
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/file":
                cfg = app_state.runtime_cfg.get()
                repo = (query.get("repo") or [cfg.get("github_repo") or ""])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [""])[0].strip()
                if not repo or not sub_path:
                    self._send_json({"ok": False, "error": "حدد المستودع ومسار الملف."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_read_file",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/repo":
                cfg = app_state.runtime_cfg.get()
                repo = (query.get("repo") or [cfg.get("github_repo") or ""])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [""])[0].strip()
                if not repo:
                    self._send_json({"ok": False, "error": "لا يوجد مستودع محدد أو مرتبط."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_list_repo",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/memory":
                is_owner = self._is_local_or_authed()
                q = (query.get("q") or [""])[0]
                raw_status = (query.get("status") or [""])[0].strip().lower()
                kind_filter = (query.get("kind") or [""])[0].strip().lower() or None
                tag_filter = (query.get("tag") or [""])[0].strip().lower() or None
                if not is_owner:
                    # Non-owner visitors only ever see verified trusted memory.
                    status_filter = "verified"
                else:
                    status_filter = raw_status if raw_status in ("verified", "candidate") else None
                try:
                    limit = int((query.get("limit") or ["40"])[0])
                except ValueError:
                    limit = 40
                items = (
                    app_state.memory.search_lessons(q, limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                    if q
                    else app_state.memory.list_lessons(limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                )
                self._send_json(
                    {
                        "items": items,
                        "stats": app_state.memory.stats(),
                        "categories": config.MEMORY_CATEGORIES,
                        "tags": app_state.memory.list_tags(status=status_filter),
                        "is_owner": is_owner,
                    }
                )
                return

            if path == "/api/memory/export":
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "تصدير الذاكرة متاح للمالك فقط."}, 403)
                    return
                payload = app_state.memory.export_memory()
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    extra_headers={
                        "Content-Disposition": 'attachment; filename="dooz-memory.json"'
                    },
                )
                return

            if path == "/api/tools":
                self._send_json(
                    {
                        "tools": app_state.registry.list_tools(),
                        "plugin_errors": list(app_state.registry.plugin_errors),
                    }
                )
                return

            if path == "/api/settings":
                cfg = app_state.runtime_cfg.get()
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "thinking_level": cfg["thinking_level"],
                        "thinking_levels": list(config.VALID_THINKING_LEVELS),
                        "include_thoughts": bool(cfg.get("include_thoughts", True)),
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "max_history": int(cfg.get("max_history", 20)),
                        "voice_enabled": bool(cfg.get("voice_enabled", False)),
                        "tts_model": cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"],
                        "tts_models": config.DEFAULT_TTS_MODELS,
                        "tts_voice": cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"],
                        "tts_voices": config.DEFAULT_TTS_VOICES,
                        "tts_style": cfg.get("tts_style") or "msa_modern",
                        "tts_configured": bool((config.detect_configured_providers().get("gemini") or {}).get("configured")),
                        "github_repo": cfg.get("github_repo") or "",
                        "github_username": cfg.get("github_username") or config.get_github_username(),
                        "github_token_configured": bool(config.get_github_token()),
                        "system_directive": config.load_system_directive(),
                        "can_edit_directive": self._is_local_or_authed(),
                        "is_owner": self._is_local_or_authed(),
                        "categories": config.MEMORY_CATEGORIES,
                        "mode": "live" if config.has_live_provider() else "demo",
                    }
                )
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_POST(self) -> None:
            path, _ = self._parsed_url()

            try:
                body = self._read_json()
            except OverflowError as exc:
                self.close_connection = True
                self._send_json({"error": str(exc)}, 413)
                return
            except ValueError as exc:
                self.close_connection = True
                self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/auth/login":
                required = config.get_access_token()
                if not required:
                    self._send_json({"ok": True, "auth_enabled": False})
                    return
                provided = str(body.get("token") or "").strip()
                if not provided or not hmac.compare_digest(provided, required):
                    self._send_json({"ok": False, "error": "رمز الدخول غير صحيح."}, 401)
                    return
                raw = json.dumps({"ok": True, "auth_enabled": True}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                proto = (self.headers.get("X-Forwarded-Proto") or "").lower()
                secure_flag = "; Secure" if proto == "https" else ""
                self.send_header("Set-Cookie", f"dooz_token={provided}; HttpOnly; SameSite=Lax; Path=/{secure_flag}")
                self._cors_headers()
                self._security_headers()
                self.end_headers()
                self._safe_write(raw)
                return

            if not self._is_authorized():
                self._send_json({"error": "مطلوب رمز دخول صالح (DOOZ_ACCESS_TOKEN)."}, 401)
                return

            if path == "/reset":
                payload = app_state.chats.clear_active_chat()
                self._send_json({"ok": True, **payload})
                return

            if path == "/api/chats/new":
                title = body.get("title")
                self._send_json(app_state.chats.create_chat(str(title) if title else None))
                return

            if path == "/api/chats/switch":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.switch_chat(cid))
                return

            if path == "/api/chats/rename":
                try:
                    cid = str(body.get("id") or "").strip()
                    title = str(body.get("title") or "").strip()
                    self._send_json(app_state.chats.rename_chat(cid, title))
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/chats/delete":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.delete_chat(cid))
                return

            if path == "/api/models":
                try:
                    new_custom = str(body.get("add_model") or "").strip()
                    if new_custom:
                        app_state.runtime_cfg.add_custom_model(
                            new_custom,
                            provider=body.get("provider"),
                            label=body.get("label"),
                        )
                    patch: dict[str, Any] = {}
                    if "active_model" in body:
                        active_id = str(body.get("active_model") or "").strip()
                        if active_id:
                            known_ids = {m["id"] for m in config.build_available_models(app_state.runtime_cfg.get().get("custom_models"))}
                            if active_id not in known_ids:
                                app_state.runtime_cfg.add_custom_model(active_id)
                            else:
                                patch["active_model"] = active_id
                    if "fallback_models" in body:
                        patch["fallback_models"] = body["fallback_models"]
                    if "auto_failover" in body:
                        patch["auto_failover"] = body["auto_failover"]
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    cfg = app_state.runtime_cfg.get()
                    models = config.build_available_models(cfg.get("custom_models"))
                    providers = config.detect_configured_providers()
                    has_live = config.has_live_provider()
                    for m in models:
                        if m["provider"] == "auto":
                            m["configured"] = has_live
                        else:
                            m["configured"] = bool((providers.get(m["provider"]) or {}).get("configured"))
                    self._send_json(
                        {
                            "ok": True,
                            "active_model": cfg["active_model"],
                            "fallback_models": cfg.get("fallback_models") or [],
                            "auto_failover": bool(cfg.get("auto_failover", True)),
                            "models": models,
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/memory":
                try:
                    is_owner = self._is_local_or_authed()
                    kind = str(body.get("kind") or "lesson").strip()
                    title = str(body.get("title") or "").strip()
                    root_cause = str(body.get("root_cause") or "").strip()
                    fix = str(body.get("fix") or "").strip()
                    tags = body.get("tags") or ""
                    raw_status = str(body.get("status") or ("verified" if is_owner else "candidate")).strip().lower()
                    status_val = (raw_status if raw_status in ("verified", "candidate") else "verified") if is_owner else "candidate"
                    source_model = str(body.get("source_model") or "user").strip()
                    evidence = str(body.get("evidence") or ("user_manual" if status_val == "verified" else "user_suggestion")).strip()
                    saved = app_state.memory.save_lesson(
                        kind,
                        title,
                        root_cause,
                        fix,
                        status=status_val,
                        source_model=source_model,
                        confidence=1.0 if status_val == "verified" else 0.7,
                        evidence=evidence,
                        tags=tags,
                    )
                    self._send_json(
                        {
                            "ok": True,
                            "saved": saved,
                            "items": app_state.memory.list_lessons(40),
                            "stats": app_state.memory.stats(),
                            "tags": app_state.memory.list_tags(),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/memory/verify":
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "اعتماد الدروس متاح للمالك فقط."}, 403)
                    return
                raw_id = body.get("id")
                try:
                    lesson_id = int(raw_id)
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                updated = app_state.memory.verify_lesson(lesson_id)
                if not updated:
                    self._send_json({"ok": False, "error": "الدرس غير موجود."}, 404)
                    return
                self._send_json(
                    {
                        "ok": True,
                        "verified": updated,
                        "items": app_state.memory.list_lessons(40),
                        "stats": app_state.memory.stats(),
                        "tags": app_state.memory.list_tags(),
                    }
                )
                return

            if path == "/api/memory/import":
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "استيراد الذاكرة متاح للمالك فقط."}, 403)
                    return
                try:
                    # Accept Dooz export JSON directly, {"items": [...]}, or {"data": ...}.
                    target_payload = body.get("data") if "data" in body else body
                    result = app_state.memory.import_memory(target_payload)
                    self._send_json(
                        {
                            "ok": True,
                            **result,
                            "stats": app_state.memory.stats(),
                            "tags": app_state.memory.list_tags(),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tools/toggle":
                name = str(body.get("name") or "").strip()
                enabled = bool(body.get("enabled", True))
                if not app_state.registry.set_enabled(name, enabled):
                    self._send_json({"error": f"الأداة غير موجودة: {name}"}, 404)
                    return
                disabled = [t["name"] for t in app_state.registry.list_tools() if not t["enabled"]]
                app_state.runtime_cfg.update({"disabled_tools": disabled})
                self._send_json({"ok": True, "tools": app_state.registry.list_tools()})
                return

            if path == "/api/tools/run":
                name = str(body.get("name") or "").strip()
                args = body.get("args") if isinstance(body.get("args"), dict) else {}
                tool = app_state.registry.get(name)
                if not tool:
                    self._send_json({"error": f"الأداة غير موجودة: {name}"}, 404)
                    return
                allow_write = tool.permission == "workspace_write" and self._is_local_or_authed()
                res = app_state.registry.execute(name, args, app_state.tool_context(allow_write=allow_write))
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/link":
                try:
                    raw_repo = str(body.get("repo") or "").strip()
                    updated = app_state.runtime_cfg.update({"github_repo": raw_repo})
                    self._send_json({"ok": True, "github_repo": updated.get("github_repo") or ""})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/github/connect":
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "ربط حساب GitHub مسموح محلياً أو برمز دخول فقط."}, 403)
                    return
                try:
                    if "github_username" in body:
                        uname = str(body.get("github_username") or "").strip().lstrip("@")
                        app_state.runtime_cfg.update({"github_username": uname})
                        config.save_env_key("GITHUB_USERNAME", uname)
                    if body.get("clear_token"):
                        config.save_env_key("GITHUB_TOKEN", "")
                    elif "github_token" in body and str(body.get("github_token") or "").strip():
                        tok = str(body.get("github_token") or "").strip()
                        if len(tok) < 10 or any(ch.isspace() for ch in tok):
                            raise ValueError("صيغة رمز GitHub غير صالحة.")
                        config.save_env_key("GITHUB_TOKEN", tok)
                    cfg = app_state.runtime_cfg.get()
                    self._send_json(
                        {
                            "ok": True,
                            "github_username": cfg.get("github_username") or config.get_github_username(),
                            "token_configured": bool(config.get_github_token()),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tts":
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send_json({"ok": False, "error": "النص فارغ."}, 400)
                    return
                cfg = app_state.runtime_cfg.get()
                tts_model = str(body.get("model") or cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"]).strip()
                tts_voice = str(body.get("voice") or cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"]).strip()
                tts_style = str(body.get("style") or cfg.get("tts_style") or "msa_modern").strip()
                try:
                    audio_bytes, mime, meta = synthesize_tts_gemini(
                        text=text,
                        model_id=tts_model,
                        voice=tts_voice,
                        style_key=tts_style,
                    )
                    self._send_bytes(
                        audio_bytes,
                        mime,
                        extra_headers={
                            "X-Dooz-TTS-Model": meta["model"],
                            "X-Dooz-TTS-Voice": meta["voice"],
                            "X-Dooz-TTS-Style": meta["style"],
                        },
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "fallback": True, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "fallback": True, "error": str(exc)}, 503)
                return

            if path == "/api/settings":
                try:
                    patch = {}
                    for field in (
                        "thinking_level",
                        "include_thoughts",
                        "auto_failover",
                        "max_history",
                        "voice_enabled",
                        "active_model",
                        "tts_model",
                        "tts_voice",
                        "tts_style",
                        "github_repo",
                    ):
                        if field in body:
                            patch[field] = body[field]
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    if "system_directive" in body:
                        if not self._is_local_or_authed():
                            self._send_json({"error": "تعديل التوجيه الأساسي مسموح محلياً أو برمز دخول فقط."}, 403)
                            return
                        config.save_system_directive(str(body["system_directive"] or ""))
                    cfg = app_state.runtime_cfg.get()
                    self._send_json(
                        {
                            "ok": True,
                            "active_model": cfg["active_model"],
                            "thinking_level": cfg["thinking_level"],
                            "include_thoughts": bool(cfg.get("include_thoughts", True)),
                            "auto_failover": bool(cfg.get("auto_failover", True)),
                            "max_history": int(cfg.get("max_history", 20)),
                            "voice_enabled": bool(cfg.get("voice_enabled", False)),
                            "tts_model": cfg.get("tts_model"),
                            "tts_voice": cfg.get("tts_voice"),
                            "tts_style": cfg.get("tts_style"),
                            "github_repo": cfg.get("github_repo") or "",
                            "system_directive": config.load_system_directive(),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path in ("/chat", "/chat/stream"):
                prompt = str(body.get("prompt") or "").strip()
                if not prompt:
                    self._send_json({"error": "الرسالة فارغة."}, 400)
                    return
                if len(prompt) > 20000:
                    self._send_json({"error": "الرسالة أطول من الحد المسموح (20,000 حرف)."}, 400)
                    return

                app_state.chats.append_message("user", prompt)
                max_history = int(app_state.runtime_cfg.get().get("max_history") or 20)
                window = app_state.chats.get_context_window(max_history)
                ctx = app_state.tool_context(allow_write=self._is_local_or_authed())

                if path == "/chat":
                    try:
                        res = app_state.router.generate(window, prompt, ctx)
                        meta = {
                            "model": res.get("model"),
                            "source": res.get("source"),
                            "cached": bool(res.get("cached")),
                            "latency_ms": res.get("latency_ms", 0),
                            "tools_used": res.get("tools_used") or [],
                        }
                        if res.get("thinking"):
                            meta["thinking"] = res["thinking"]
                        if res.get("routing_reason"):
                            meta["routing_reason"] = res["routing_reason"]
                        if res.get("learned_candidates"):
                            meta["learned_candidates"] = res["learned_candidates"]
                        app_state.chats.append_message("model", res["reply"], meta=meta)
                        self._send_json(
                            {
                                "reply": res["reply"],
                                "meta": meta,
                                "active_id": app_state.chats.summary_payload()["active_id"],
                            }
                        )
                    except Exception as exc:
                        self._send_json({"error": f"خطأ أثناء المعالجة: {sanitize_output(str(exc))}"}, 502)
                    return

                # Server-Sent Events streaming endpoint (/chat/stream)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Connection", "close")
                self.send_header("X-Accel-Buffering", "no")
                self._cors_headers()
                self._security_headers()
                self.end_headers()

                def _emit(event: str, payload: dict[str, Any]) -> bool:
                    packet = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                    return self._safe_write(packet.encode("utf-8"))

                try:
                    _emit("status", {"message": "جاري التحليل والمراجعة..."})
                    res = app_state.router.generate(window, prompt, ctx)
                    if res.get("thinking"):
                        if not _emit("thinking", {"text": res["thinking"]}):
                            return
                    for piece in app_state.router.stream_chunks(res):
                        if not _emit("delta", {"text": piece}):
                            return
                    meta = {
                        "model": res.get("model"),
                        "source": res.get("source"),
                        "cached": bool(res.get("cached")),
                        "latency_ms": res.get("latency_ms", 0),
                        "tools_used": res.get("tools_used") or [],
                    }
                    if res.get("thinking"):
                        meta["thinking"] = res["thinking"]
                    if res.get("routing_reason"):
                        meta["routing_reason"] = res["routing_reason"]
                    if res.get("learned_candidates"):
                        meta["learned_candidates"] = res["learned_candidates"]
                    app_state.chats.append_message("model", res["reply"], meta=meta)
                    _emit(
                        "done",
                        {
                            "reply": res["reply"],
                            "meta": meta,
                            "active_id": app_state.chats.summary_payload()["active_id"],
                        },
                    )
                except Exception as exc:
                    _emit("error", {"error": f"خطأ أثناء المعالجة: {sanitize_output(str(exc))}"})
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_DELETE(self) -> None:
            path, query = self._parsed_url()
            if not self._is_authorized():
                self._send_json({"error": "مطلوب رمز دخول صالح (DOOZ_ACCESS_TOKEN)."}, 401)
                return
            if path == "/api/memory":
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "حذف أو رفض الدروس متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف الدرس غير صالح."}, 400)
                    return
                deleted = app_state.memory.delete_lesson(int(raw_id))
                self._send_json(
                    {
                        "ok": deleted,
                        "items": app_state.memory.list_lessons(40),
                        "stats": app_state.memory.stats(),
                    },
                    status=200 if deleted else 404,
                )
                return
            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

    return DoozHandler


def create_server(
    host: str | None = None,
    port: int | None = None,
    data_dir: Path | None = None,
    load_env: bool = True,
) -> tuple[ThreadingHTTPServer, DoozAppState]:
    """Instantiate a configured ThreadingHTTPServer ready for run or testing."""
    app_state = DoozAppState(data_dir=data_dir, load_env=load_env)
    bind_host = host if host is not None else config.get_host()
    bind_port = port if port is not None else config.get_port()
    server = ThreadingHTTPServer((bind_host, bind_port), make_handler(app_state))
    server.daemon_threads = True
    return server, app_state


def main() -> None:
    server, state = create_server()
    host, port = server.server_address[:2]
    mode_label = "الذكاء الاصطناعي الحي" if config.has_live_provider() else "وضع المعاينة المحلي (بدون مفتاح API)"
    auth_label = "مفعّل" if config.get_access_token() else "غير مفعّل"
    print(f"\n✅ {config.APP_NAME} v{config.APP_VERSION}")
    print(f"🌐 الرابط: http://{host}:{port}")
    print(f"🧠 الوضع: {mode_label}")
    print(f"🔒 رمز الدخول: {auth_label}")
    print(f"🧰 الأدوات المسجّلة: {len(state.registry.list_tools())}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n🛑 تم إيقاف السيرفر بأمان.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
