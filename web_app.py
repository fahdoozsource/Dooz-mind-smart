"""Zimil DooZ (زميل دوز) v2.0.0 — multi-agent, cloud-ready HTTP/SSE server."""

from __future__ import annotations

import hmac
import base64
import json
import sys
import time
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import backup
import config
from auth import SESSION_COOKIE_NAME, AuthStore
from router_memory import (
    ChatStore,
    MemoryStore,
    ModelRouter,
    RuntimeConfigStore,
    get_search_engine_label,
    sanitize_output,
    synthesize_tts_gemini,
)
from tools import ToolContext, build_default_registry
from zimil_suite import (
    HR_COACHING_TOOLS,
    PRACTICE_PLATFORMS,
    VOICE_PRESET_CATALOG,
    ZIMIL_TEMPLATES,
    AgentMemoryHub,
    ask_personal_docs,
    benchmark_model_quality,
    build_daily_digest_text,
    check_memory_drift,
    compute_quota_savings,
    delete_personal_doc,
    delete_playbook,
    delete_routine,
    export_brain_jsonl,
    generate_video_storyboard,
    get_agent_leaderboard,
    get_connector_guide,
    get_github_diff_summary,
    get_missing_tool_helper,
    get_providers_setup_guide,
    increment_playbook_use,
    index_personal_doc,
    list_knowledge_graph,
    list_personal_docs,
    list_playbooks,
    list_regression_checks,
    list_routines,
    record_agent_attempt,
    run_arena_compare,
    run_deep_maintenance,
    run_regression_checks,
    run_routine,
    save_playbook,
    save_regression_check,
    save_routine,
    scan_knowledge_graph,
    send_telegram_digest,
    set_relation_context,
)
from privacy_packs import (
    build_workspace_snapshot_zip,
    compute_cost_tracker,
    export_brain_pack,
    get_live_file_activity,
    import_brain_pack,
)
from analyze_me import (
    ANALYZER_SELF_UPGRADES,
    delete_analysis_session,
    export_starter_brain_bundle,
    format_style_directive,
    get_progress_timeline,
    get_user_style_profile,
    list_analysis_sessions,
    set_agent_style_link,
    start_analysis_session,
    submit_analysis_answer,
)
from coaches_hub import (
    create_partner_session,
    delete_partner_session,
    get_habit_dashboard,
    join_partner_session,
    list_interview_fields,
    list_interview_sessions,
    list_partner_sessions,
    render_partner_qr_svg,
    save_habit_profile,
    set_partner_raw_consent,
    start_interview_session,
    submit_interview_answer,
    submit_partner_answer,
    toggle_habit_today,
)
from shared_brain import (
    format_shared_brain_hint,
    get_anonymous_analytics,
    list_shared_entries,
    merge_remote_starter_entries,
    pull_remote_starter_bundle,
    query_shared_brain,
    record_topic_hit,
    review_shared_entry,
    submit_shared_entry,
    vote_shared_entry,
)
from goal_hub import (
    advance_goal_step,
    create_goal_plan,
    delete_goal_plan,
    install_hub_pack,
    list_goal_plans,
    list_hub_packs,
    vote_hub_pack,
)
from phone_actions import (
    add_note,
    add_task,
    delete_note,
    delete_task,
    execute_phone_intent,
    list_notes,
    list_phone_permissions,
    list_tasks,
    set_phone_permission,
    toggle_task,
)
from voice_guard import MOOD_LABELS_AR, VoiceProfileStore, extract_wav_features

_GUEST_RATE_LOCK = __import__("threading").Lock()
_GUEST_RATE_BUCKETS: dict[str, list[float]] = {}


class DoozAppState:
    """Holds shared thread-safe services for a server instance."""

    def __init__(self, data_dir: Path | None = None, load_env: bool = True) -> None:
        if load_env:
            config.load_env()
        if data_dir is not None:
            resolved = Path(data_dir).resolve()
            resolved.mkdir(parents=True, exist_ok=True)
            db_path = resolved / "mind_memory.sqlite3"
            self.memory = MemoryStore(
                db_path=db_path,
                md_log_path=resolved / "decisions_log.md",
            )
            self.auth = AuthStore(db_path=db_path)
            self.chats = ChatStore(path=resolved / "chats_history.json")
            self.runtime_cfg = RuntimeConfigStore(path=resolved / "runtime_config.json")
            self.backups_dir = config.get_backups_dir(resolved)
        else:
            config.ensure_data_dir()
            self.memory = MemoryStore()
            self.auth = AuthStore(db_path=self.memory.db_path)
            self.chats = ChatStore()
            self.runtime_cfg = RuntimeConfigStore()
            self.backups_dir = config.get_backups_dir()

        cfg = self.runtime_cfg.get()
        self.suite = AgentMemoryHub(db_path=self.memory.db_path)
        self.voice = VoiceProfileStore(db_path=self.memory.db_path)
        self.videos_dir = config.get_generated_videos_dir(Path(data_dir).resolve() if data_dir is not None else None)
        # Migrate legacy single global repo once onto the lone legacy chat (never copied to new chats).
        if cfg.get("github_repo"):
            self.chats.migrate_legacy_repo_once(str(cfg["github_repo"]))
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
            "github_username": cfg.get("github_username") or config.get_github_username(),
            "tts_configured": bool((providers.get("gemini") or {}).get("configured")),
            "lessons": mem_stats["lessons"],
            "verified_lessons": mem_stats["verified"],
            "pending_lessons": mem_stats["candidates"],
            "stale_lessons": mem_stats["stale_count"],
            "needs_review_lessons": mem_stats["needs_review_count"],
            "total_memory_uses": mem_stats["total_uses"],
            "cache_entries": mem_stats["cache_entries"],
            "tools_count": len(self.registry.list_tools()),
            "search_engine": get_search_engine_label(),
            "auth_setup_required": not self.auth.has_owner(),
            "drive_backup_configured": backup.drive_status()["configured"],
            "providers_configured": [name for name, info in providers.items() if info["configured"]],
            "uptime_seconds": int(time.time() - self.started_at),
        }

    def build_status_payload(self) -> dict[str, Any]:
        health = self.build_health_payload()
        cfg = self.runtime_cfg.get()
        return {
            **health,
            "python_version": sys.version.split()[0],
            "auth_enabled": bool(config.get_access_token()) or self.auth.has_owner(),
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

    def tool_context(
        self,
        allow_write: bool = False,
        chat_id: str | None = None,
        session_repo: str = "",
        user_id: str = "owner",
        user_role: str = "owner",
        event_cb: Any = None,
    ) -> ToolContext:
        return ToolContext(
            source="web",
            allow_write=allow_write,
            memory_api=self.memory,
            chats_api=self.chats,
            status_fn=self.build_health_payload,
            chat_id=chat_id,
            session_repo=session_repo,
            user_id=user_id,
            user_role=user_role,
            event_cb=event_cb,
        )


def _manifest_json() -> dict[str, Any]:
    return {
        "name": "Zimil Ai — زميل دوز",
        "short_name": "Zimil Ai",
        "version": config.APP_VERSION,
        "description": "زميل دوز (Zimil Ai) — فريق 9 وكلاء ذكي بذاكرة علمية مستقلة وأمان عالي ومصادر موثوقة مجانية.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#030816",
        "theme_color": "#0ea5e9",
        "lang": "ar",
        "dir": "rtl",
        "icons": [
            {
                "src": "/icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
        ],
    }


def _meta_from_result(res: dict[str, Any]) -> dict[str, Any]:
    meta: dict[str, Any] = {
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
    if res.get("steps"):
        meta["steps"] = res["steps"]
    if res.get("usage"):
        meta["usage"] = res["usage"]
    if res.get("cost_usd") is not None:
        meta["cost_usd"] = res["cost_usd"]
    for key in ("agents", "confidence", "confirm_needed", "selftest", "profile_learned", "learning_nudge"):
        if res.get(key) is not None:
            meta[key] = res[key]
    return meta


def make_handler(app_state: DoozAppState):
    """Create a RequestHandler bound to the supplied DoozAppState."""

    index_path = config.UI_DIR / "index.html"
    icon_path = config.UI_DIR / "icon.svg"

    class DoozHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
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
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Dooz-Token, X-Dooz-Session")
                self.send_header("Vary", "Origin")

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")

        def _send_json(self, payload: Any, status: int = 200, extra_cookies: list[str] | None = None) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            if extra_cookies:
                for c in extra_cookies:
                    self.send_header("Set-Cookie", c)
            self._cors_headers()
            self._security_headers()
            self.end_headers()
            self._safe_write(raw)

        def _send_bytes(
            self,
            data: bytes,
            content_type: str,
            status: int = 200,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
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

        def _cookie_value(self, name: str) -> str:
            cookie_header = self.headers.get("Cookie") or ""
            if not cookie_header:
                return ""
            cookie = SimpleCookie()
            try:
                cookie.load(cookie_header)
            except Exception:
                return ""
            morsel = cookie.get(name)
            return morsel.value.strip() if morsel else ""

        def _session_cookie_header(self, token: str, clear: bool = False) -> str:
            proto = (self.headers.get("X-Forwarded-Proto") or "").lower()
            secure_flag = "; Secure" if proto == "https" else ""
            if clear:
                return f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0{secure_flag}"
            return f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={30 * 86400}{secure_flag}"

        def _token_matches_access_token(self) -> bool:
            required = config.get_access_token()
            if not required:
                return False
            auth = (self.headers.get("Authorization") or "").strip()
            candidate = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not candidate:
                candidate = (self.headers.get("X-Dooz-Token") or "").strip()
            if not candidate:
                candidate = self._cookie_value("dooz_token")
            return bool(candidate) and hmac.compare_digest(candidate, required)

        def _is_local_or_authed(self) -> bool:
            # Preserved for backward compatibility and unit-test patching.
            if config.get_access_token():
                return self._token_matches_access_token()
            client_ip = (self.client_address[0] if self.client_address else "").strip()
            return client_ip in ("127.0.0.1", "::1", "localhost")

        def _resolve_actor(self) -> dict[str, Any]:
            has_owner = app_state.auth.has_owner()
            tok_enabled = bool(config.get_access_token())
            session_tok = (self.headers.get("X-Dooz-Session") or "").strip() or self._cookie_value(SESSION_COOKIE_NAME)
            if session_tok:
                s_user = app_state.auth.get_session_user(session_tok)
                if s_user:
                    return {
                        "authenticated": True,
                        "user_id": s_user["id"],
                        "username": s_user["username"],
                        "display_name": s_user["display_name"],
                        "role": s_user["role"],
                        "is_owner": s_user["role"] == "owner",
                        "auth_mode": "session",
                        "has_owner": has_owner,
                        "token_auth_enabled": tok_enabled,
                    }

            if tok_enabled and self._token_matches_access_token():
                return {
                    "authenticated": True,
                    "user_id": "owner",
                    "username": "owner",
                    "display_name": "المالك",
                    "role": "owner",
                    "is_owner": True,
                    "auth_mode": "token",
                    "has_owner": has_owner,
                    "token_auth_enabled": tok_enabled,
                }

            if has_owner or tok_enabled:
                return {
                    "authenticated": False,
                    "user_id": "",
                    "username": "",
                    "display_name": "",
                    "role": "guest",
                    "is_owner": False,
                    "auth_mode": "required",
                    "has_owner": has_owner,
                    "token_auth_enabled": tok_enabled,
                }

            # Local open mode (no owner account created yet and no DOOZ_ACCESS_TOKEN).
            if self._is_local_or_authed():
                return {
                    "authenticated": True,
                    "user_id": "owner",
                    "username": "owner",
                    "display_name": "المالك (محلي)",
                    "role": "owner",
                    "is_owner": True,
                    "auth_mode": "local_open",
                    "has_owner": False,
                    "token_auth_enabled": False,
                }

            return {
                "authenticated": True,
                "user_id": "guest",
                "username": "guest",
                "display_name": "زائر",
                "role": "user",
                "is_owner": False,
                "auth_mode": "guest",
                "has_owner": False,
                "token_auth_enabled": False,
            }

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

            if path in ("/icon-192.png", "/icon-512.png"):
                png_path = config.UI_DIR / path.lstrip("/")
                if not png_path.exists():
                    self._send_json({"error": "الأيقونة غير موجودة."}, 404)
                    return
                self._send_bytes(png_path.read_bytes(), "image/png", extra_headers={"Cache-Control": "public, max-age=86400"})
                return

            if path.startswith("/media/video/"):
                fname = path.split("/media/video/", 1)[1]
                if "/" in fname or "\\" in fname or ".." in fname or not fname.endswith(".mp4"):
                    self._send_json({"error": "مسار غير صالح."}, 400)
                    return
                vid_path = (app_state.videos_dir / fname).resolve()
                if not str(vid_path).startswith(str(app_state.videos_dir.resolve())) or not vid_path.is_file():
                    self._send_json({"error": "الفيديو غير موجود."}, 404)
                    return
                self._send_bytes(vid_path.read_bytes(), "video/mp4", extra_headers={"Cache-Control": "public, max-age=3600"})
                return

            if path == "/manifest.json":
                self._send_json(_manifest_json())
                return

            if path == "/sw.js":
                sw_path = index_path.parent / "sw.js"
                if sw_path.is_file():
                    self._send_bytes(sw_path.read_bytes(), "application/javascript; charset=utf-8")
                else:
                    self._send_json({"error": "sw.js missing"}, 404)
                return

            if path == "/analyze-me":
                am_path = index_path.parent / "analyze-me.html"
                if am_path.is_file():
                    self._send_bytes(am_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "analyze-me.html missing"}, 404)
                return

            if path == "/coaches":
                ch_path = index_path.parent / "coaches.html"
                if ch_path.is_file():
                    self._send_bytes(ch_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "coaches.html missing"}, 404)
                return

            if path == "/health/mind":
                self._send_json(app_state.build_health_payload())
                return

            actor = self._resolve_actor()
            if path == "/api/auth/status":
                self._send_json(
                    {
                        "authenticated": actor["authenticated"],
                        "is_owner": actor["is_owner"],
                        "role": actor["role"],
                        "has_owner": actor["has_owner"],
                        "token_auth_enabled": actor["token_auth_enabled"],
                        "auth_mode": actor["auth_mode"],
                        "user": {
                            "id": actor["user_id"],
                            "username": actor["username"],
                            "display_name": actor["display_name"],
                            "role": actor["role"],
                        }
                        if actor["authenticated"] and actor["user_id"]
                        else None,
                    }
                )
                return

            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"]}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إدارة المستخدمين متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "users": app_state.auth.list_users()})
                return

            if path == "/api/status":
                if not is_owner:
                    self._send_json(app_state.build_health_payload())
                    return
                self._send_json(app_state.build_status_payload())
                return

            if path == "/api/chats":
                self._send_json(app_state.chats.summary_payload(uid, urole))
                return

            if path == "/api/chats/export":
                cid = (query.get("id") or [None])[0]
                filename, md = app_state.chats.export_markdown(cid, uid, urole)
                quoted = urllib.parse.quote(filename)
                self._send_bytes(
                    md.encode("utf-8"),
                    "text/markdown; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="dooz-chat.md"; filename*=UTF-8\'\'{quoted}'},
                )
                return

            if path == "/api/models":
                cfg = app_state.runtime_cfg.get()
                models = config.build_available_models(cfg.get("custom_models"))
                providers = config.detect_configured_providers()
                has_live = config.has_live_provider()
                for m in models:
                    m["configured"] = has_live if m["provider"] == "auto" else bool((providers.get(m["provider"]) or {}).get("configured"))
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "models": models,
                        "providers": providers if is_owner else {},
                    }
                )
                return

            if path == "/api/github/status":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                res = app_state.registry.execute("github_status", {}, app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole))
                cfg = app_state.runtime_cfg.get()
                res["linked_repo"] = active_repo
                res["linked_branch"] = active_branch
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
                    app_state.tool_context(user_id=uid, user_role=urole),
                )
                res["token_configured"] = bool(config.get_github_token())
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/file":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                repo = (query.get("repo") or [active_repo])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [active_branch])[0].strip()
                if not repo or not sub_path:
                    self._send_json({"ok": False, "error": "حدد المستودع ومسار الملف."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_read_file",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/repo":
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                repo = (query.get("repo") or [active_repo])[0].strip()
                sub_path = (query.get("path") or [""])[0].strip()
                branch = (query.get("branch") or [active_branch])[0].strip()
                if not repo:
                    self._send_json({"ok": False, "error": "لا يوجد مستودع محدد أو مرتبط بهذه الجلسة."}, 400)
                    return
                res = app_state.registry.execute(
                    "github_list_repo",
                    {"repo": repo, "path": sub_path, "branch": branch},
                    app_state.tool_context(session_repo=active_repo, user_id=uid, user_role=urole),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/memory":
                q = (query.get("q") or [""])[0]
                raw_status = (query.get("status") or [""])[0].strip().lower()
                kind_filter = (query.get("kind") or [""])[0].strip().lower() or None
                tag_filter = (query.get("tag") or [""])[0].strip().lower() or None
                if not is_owner:
                    status_filter = "verified"
                else:
                    status_filter = raw_status if raw_status in ("verified", "candidate", "stale") else None
                try:
                    limit = int((query.get("limit") or ["40"])[0])
                except ValueError:
                    limit = 40
                items = (
                    app_state.memory.search_lessons(q, limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                    if q
                    else app_state.memory.list_lessons(limit=limit, status=status_filter, kind=kind_filter, tag=tag_filter)
                )
                if is_owner and status_filter == "candidate":
                    for item in items:
                        item["conflicts"] = app_state.memory.detect_conflicts(int(item["id"]))
                self._send_json(
                    {
                        "items": items,
                        "stats": app_state.memory.stats(),
                        "categories": config.MEMORY_CATEGORIES,
                        "tags": app_state.memory.list_tags(status=None if status_filter == "stale" else status_filter),
                        "is_owner": is_owner,
                        "stale_days": config.DEFAULT_STALE_DAYS,
                    }
                )
                return

            if path == "/api/memory/conflicts":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص التعارضات متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                self._send_json({"ok": True, **app_state.memory.detect_conflicts(int(raw_id))})
                return

            if path == "/api/memory/export":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصدير الذاكرة متاح للمالك فقط."}, 403)
                    return
                payload = app_state.memory.export_memory()
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    extra_headers={"Content-Disposition": 'attachment; filename="dooz-memory.json"'},
                )
                return

            if path == "/api/backups":
                if not is_owner:
                    self._send_json({"ok": False, "error": "النسخ الاحتياطي متاح للمالك فقط."}, 403)
                    return
                d_stat = backup.drive_status()
                d_files: list[dict[str, Any]] = []
                d_err = ""
                if d_stat["configured"]:
                    try:
                        d_files = backup.drive_list_backups()
                    except Exception as exc:
                        d_err = sanitize_output(str(exc))
                self._send_json(
                    {
                        "ok": True,
                        "local": backup.list_local_backups(app_state.backups_dir),
                        "drive": {**d_stat, "files": d_files, "error": d_err},
                    }
                )
                return

            if path == "/api/backups/local/download":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fname = (query.get("filename") or [""])[0].strip()
                try:
                    raw = backup.read_local_backup_bytes(fname, app_state.backups_dir)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 404)
                    return
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )
                return

            if path == "/api/usage":
                if not is_owner:
                    self._send_json({"ok": False, "error": "لوحة الاستهلاك والتكلفة متاحة للمالك فقط."}, 403)
                    return
                try:
                    days = int((query.get("days") or ["7"])[0])
                except ValueError:
                    days = 7
                self._send_json({"ok": True, **app_state.memory.usage_summary(days=days)})
                return

            if path == "/api/tools":
                self._send_json(
                    {
                        "tools": app_state.registry.list_tools(),
                        "plugin_errors": list(app_state.registry.plugin_errors),
                    }
                )
                return

            if path == "/api/agents":
                from agents import AGENT_ROSTER
                counts = app_state.suite.agent_memory_counts()
                enriched = [{**a, "memory_count": counts.get(a["id"], 0)} for a in AGENT_ROSTER]
                self._send_json({"ok": True, "agents": enriched, "total": len(enriched), "votes": app_state.suite.list_peer_votes(10)})
                return

            if path == "/api/providers/guide":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إعداد المزودين متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "providers": get_providers_setup_guide()})
                return

            if path == "/api/github/diff":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ملخص diff متاح للمالك فقط."}, 403)
                    return
                repo_q = (query.get("repo") or [""])[0].strip()
                br_q = (query.get("branch") or [""])[0].strip()
                self._send_json(get_github_diff_summary(repo_q, br_q))
                return

            if path == "/api/practice/history":
                self._send_json({"ok": True, "platforms": PRACTICE_PLATFORMS, "items": app_state.suite.list_practice(25)})
                return

            if path == "/api/agents/memories":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ذاكرة الوكلاء الخاصة متاحة للمالك فقط."}, 403)
                    return
                aid = (query.get("agent_id") or [""])[0].strip() or None
                self._send_json({"ok": True, "items": app_state.suite.list_agent_memories(aid, 60), "counts": app_state.suite.agent_memory_counts()})
                return

            if path == "/api/agents/votes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التصويت الداخلي متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": app_state.suite.list_peer_votes(30)})
                return

            if path == "/api/audit/status":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المراجعة الدورية متاحة للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                interval_h = int(cfg.get("audit_interval_hours") or 72)
                last_at = float(cfg.get("last_model_audit_at") or 0.0)
                cleanup_h = int(cfg.get("cleanup_interval_hours") or 240)
                last_clean = float(cfg.get("last_cleanup_at") or 0.0)
                self._send_json({
                    "ok": True,
                    "interval_hours": interval_h,
                    "last_run_at": last_at,
                    "cleanup_interval_hours": cleanup_h,
                    "last_cleanup_at": last_clean,
                    "hr_coaching_tools": HR_COACHING_TOOLS,
                    "pending": app_state.suite.list_audit_findings("pending", 40),
                    "history": app_state.suite.list_audit_findings(None, 40),
                })
                return

            if path == "/api/tools/helper":
                q_name = (query.get("name") or [""])[0].strip()
                self._send_json({"ok": True, "items": get_missing_tool_helper(q_name)})
                return

            if path == "/api/playbooks":
                self._send_json({"ok": True, "items": list_playbooks(app_state.memory.db_path, 60)})
                return

            if path == "/api/memory/graph":
                if not is_owner:
                    self._send_json({"ok": False, "error": "خريطة المعرفة متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_knowledge_graph(app_state.memory.db_path, 80)})
                return

            if path == "/api/regression":
                self._send_json({"ok": True, "items": list_regression_checks(app_state.memory.db_path, 60)})
                return

            if path == "/api/connectors/guide":
                q_conn = (query.get("q") or [""])[0]
                self._send_json(get_connector_guide(q_conn))
                return

            if path == "/api/drift/scan":
                days = int((query.get("days") or ["14"])[0] or "14")
                self._send_json(check_memory_drift(app_state.memory, max_age_days=days))
                return

            if path == "/api/agents/leaderboard":
                self._send_json(get_agent_leaderboard(app_state.memory.db_path))
                return

            if path == "/api/voice/presets":
                self._send_json({"ok": True, "items": VOICE_PRESET_CATALOG})
                return

            if path == "/api/templates":
                self._send_json({"ok": True, "items": ZIMIL_TEMPLATES})
                return

            if path == "/api/docs":
                self._send_json({"ok": True, "items": list_personal_docs(app_state.memory.db_path)})
                return

            if path == "/api/routines":
                self._send_json({"ok": True, "items": list_routines(app_state.memory.db_path)})
                return

            if path == "/api/digest/telegram/preview":
                self._send_json({"ok": True, "preview": build_daily_digest_text(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/live/files":
                self._send_json(get_live_file_activity(Path(__file__).resolve().parent))
                return

            if path == "/api/goals":
                if not is_owner:
                    self._send_json({"ok": False, "error": "محرك الأهداف متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_goal_plans(app_state.memory.db_path)})
                return

            if path == "/api/hub/packs":
                self._send_json({"ok": True, "items": list_hub_packs(app_state.memory.db_path, user_id=uid)})
                return

            if path == "/api/brain/starter":
                self._send_json({"ok": True, **export_starter_brain_bundle(app_state.memory.db_path)})
                return

            if path == "/api/brain/shared":
                q_sb = (query.get("q") or [""])[0].strip()
                items_sb = (
                    query_shared_brain(app_state.memory.db_path, q_sb, limit=20)
                    if q_sb
                    else list_shared_entries(app_state.memory.db_path, status="all", include_pending=is_owner, limit=50)
                )
                self._send_json({"ok": True, "items": items_sb, "is_owner": is_owner})
                return

            if path == "/api/coaches/partner":
                self._send_json({"ok": True, "items": list_partner_sessions(app_state.memory.db_path, uid)})
                return

            if path == "/api/coaches/partner/qr":
                code_q = (query.get("code") or [""])[0].strip().upper()
                host_hdr = str(self.headers.get("Host") or "127.0.0.1:8080")
                scheme = "https" if (self.headers.get("X-Forwarded-Proto") == "https") else "http"
                join_url = f"{scheme}://{host_hdr}/coaches?join={urllib.parse.quote(code_q)}"
                self._send_json(render_partner_qr_svg(join_url))
                return

            if path == "/api/analytics/summary":
                self._send_json({"ok": True, **get_anonymous_analytics(app_state.memory.db_path)})
                return

            if path == "/api/coaches/interview":
                self._send_json({
                    "ok": True,
                    "fields": list_interview_fields(),
                    "items": list_interview_sessions(app_state.memory.db_path, uid),
                })
                return

            if path == "/api/coaches/habits":
                self._send_json({"ok": True, **get_habit_dashboard(app_state.memory.db_path, uid)})
                return

            if path == "/api/analyze/sessions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
                    return
                self._send_json({
                    "ok": True,
                    "items": list_analysis_sessions(app_state.memory.db_path, owner_id=uid),
                    "progress": get_progress_timeline(app_state.memory.db_path, owner_id=uid),
                    "style_profile": get_user_style_profile(app_state.memory.db_path, owner_id=uid),
                    "self_upgrades": ANALYZER_SELF_UPGRADES,
                })
                return

            if path == "/api/phone/permissions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إدارة أذونات الهاتف متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_phone_permissions(app_state.memory.db_path, owner_id=uid)})
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "الملاحظات متاحة للمالك فقط."}, 403)
                    return
                nq = (query.get("q") or [""])[0]
                self._send_json({"ok": True, "items": list_notes(app_state.memory.db_path, owner_id=uid, query=nq)})
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": list_tasks(app_state.memory.db_path, owner_id=uid)})
                return

            if path == "/api/savings/cost":
                self._send_json({"ok": True, **compute_cost_tracker(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/workspace/snapshot":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تحميل نسخة المشروع متاح للمالك فقط."}, 403)
                    return
                zbytes = build_workspace_snapshot_zip(Path(__file__).resolve().parent)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", 'attachment; filename="zimil-snapshot.zip"')
                self.send_header("Content-Length", str(len(zbytes)))
                self._security_headers()
                self.end_headers()
                self._safe_write(zbytes)
                return

            if path == "/api/brain/pack/export":
                tag_q = (query.get("tag") or [""])[0]
                pack = export_brain_pack(app_state.memory, app_state.memory.db_path, tag=tag_q)
                raw = json.dumps(pack, ensure_ascii=False, indent=2).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="zimil-brain-pack.json"')
                self.send_header("Content-Length", str(len(raw)))
                self._security_headers()
                self.end_headers()
                self._safe_write(raw)
                return

            if path == "/api/voice/profile":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إعدادات بصمة الصوت متاحة للمالك فقط."}, 403)
                    return
                self._send_json({
                    "ok": True,
                    "settings": app_state.voice.get_settings(uid),
                    "samples": app_state.voice.list_samples(uid),
                    "moods": MOOD_LABELS_AR,
                })
                return

            if path == "/api/savings":
                self._send_json({"ok": True, **compute_quota_savings(app_state.memory, app_state.memory.db_path)})
                return

            if path == "/api/memory/export/jsonl":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصدير عقل Zimil متاح للمالك فقط."}, 403)
                    return
                jsonl_data = export_brain_jsonl(app_state.memory, app_state.memory.db_path)
                self._send_bytes(
                    jsonl_data.encode("utf-8"),
                    "application/x-ndjson; charset=utf-8",
                    extra_headers={"Content-Disposition": 'attachment; filename="zimil-brain-dataset.jsonl"'},
                )
                return

            if path == "/api/decisions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "سجل القرارات متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "items": app_state.memory.list_decision_log(40)})
                return

            if path == "/api/memory/digest":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ملخص التعلم متاح للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, **app_state.memory.learning_digest()})
                return

            if path == "/api/profile":
                self._send_json({"ok": True, "user_id": uid, "items": app_state.memory.get_user_profile(uid)})
                return

            if path == "/api/models/radar":
                if not is_owner:
                    self._send_json({"ok": False, "error": "رادار النماذج متاح للمالك فقط."}, 403)
                    return
                all_items = app_state.memory.list_discovered_models()
                bench_map = {b["model_id"]: b for b in app_state.memory.provider_benchmark(14)}
                for m in all_items:
                    bm = bench_map.get(m["id"])
                    if bm:
                        m["requests"] = bm["requests"]
                        m["success_rate"] = bm["success_rate"]
                        m["is_broken"] = bool(bm["requests"] >= 5 and bm["success_rate"] < 35.0)
                    else:
                        m["is_broken"] = False
                pending = [m for m in all_items if m.get("status") == "pending"]
                approved = [m for m in all_items if m.get("status") == "approved"]
                dismissed = [m for m in all_items if m.get("status") == "dismissed"]
                cur_fb = list(app_state.runtime_cfg.get().get("fallback_models") or [])
                self._send_json({
                    "ok": True,
                    "items": pending,
                    "all_items": all_items,
                    "pending": pending,
                    "approved": approved,
                    "dismissed": dismissed,
                    "counts": {"pending": len(pending), "approved": len(approved), "dismissed": len(dismissed)},
                    "fallback_count": len(cur_fb),
                    "fallback_max": config.MAX_FALLBACK_MODELS,
                    "fallback_models": cur_fb,
                })
                return

            if path == "/api/time":
                from providers_extra import get_synced_time_info
                force = (query.get("force") or ["0"])[0] == "1"
                self._send_json({"ok": True, **get_synced_time_info(force=force)})
                return

            if path == "/api/reminders":
                rems = app_state.memory.build_proactive_reminders(
                    drive_configured=bool(backup.drive_status().get("configured")) if is_owner else None
                )
                self._send_json({"ok": True, "items": rems})
                return

            if path == "/api/skills":
                from providers_extra import list_installed_skills
                self._send_json({
                    "ok": True,
                    "installed": list_installed_skills(config.SKILLS_DIR),
                    "curated": config.CURATED_GITHUB_SKILLS,
                })
                return

            if path == "/api/benchmark":
                if not is_owner:
                    self._send_json({"ok": False, "error": "مقارنة الأداء متاحة للمالك فقط."}, 403)
                    return
                b_snap = app_state.router.breaker.snapshot()
                rows = app_state.memory.provider_benchmark(14)
                for r in rows:
                    st = b_snap.get(r["model_id"]) or {}
                    r["breaker_state"] = st.get("state") or "closed"
                    r["retry_in_seconds"] = int(st.get("retry_in_seconds") or 0)
                    r["last_error"] = str(st.get("last_error") or "")[:120]
                self._send_json({"ok": True, "items": rows})
                return

            if path == "/api/user/connections":
                self._send_json({"ok": True, "items": app_state.memory.get_user_connections(uid)})
                return

            if path == "/api/image/file":
                import mimetypes
                name = Path((query.get("name") or [""])[0]).name
                gen_dir = config.get_generated_dir().resolve()
                target = (gen_dir / name).resolve()
                if not name or target.parent != gen_dir or not target.is_file():
                    self._send_json({"ok": False, "error": "الصورة غير موجودة."}, 404)
                    return
                ctype = mimetypes.guess_type(target.name)[0] or "image/png"
                raw = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/settings":
                cfg = app_state.runtime_cfg.get()
                active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                self._send_json(
                    {
                        "active_model": cfg["active_model"],
                        "fallback_models": cfg.get("fallback_models") or [],
                        "thinking_level": cfg["thinking_level"],
                        "thinking_levels": list(config.VALID_THINKING_LEVELS),
                        "include_thoughts": bool(cfg.get("include_thoughts", True)),
                        "auto_failover": bool(cfg.get("auto_failover", True)),
                        "auto_approve_audited_lessons": bool(cfg.get("auto_approve_audited_lessons", False)),
                        "max_history": int(cfg.get("max_history", 20)),
                        "voice_enabled": bool(cfg.get("voice_enabled", False)),
                        "tts_model": cfg.get("tts_model") or config.DEFAULT_TTS_MODELS[0]["id"],
                        "tts_models": config.DEFAULT_TTS_MODELS,
                        "tts_voice": cfg.get("tts_voice") or config.DEFAULT_TTS_VOICES[0]["id"],
                        "tts_voices": config.DEFAULT_TTS_VOICES,
                        "tts_style": cfg.get("tts_style") or "msa_modern",
                        "tts_configured": bool((config.detect_configured_providers().get("gemini") or {}).get("configured")),
                        "github_repo": active_repo,
                        "github_branch": active_branch,
                        "github_username": cfg.get("github_username") or config.get_github_username(),
                        "github_token_configured": bool(config.get_github_token()),
                        "system_directive": config.load_system_directive(),
                        "can_edit_directive": is_owner,
                        "is_owner": is_owner,
                        "role": urole,
                        "auth_mode": actor["auth_mode"],
                        "has_owner": actor["has_owner"],
                        "user": {
                            "id": uid,
                            "username": actor["username"],
                            "display_name": actor["display_name"],
                            "role": urole,
                        },
                        "categories": config.MEMORY_CATEGORIES,
                        "drive_backup_configured": backup.drive_status()["configured"],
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

            if path == "/api/telegram/webhook":
                # Public sandboxed Telegram Bot webhook (read-only, zero tools, optional secret header check)
                import os as _os
                expected_sec = (_os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
                got_sec = str(self.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
                if expected_sec and got_sec != expected_sec:
                    self._send_json({"ok": False, "error": "Unauthorized webhook secret"}, 403)
                    return
                msg_obj = body.get("message") or body.get("edited_message") or {}
                txt_tg = str(msg_obj.get("text") or "").strip()
                chat_id_tg = str((msg_obj.get("chat") or {}).get("id") or "")
                if not txt_tg or not chat_id_tg:
                    self._send_json({"ok": True, "ignored": True})
                    return
                if len(txt_tg) > 600:
                    txt_tg = txt_tg[:600]
                now_ts = time.time()
                bkey = f"tg:{chat_id_tg}"
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(bkey, []) if now_ts - t < 60.0]
                    if len(bucket) >= 12:
                        self._send_json({"ok": True, "rate_limited": True})
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[bkey] = bucket
                tg_ctx = ToolContext(source="guest", allow_write=False, memory_api=None, chats_api=None, session_repo="", user_id=bkey, user_role="user")
                res_tg = app_state.router.generate([{"role": "user", "content": txt_tg}], txt_tg, tg_ctx, allow_cache=True)
                reply_tg = str(res_tg.get("reply") or "")[:3800]
                tok_tg = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
                if tok_tg and reply_tg:
                    try:
                        import urllib.request as _ur
                        req_tg = _ur.Request(
                            f"https://api.telegram.org/bot{tok_tg}/sendMessage",
                            data=json.dumps({"chat_id": chat_id_tg, "text": reply_tg}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with _ur.urlopen(req_tg, timeout=6):
                            pass
                    except Exception:
                        pass
                self._send_json({"ok": True, "chat_id": chat_id_tg, "reply": reply_tg, "source": str(res_tg.get("source") or res_tg.get("model") or "local")})
                return

            if path == "/api/guest/chat":
                # Sandboxed read-only Guest Widget API (for external sites like Dooz Fix Phone on Cloudflare).
                # Publicly callable (no owner cookie needed), ZERO tools, zero file/repo/env access,
                # strict per-IP rate limit (default 12 rpm) & 600-char prompt cap.
                msg = str(body.get("message") or "").strip()
                if not msg:
                    self._send_json({"ok": False, "error": "اكتب سؤالك أولاً."}, 400)
                    return
                if len(msg) > 600:
                    self._send_json({"ok": False, "error": "الرسالة طويلة جداً للضيف (الحد 600 حرف)."}, 400)
                    return
                client_ip = str(self.headers.get("CF-Connecting-IP") or self.client_address[0] or "anon")
                import os as _os
                rpm = max(3, min(60, int(_os.environ.get("DOOZ_GUEST_RPM") or "12")))
                now_ts = time.time()
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(client_ip, []) if now_ts - t < 60.0]
                    if len(bucket) >= rpm:
                        self._send_json({"ok": False, "error": "تجاوزت الحد المؤقت للزوار — انتظر دقيقة وجرب تاني."}, 429)
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[client_ip] = bucket
                guest_ctx = ToolContext(
                    source="guest",
                    allow_write=False,
                    memory_api=None,
                    chats_api=None,
                    session_repo="",
                    user_id="guest-widget",
                    user_role="user",
                )
                res_g = app_state.router.generate([{"role": "user", "content": msg}], msg, guest_ctx, allow_cache=True)
                self._send_json({
                    "ok": True,
                    "reply": str(res_g.get("reply") or ""),
                    "source": str(res_g.get("source") or res_g.get("model") or "guest"),
                    "latency_ms": int(res_g.get("latency_ms") or 0),
                })
                return

            if path == "/api/auth/setup":
                if app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تم إعداد حساب المالك بالفعل."}, 409)
                    return
                if not self._is_local_or_authed():
                    self._send_json({"ok": False, "error": "إعداد حساب المالك لأول مرة مسموح من الجهاز المحلي فقط."}, 403)
                    return
                try:
                    owner = app_state.auth.setup_owner(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                        str(body.get("display_name") or ""),
                    )
                    token = app_state.auth.create_session_for_user(owner["id"])
                    self._send_json(
                        {"ok": True, "user": owner, "is_owner": True},
                        extra_cookies=[self._session_cookie_header(token)],
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 409)
                return

            if path == "/api/auth/login":
                # Support username/password accounts AND legacy DOOZ_ACCESS_TOKEN login.
                if body.get("username") or body.get("password"):
                    res = app_state.auth.authenticate(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                    )
                    if not res:
                        self._send_json({"ok": False, "error": "بيانات الدخول غير صحيحة."}, 401)
                        return
                    token, user = res
                    self._send_json(
                        {"ok": True, "user": user, "is_owner": user["role"] == "owner"},
                        extra_cookies=[self._session_cookie_header(token)],
                    )
                    return

                required = config.get_access_token()
                if not required:
                    if app_state.auth.has_owner():
                        self._send_json({"ok": False, "error": "أدخل اسم المستخدم وكلمة المرور."}, 400)
                        return
                    self._send_json({"ok": True, "auth_enabled": False})
                    return
                provided = str(body.get("token") or "").strip()
                if not provided or not hmac.compare_digest(provided, required):
                    self._send_json({"ok": False, "error": "رمز الدخول غير صحيح."}, 401)
                    return
                proto = (self.headers.get("X-Forwarded-Proto") or "").lower()
                secure_flag = "; Secure" if proto == "https" else ""
                self._send_json(
                    {"ok": True, "auth_enabled": True, "is_owner": True},
                    extra_cookies=[f"dooz_token={provided}; HttpOnly; SameSite=Lax; Path=/{secure_flag}"],
                )
                return

            if path == "/api/auth/logout":
                tok = (self.headers.get("X-Dooz-Session") or "").strip() or self._cookie_value(SESSION_COOKIE_NAME)
                if tok:
                    app_state.auth.revoke_session(tok)
                self._send_json(
                    {"ok": True},
                    extra_cookies=[
                        self._session_cookie_header("", clear=True),
                        "dooz_token=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                    ],
                )
                return

            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"]}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if path == "/api/auth/owner/update":
                if not is_owner or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تعديل بيانات المالك متاح لحساب المالك فقط."}, 403)
                    return
                if uid == "owner":
                    self._send_json({"ok": False, "error": "سجّل دخولك بحساب المالك أولاً."}, 401)
                    return
                try:
                    updated = app_state.auth.update_owner(
                        owner_id=uid,
                        current_password=str(body.get("current_password") or ""),
                        new_username=str(body.get("new_username") or ""),
                        new_password=str(body.get("new_password") or ""),
                        new_display_name=str(body.get("new_display_name") or ""),
                    )
                    fresh_token = app_state.auth.create_session_for_user(updated["id"])
                    self._send_json(
                        {"ok": True, "user": updated, "is_owner": True},
                        extra_cookies=[self._session_cookie_header(fresh_token)],
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة المستخدمين متاحة للمالك فقط."}, 403)
                    return
                try:
                    created = app_state.auth.create_user(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                        str(body.get("display_name") or ""),
                        role="user",
                    )
                    self._send_json({"ok": True, "created": created, "users": app_state.auth.list_users()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/reset":
                payload = app_state.chats.clear_active_chat(uid, urole)
                self._send_json({"ok": True, **payload})
                return

            if path == "/api/chats/new":
                try:
                    title = body.get("title")
                    repo = str(body.get("github_repo") or body.get("repo") or "").strip()
                    branch = str(body.get("github_branch") or body.get("branch") or "").strip()
                    self._send_json(
                        app_state.chats.create_chat(
                            str(title) if title else None,
                            github_repo=repo,
                            github_branch=branch,
                            user_id=uid,
                            user_role=urole,
                        )
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/chats/switch":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.switch_chat(cid, uid, urole))
                return

            if path == "/api/chats/repo":
                try:
                    cid = str(body.get("id") or "").strip() or None
                    raw_repo = str(body.get("repo") or "").strip()
                    branch = str(body.get("branch") or "").strip()
                    updated = app_state.chats.set_chat_repo(raw_repo, branch=branch, chat_id=cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, **updated, **app_state.chats.summary_payload(uid, urole)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/chats/rename":
                try:
                    cid = str(body.get("id") or "").strip()
                    title = str(body.get("title") or "").strip()
                    self._send_json(app_state.chats.rename_chat(cid, title, uid, urole))
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/chats/delete":
                cid = str(body.get("id") or "").strip()
                self._send_json(app_state.chats.delete_chat(cid, uid, urole))
                return

            if path == "/api/models":
                try:
                    new_custom = str(body.get("add_model") or "").strip()
                    if new_custom:
                        if not is_owner:
                            self._send_json({"error": "إضافة نماذج مخصصة متاح للمالك فقط."}, 403)
                            return
                        app_state.runtime_cfg.add_custom_model(
                            new_custom, provider=body.get("provider"), label=body.get("label")
                        )
                    patch: dict[str, Any] = {}
                    if "active_model" in body:
                        active_id = str(body.get("active_model") or "").strip()
                        if active_id:
                            known_ids = {m["id"] for m in config.build_available_models(app_state.runtime_cfg.get().get("custom_models"))}
                            if active_id not in known_ids:
                                if not is_owner:
                                    self._send_json({"error": "النموذج غير معروف."}, 400)
                                    return
                                app_state.runtime_cfg.add_custom_model(active_id)
                            else:
                                patch["active_model"] = active_id
                    if "fallback_models" in body and is_owner:
                        patch["fallback_models"] = body["fallback_models"]
                    if "auto_failover" in body and is_owner:
                        patch["auto_failover"] = body["auto_failover"]
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    cfg = app_state.runtime_cfg.get()
                    models = config.build_available_models(cfg.get("custom_models"))
                    providers = config.detect_configured_providers()
                    has_live = config.has_live_provider()
                    for m in models:
                        m["configured"] = has_live if m["provider"] == "auto" else bool((providers.get(m["provider"]) or {}).get("configured"))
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
                    kind = str(body.get("kind") or "lesson").strip()
                    title = str(body.get("title") or "").strip()
                    root_cause = str(body.get("root_cause") or "").strip()
                    fix = str(body.get("fix") or "").strip()
                    tags = body.get("tags") or ""
                    raw_status = str(body.get("status") or ("verified" if is_owner else "candidate")).strip().lower()
                    status_val = (raw_status if raw_status in ("verified", "candidate") else "verified") if is_owner else "candidate"
                    source_model = str(body.get("source_model") or (actor["username"] or "user")).strip()
                    evidence = str(body.get("evidence") or ("user_manual" if status_val == "verified" else "user_suggestion")).strip()
                    conflicts = app_state.memory.detect_conflicts({"kind": kind, "title": title, "root_cause": root_cause, "fix": fix, "tags": tags})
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
                            "conflicts": conflicts,
                            "items": app_state.memory.list_lessons(40, status=None if is_owner else "verified"),
                            "stats": app_state.memory.stats(),
                            "tags": app_state.memory.list_tags(status=None if is_owner else "verified"),
                        }
                    )
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/memory/verify":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اعتماد الدروس متاح للمالك فقط."}, 403)
                    return
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                merge_into_id = None
                if body.get("merge_into_id") is not None:
                    try:
                        merge_into_id = int(body["merge_into_id"])
                    except (TypeError, ValueError):
                        self._send_json({"ok": False, "error": "معرّف الدمج غير صالح."}, 400)
                        return
                replace_id = None
                if body.get("replace_id") is not None:
                    try:
                        replace_id = int(body["replace_id"])
                    except (TypeError, ValueError):
                        self._send_json({"ok": False, "error": "معرّف الاستبدال غير صالح."}, 400)
                        return

                conflicts = app_state.memory.detect_conflicts(lesson_id)
                if body.get("require_clean") and not body.get("force") and merge_into_id is None and replace_id is None:
                    if conflicts["status"] in ("conflict", "duplicate"):
                        self._send_json({"ok": False, "needs_confirmation": True, "conflicts": conflicts}, 409)
                        return

                prev_row = app_state.memory.get_lesson(lesson_id)
                prev_status = str((prev_row or {}).get("status") or "candidate")
                updated = app_state.memory.verify_lesson(lesson_id, merge_into_id=merge_into_id, replace_id=replace_id)
                if not updated:
                    self._send_json({"ok": False, "error": "الدرس غير موجود."}, 404)
                    return
                decision_id = app_state.memory.record_decision(
                    action="verify_lesson",
                    title=str(updated.get("title") or f"درس #{lesson_id}"),
                    summary="تم اعتماد الدرس في الذاكرة الدائمة (متاح التراجع خلال 5 دقائق)",
                    lesson_id=lesson_id,
                    prev_status=prev_status,
                    new_status="verified",
                    user_id=uid,
                )
                self._send_json(
                    {
                        "ok": True,
                        "verified": updated,
                        "decision_id": decision_id,
                        "conflicts": conflicts,
                        "items": app_state.memory.list_lessons(40),
                        "stats": app_state.memory.stats(),
                        "tags": app_state.memory.list_tags(),
                    }
                )
                return

            if path == "/api/memory/audit":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص المِستر متاح للمالك فقط."}, 403)
                    return
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                try:
                    max_rounds = max(1, min(5, int(body.get("max_rounds") or 5)))
                except (TypeError, ValueError):
                    max_rounds = 5
                allow_web = body.get("allow_web", True) is not False
                res = app_state.router.audit_lesson(lesson_id, max_rounds=max_rounds, allow_web=allow_web)
                if not res.get("ok"):
                    self._send_json(res, 404)
                    return
                self._send_json({**res, "stats": app_state.memory.stats()})
                return

            if path == "/api/memory/feedback":
                try:
                    lesson_id = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف الدرس غير صالح."}, 400)
                    return
                vote = str(body.get("vote") or "").strip().lower()
                if vote == "reviewed" and not is_owner:
                    self._send_json({"ok": False, "error": "تأكيد صلاحية الدرس متاح للمالك فقط."}, 403)
                    return
                try:
                    updated = app_state.memory.record_feedback(lesson_id, vote)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if not updated:
                    self._send_json({"ok": False, "error": "الدرس غير موجود."}, 404)
                    return
                self._send_json({"ok": True, "item": updated, "stats": app_state.memory.stats()})
                return

            if path == "/api/memory/import":
                if not is_owner:
                    self._send_json({"ok": False, "error": "استيراد الذاكرة متاح للمالك فقط."}, 403)
                    return
                try:
                    target_payload = body.get("data") if "data" in body else body
                    result = app_state.memory.import_memory(target_payload)
                    self._send_json({"ok": True, **result, "stats": app_state.memory.stats(), "tags": app_state.memory.list_tags()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/backups/local":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                created = backup.create_local_backup(app_state.memory, app_state.backups_dir)
                self._send_json({"ok": True, "backup": created, "local": backup.list_local_backups(app_state.backups_dir)})
                return

            if path == "/api/backups/local/restore":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fname = str(body.get("filename") or "").strip()
                try:
                    res = backup.restore_local_backup(app_state.memory, fname, app_state.backups_dir)
                    self._send_json({"ok": True, **res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 404)
                return

            if path == "/api/backups/drive/upload":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                try:
                    res = backup.drive_upload_backup(app_state.memory)
                    self._send_json(res)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/backups/drive/restore":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                fid = str(body.get("file_id") or "").strip()
                try:
                    res = backup.drive_restore_backup(app_state.memory, fid)
                    self._send_json({"ok": True, **res, "stats": app_state.memory.stats()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 502)
                return

            if path == "/api/tools/toggle":
                if not is_owner:
                    self._send_json({"error": "تفعيل أو تعطيل الأدوات متاح للمالك فقط."}, 403)
                    return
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
                active = app_state.chats.get_active_chat(uid, urole)
                allow_write = tool.permission == "workspace_write" and is_owner
                res = app_state.registry.execute(
                    name,
                    args,
                    app_state.tool_context(
                        allow_write=allow_write,
                        chat_id=active["id"],
                        session_repo=active.get("github_repo") or "",
                        user_id=uid,
                        user_role=urole,
                    ),
                )
                self._send_json(res, status=200 if res.get("ok") else 400)
                return

            if path == "/api/github/link":
                # Binds ONLY to the active session/page — never leaks across sessions!
                try:
                    raw_repo = str(body.get("repo") or "").strip()
                    branch = str(body.get("branch") or "").strip()
                    cid = str(body.get("chat_id") or "").strip() or None
                    updated = app_state.chats.set_chat_repo(raw_repo, branch=branch, chat_id=cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, **updated})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/github/connect":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ربط حساب GitHub مسموح للمالك فقط."}, 403)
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
                    audio_bytes, mime, meta = synthesize_tts_gemini(text=text, model_id=tts_model, voice=tts_voice, style_key=tts_style)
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

            if path == "/api/decisions/undo":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التراجع متاح للمالك فقط."}, 403)
                    return
                try:
                    did = int(body.get("id"))
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "معرّف القرار غير صالح."}, 400)
                    return
                res_u = app_state.memory.undo_decision(did)
                self._send_json({**res_u, "decisions": app_state.memory.list_decision_log(40), "items": app_state.memory.list_lessons(40), "stats": app_state.memory.stats()}, status=200 if res_u.get("ok") else 400)
                return

            if path == "/api/memory/parse":
                parsed = app_state.memory.parse_natural_lesson(str(body.get("text") or ""))
                self._send_json(parsed, status=200 if parsed.get("ok") else 400)
                return

            if path == "/api/feedback/message":
                vote = str(body.get("vote") or "").strip().lower()
                if vote == "down":
                    app_state.memory.record_mistake_pattern(
                        uid,
                        str(body.get("prompt") or ""),
                        str(body.get("note") or "قيّم المستخدم هذا الرد بأنه غير دقيق أو غير مناسب (👎)"),
                        str(body.get("model") or ""),
                    )
                self._send_json({"ok": True, "vote": vote})
                return

            if path == "/api/profile":
                if not app_state.memory.upsert_profile_fact(
                    uid,
                    str(body.get("category") or "preference"),
                    str(body.get("key") or "note"),
                    str(body.get("value") or ""),
                    source="manual",
                    confidence=1.0,
                ):
                    self._send_json({"ok": False, "error": "بيانات الملاحظة غير مكتملة."}, 400)
                    return
                self._send_json({"ok": True, "items": app_state.memory.get_user_profile(uid)})
                return

            if path == "/api/profile/clear":
                cleared = app_state.memory.clear_user_profile(uid)
                self._send_json({"ok": True, "cleared": cleared, "items": []})
                return

            if path == "/api/models/radar/scan":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص الرادار متاح للمالك فقط."}, 403)
                    return
                from providers_extra import scan_free_models_radar
                known = {m["id"] for m in config.DEFAULT_MODEL_CATALOG}
                scan = scan_free_models_radar(existing_ids=known)
                cands = []
                for it in scan.get("candidates") or []:
                    cands.append({
                        "id": it.get("id"),
                        "provider": it.get("provider"),
                        "label": it.get("label"),
                        "tier": it.get("tier") or "balanced",
                        "summary": it.get("summary") or it.get("install_hint") or "",
                        "install_steps": it.get("install_steps") or it.get("install_hint") or "",
                        "auto_addable": it.get("auto_addable", True),
                    })
                added = app_state.memory.save_discovered_models(cands)
                self._send_json({
                    "ok": True,
                    "new_count": added,
                    "scanned_sources": scan.get("sources_checked") or [],
                    "errors": scan.get("errors") or [],
                    "items": app_state.memory.list_discovered_models(),
                })
                return

            if path == "/api/models/radar/resolve":
                if not is_owner:
                    self._send_json({"ok": False, "error": "قرار النماذج متاح للمالك فقط."}, 403)
                    return
                mid = str(body.get("id") or "").strip()
                action = str(body.get("action") or "").strip().lower()
                res_m = app_state.memory.resolve_discovered_model(mid, action)
                cur_cfg = app_state.runtime_cfg.get()
                fbs = list(cur_cfg.get("fallback_models") or [])
                if res_m.get("ok") and action == "approve":
                    if mid not in fbs:
                        if len(fbs) >= config.MAX_FALLBACK_MODELS:
                            self._send_json({"ok": False, "error": f"وصلت للحد الأقصى ({config.MAX_FALLBACK_MODELS} نموذج احتياطي). احذف واحداً أولاً من المضافة."}, 400)
                            return
                        fbs.append(mid)
                        app_state.runtime_cfg.update({"fallback_models": fbs})
                elif res_m.get("ok") and action in ("remove", "dismiss"):
                    if mid in fbs:
                        fbs = [x for x in fbs if x != mid]
                        app_state.runtime_cfg.update({"fallback_models": fbs})
                cur_fb = list(app_state.runtime_cfg.get().get("fallback_models") or [])
                all_items = app_state.memory.list_discovered_models()
                self._send_json({
                    **res_m,
                    "items": [m for m in all_items if m.get("status") == "pending"],
                    "counts": {
                        "pending": sum(1 for m in all_items if m.get("status") == "pending"),
                        "approved": sum(1 for m in all_items if m.get("status") == "approved"),
                        "dismissed": sum(1 for m in all_items if m.get("status") == "dismissed"),
                    },
                    "fallback_count": len(cur_fb),
                    "fallback_max": config.MAX_FALLBACK_MODELS,
                }, status=200 if res_m.get("ok") else 400)
                return

            if path == "/api/models/radar/ping":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اختبار النماذج متاح للمالك فقط."}, 403)
                    return
                from providers_extra import ping_model_quick
                mid = str(body.get("id") or "").strip()
                if not mid:
                    self._send_json({"ok": False, "error": "اختر نموذجاً أولاً."}, 400)
                    return
                self._send_json(ping_model_quick(mid))
                return

            if path == "/api/models/radar/benchmark":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اختبار الجودة متاح للمالك فقط."}, 403)
                    return
                mid = str(body.get("id") or "").strip()
                if not mid:
                    self._send_json({"ok": False, "error": "اختر نموذجاً أولاً."}, 400)
                    return
                self._send_json(benchmark_model_quality(mid))
                return

            if path == "/api/practice/submit":
                try:
                    rec = app_state.suite.record_practice(
                        platform=str(body.get("platform") or "codeforces"),
                        problem_title=str(body.get("problem_title") or ""),
                        verdict=str(body.get("verdict") or "pending"),
                        problem_url=str(body.get("problem_url") or ""),
                        notes=str(body.get("notes") or ""),
                        solution_snippet=str(body.get("solution_snippet") or ""),
                        memory_store=app_state.memory,
                    )
                    self._send_json({"ok": True, "item": rec, "items": app_state.suite.list_practice(25)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/agents/memories":
                if not is_owner:
                    self._send_json({"ok": False, "error": "ذاكرة الوكلاء متاحة للمالك فقط."}, 403)
                    return
                try:
                    rec = app_state.suite.add_agent_memory(
                        agent_id=str(body.get("agent_id") or "bashmodeer"),
                        note=str(body.get("note") or ""),
                        kind=str(body.get("kind") or "lesson"),
                        correction=str(body.get("correction") or ""),
                        rounds=int(body.get("rounds") or 1),
                        source=str(body.get("source") or "self-review"),
                    )
                    self._send_json({"ok": True, "item": rec, "counts": app_state.suite.agent_memory_counts()})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/agents/votes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التصويت الداخلي متاح للمالك فقط."}, 403)
                    return
                res_v = app_state.suite.cast_peer_vote(
                    proposal_id=str(body.get("proposal_id") or ""),
                    target_agent=str(body.get("target_agent") or ""),
                    proposer_agent=str(body.get("proposer_agent") or "modakikko"),
                    issue=str(body.get("issue") or ""),
                    proposed_fix=str(body.get("proposed_fix") or ""),
                    voter_agent=str(body.get("voter_agent") or "bashmodeer"),
                    vote=str(body.get("vote") or "agree"),
                    evidence=str(body.get("evidence") or ""),
                )
                self._send_json({"ok": True, **res_v, "items": app_state.suite.list_peer_votes(30)})
                return

            if path == "/api/audit/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المراجعة الدورية متاحة للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                interval_h = int(body.get("interval_hours") or cfg.get("audit_interval_hours") or 72)
                force = bool(body.get("force", True))
                mh = {b["model_id"]: b for b in app_state.memory.provider_benchmark(14)}
                res_a = app_state.suite.run_periodic_audit(
                    memory_store=app_state.memory,
                    model_health=mh,
                    fallback_models=list(cfg.get("fallback_models") or []),
                    interval_hours=interval_h,
                    last_run_at=float(cfg.get("last_model_audit_at") or 0.0),
                    force=force,
                )
                if not res_a.get("skipped"):
                    app_state.runtime_cfg.update({"last_model_audit_at": res_a["ran_at"], "audit_interval_hours": interval_h})
                self._send_json(res_a)
                return

            if path == "/api/audit/resolve":
                if not is_owner:
                    self._send_json({"ok": False, "error": "قرار المراجعة متاح للمالك فقط."}, 403)
                    return
                res_r = app_state.suite.resolve_finding(
                    finding_id=int(body.get("id") or 0),
                    action=str(body.get("action") or ""),
                    memory_store=app_state.memory,
                    runtime_cfg=app_state.runtime_cfg,
                )
                self._send_json({**res_r, "pending": app_state.suite.list_audit_findings("pending", 40)}, status=200 if res_r.get("ok") else 400)
                return

            if path == "/api/audit/cleanup":
                if not is_owner:
                    self._send_json({"ok": False, "error": "التنظيف الدوري متاح للمالك فقط."}, 403)
                    return
                cfg = app_state.runtime_cfg.get()
                cleanup_h = int(body.get("interval_hours") or cfg.get("cleanup_interval_hours") or 240)
                force = bool(body.get("force", True))
                res_c = run_deep_maintenance(
                    db_path=app_state.memory.db_path,
                    data_dir=app_state.memory.db_path.parent,
                    interval_hours=cleanup_h,
                    last_cleanup_at=float(cfg.get("last_cleanup_at") or 0.0),
                    force=force,
                )
                if not res_c.get("skipped"):
                    app_state.runtime_cfg.update({"last_cleanup_at": res_c["ran_at"], "cleanup_interval_hours": cleanup_h})
                self._send_json(res_c)
                return

            if path == "/api/playbooks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حفظ الوصفات متاح للمالك فقط."}, 403)
                    return
                try:
                    rec = save_playbook(
                        db_path=app_state.memory.db_path,
                        title=str(body.get("title") or ""),
                        steps=str(body.get("steps") or ""),
                        domain=str(body.get("domain") or "general"),
                        triggers=str(body.get("triggers") or ""),
                    )
                    self._send_json({"ok": True, "item": rec, "items": list_playbooks(app_state.memory.db_path, 60)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/playbooks/use":
                raw_id = body.get("id") or (query.get("id") or [""])[0]
                if not str(raw_id).isdigit():
                    self._send_json({"ok": False, "error": "معرّف الوصفة غير صالح."}, 400)
                    return
                rec = increment_playbook_use(app_state.memory.db_path, int(raw_id))
                if not rec:
                    self._send_json({"ok": False, "error": "الوصفة غير موجودة."}, 404)
                    return
                self._send_json({"ok": True, "item": rec})
                return

            if path == "/api/memory/graph/scan":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص خريطة المعرفة متاح للمالك فقط."}, 403)
                    return
                self._send_json(scan_knowledge_graph(app_state.memory, app_state.memory.db_path))
                return

            if path == "/api/memory/graph/context":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعديل سياق التعارض متاح للمالك فقط."}, 403)
                    return
                raw_rid = body.get("id")
                if not str(raw_rid or "").isdigit():
                    self._send_json({"ok": False, "error": "معرّف الرابط غير صالح."}, 400)
                    return
                updated = set_relation_context(app_state.memory.db_path, int(raw_rid), str(body.get("context_note") or ""))
                self._send_json({"ok": bool(updated), "item": updated}, 200 if updated else 404)
                return

            if path == "/api/regression":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة اختبارات عدم التكرار متاحة للمالك فقط."}, 403)
                    return
                try:
                    item = save_regression_check(
                        app_state.memory.db_path,
                        str(body.get("title") or ""),
                        str(body.get("query") or ""),
                        str(body.get("must_contain") or ""),
                        str(body.get("must_not_contain") or ""),
                    )
                    self._send_json({"ok": True, "item": item, "items": list_regression_checks(app_state.memory.db_path, 60)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/regression/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تشغيل اختبارات عدم التكرار متاح للمالك فقط."}, 403)
                    return
                self._send_json(run_regression_checks(app_state.memory.db_path, app_state.memory))
                return

            if path == "/api/voice/enroll":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تسجيل بصمة الصوت متاح للمالك فقط."}, 403)
                    return
                try:
                    feats = body.get("features")
                    if not feats and body.get("wav_b64"):
                        feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(feats, dict):
                        self._send_json({"ok": False, "error": "أرسل features أو wav_b64."}, 400)
                        return
                    rec = app_state.voice.enroll(
                        feats,
                        mood=str(body.get("mood") or "normal"),
                        label=str(body.get("label") or ""),
                        owner_id=uid,
                    )
                    self._send_json({"ok": True, "item": rec, "samples": app_state.voice.list_samples(uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/voice/verify":
                try:
                    feats = body.get("features")
                    if not feats and body.get("wav_b64"):
                        feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(feats, dict):
                        self._send_json({"ok": False, "error": "أرسل features أو wav_b64."}, 400)
                        return
                    self._send_json(app_state.voice.verify(feats, owner_id=uid))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/voice/lock":
                if not is_owner:
                    self._send_json({"ok": False, "error": "قفل صوت المالك متاح للمالك فقط."}, 403)
                    return
                thr = body.get("threshold")
                st_v = app_state.voice.set_lock(
                    enabled=bool(body.get("enabled", False)),
                    threshold=float(thr) if thr is not None else None,
                    owner_id=uid,
                )
                self._send_json({"ok": True, "settings": st_v})
                return

            if path == "/api/agents/attempt":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تسجيل تقييم الوكلاء متاح للمالك فقط."}, 403)
                    return
                res_a = record_agent_attempt(
                    app_state.memory.db_path,
                    str(body.get("agent_id") or "bashmodeer"),
                    bool(body.get("ok_first_try", True)),
                    int(body.get("attempts") or 1),
                    str(body.get("task_kind") or "general"),
                )
                self._send_json(res_a)
                return

            if path == "/api/drift/scan":
                days = int(body.get("days") or 14)
                self._send_json(check_memory_drift(app_state.memory, max_age_days=days))
                return

            if path == "/api/docs":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فهرسة الملفات الشخصية متاحة للمالك فقط."}, 403)
                    return
                try:
                    res_d = index_personal_doc(app_state.memory.db_path, str(body.get("doc_name") or ""), str(body.get("content") or ""))
                    self._send_json({**res_d, "items": list_personal_docs(app_state.memory.db_path)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/docs/ask":
                self._send_json(ask_personal_docs(app_state.memory.db_path, str(body.get("query") or "")))
                return

            if path == "/api/routines":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إضافة البروتوكولات متاحة للمالك فقط."}, 403)
                    return
                try:
                    it = save_routine(app_state.memory.db_path, str(body.get("title") or ""), str(body.get("action_kind") or "health_full"), str(body.get("schedule_hint") or "أسبوعي"))
                    self._send_json({"ok": True, "item": it, "items": list_routines(app_state.memory.db_path)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/routines/run":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تشغيل البروتوكولات متاح للمالك فقط."}, 403)
                    return
                raw_id = body.get("id")
                if not str(raw_id or "").isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                ran = run_routine(app_state.memory.db_path, app_state.memory, int(raw_id))
                self._send_json(ran or {"ok": False, "error": "البروتوكول غير موجود."}, 200 if ran else 404)
                return

            if path == "/api/digest/telegram/send":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إرسال الملخص متاح للمالك فقط."}, 403)
                    return
                self._send_json(send_telegram_digest(app_state.memory, app_state.memory.db_path))
                return

            if path == "/api/arena/compare":
                try:
                    self._send_json(run_arena_compare(str(body.get("prompt") or ""), app_state.router, user_id=uid))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/brain/pack/import":
                if not is_owner:
                    self._send_json({"ok": False, "error": "استيراد حزم المعرفة متاح للمالك فقط."}, 403)
                    return
                try:
                    res_imp = import_brain_pack(app_state.memory, app_state.memory.db_path, body)
                    self._send_json(res_imp)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/goals":
                if not is_owner:
                    self._send_json({"ok": False, "error": "محرك الأهداف متاح للمالك فقط."}, 403)
                    return
                try:
                    created = create_goal_plan(app_state.memory.db_path, str(body.get("goal") or ""), owner_id=uid)
                    self._send_json({"ok": True, "item": created, "items": list_goal_plans(app_state.memory.db_path)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/goals/advance":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اعتماد خطوات الأهداف متاح للمالك فقط."}, 403)
                    return
                raw_gid = str(body.get("id") or "")
                if not raw_gid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف الهدف غير صالح."}, 400)
                    return
                try:
                    adv = advance_goal_step(app_state.memory.db_path, int(raw_gid), approve=bool(body.get("approve")), note=str(body.get("note") or ""))
                    self._send_json(adv)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 404)
                return

            if path == "/api/hub/packs/vote":
                try:
                    vres = vote_hub_pack(app_state.memory.db_path, str(body.get("id") or ""), user_id=uid)
                    self._send_json({**vres, "items": list_hub_packs(app_state.memory.db_path, user_id=uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/hub/packs/install":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت حزم المعرفة متاح للمالك فقط."}, 403)
                    return
                try:
                    ires = install_hub_pack(app_state.memory, app_state.memory.db_path, str(body.get("id") or ""))
                    self._send_json(ires)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/phone/permissions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعديل أذونات الهاتف متاح للمالك فقط."}, 403)
                    return
                try:
                    pres = set_phone_permission(app_state.memory.db_path, uid, str(body.get("scope") or ""), str(body.get("status") or ""))
                    self._send_json(pres)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/phone/intent":
                if not is_owner:
                    self._send_json({"ok": False, "error": "أوامر الهاتف متاحة للمالك فقط."}, 403)
                    return
                res_pi = execute_phone_intent(app_state.memory.db_path, uid, str(body.get("text") or ""), dry_run=bool(body.get("dry_run")))
                self._send_json(res_pi)
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "الملاحظات متاحة للمالك فقط."}, 403)
                    return
                try:
                    nitem = add_note(app_state.memory.db_path, uid, str(body.get("content") or ""), title=str(body.get("title") or ""))
                    self._send_json({"ok": True, "item": nitem, "items": list_notes(app_state.memory.db_path, owner_id=uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                try:
                    titem = add_task(app_state.memory.db_path, uid, str(body.get("title") or ""), due_hint=str(body.get("due_hint") or ""))
                    self._send_json({"ok": True, "item": titem, "items": list_tasks(app_state.memory.db_path, owner_id=uid)})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tasks/toggle":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المهام متاحة للمالك فقط."}, 403)
                    return
                raw_tid = str(body.get("id") or "")
                if not raw_tid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف المهمة غير صالح."}, 400)
                    return
                done_val = body.get("done") if isinstance(body.get("done"), bool) else None
                tupdated = toggle_task(app_state.memory.db_path, uid, int(raw_tid), done=done_val)
                self._send_json({"ok": tupdated is not None, "item": tupdated, "items": list_tasks(app_state.memory.db_path, owner_id=uid)}, status=200 if tupdated else 404)
                return

            if path == "/api/analyze/start":
                if not is_owner:
                    self._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
                    return
                record_topic_hit(app_state.memory.db_path, "analyze_me")
                sess = start_analysis_session(
                    app_state.memory.db_path,
                    owner_id=uid,
                    mode=str(body.get("mode") or "chat"),
                    camera_opt_in=bool(body.get("camera_opt_in")),
                )
                self._send_json({"ok": True, "session": sess})
                return

            if path == "/api/analyze/answer":
                if not is_owner:
                    self._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
                    return
                raw_sid = str(body.get("id") or "")
                if not raw_sid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف الجلسة غير صالح."}, 400)
                    return
                try:
                    sess = submit_analysis_answer(
                        app_state.memory.db_path,
                        owner_id=uid,
                        session_id=int(raw_sid),
                        answer_text=str(body.get("answer") or ""),
                        speech_metrics=body.get("speech_metrics") if isinstance(body.get("speech_metrics"), dict) else None,
                        interrupted=bool(body.get("interrupted")),
                    )
                    self._send_json({"ok": True, "session": sess})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/analyze/link":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                prof = set_agent_style_link(app_state.memory.db_path, uid, bool(body.get("linked", True)))
                self._send_json({"ok": True, "style_profile": prof})
                return

            if path == "/api/brain/shared/contribute":
                try:
                    res_sb = submit_shared_entry(
                        app_state.memory.db_path,
                        question=str(body.get("question") or ""),
                        answer=str(body.get("answer") or ""),
                        topic=str(body.get("topic") or "general"),
                        auto_verify=is_owner and bool(body.get("auto_verify")),
                    )
                    self._send_json({"ok": True, **res_sb})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/brain/shared/review":
                if not is_owner:
                    self._send_json({"ok": False, "error": "اعتماد المعرفة المشتركة متاح للمالك فقط."}, 403)
                    return
                raw_eid = str(body.get("id") or "")
                if not raw_eid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                rev = review_shared_entry(app_state.memory.db_path, int(raw_eid), str(body.get("decision") or "approve"))
                self._send_json({"ok": rev is not None, "entry": rev}, status=200 if rev else 404)
                return

            if path == "/api/brain/shared/vote":
                raw_eid = str(body.get("id") or "")
                if not raw_eid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                voted = vote_shared_entry(app_state.memory.db_path, int(raw_eid))
                self._send_json({"ok": voted is not None, "entry": voted}, status=200 if voted else 404)
                return

            if path == "/api/brain/shared/sync-merge":
                if not is_owner:
                    self._send_json({"ok": False, "error": "المزامنة متاحة للمالك فقط."}, 403)
                    return
                entries_in = body.get("entries") if isinstance(body.get("entries"), list) else []
                self._send_json({"ok": True, **merge_remote_starter_entries(app_state.memory.db_path, entries_in)})
                return

            if path == "/api/brain/shared/pull-url":
                if not is_owner:
                    self._send_json({"ok": False, "error": "سحب التحديثات متاح للمالك فقط."}, 403)
                    return
                try:
                    self._send_json(pull_remote_starter_bundle(app_state.memory.db_path, str(body.get("url") or "")))
                except Exception as exc:
                    self._send_json({"ok": False, "error": sanitize_output(str(exc))}, 400)
                return

            if path == "/api/coaches/partner/create":
                record_topic_hit(app_state.memory.db_path, "partner")
                ps = create_partner_session(app_state.memory.db_path, uid, creator_name=str(body.get("name") or "أنا"), title=str(body.get("title") or "توافق شراكة"))
                self._send_json({"ok": True, "session": ps})
                return

            if path == "/api/coaches/partner/join":
                try:
                    ps = join_partner_session(app_state.memory.db_path, uid, invite_code=str(body.get("invite_code") or ""), partner_name=str(body.get("name") or "الشريك"))
                    self._send_json({"ok": True, "session": ps})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/coaches/partner/answer":
                try:
                    ps = submit_partner_answer(app_state.memory.db_path, uid, invite_code=str(body.get("invite_code") or ""), answer_text=str(body.get("answer") or ""))
                    self._send_json({"ok": True, "session": ps})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/coaches/partner/consent":
                try:
                    ps = set_partner_raw_consent(app_state.memory.db_path, uid, invite_code=str(body.get("invite_code") or ""), allow=bool(body.get("allow")))
                    self._send_json({"ok": True, "session": ps})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/coaches/interview/start":
                record_topic_hit(app_state.memory.db_path, "interview")
                ivs = start_interview_session(
                    app_state.memory.db_path, uid,
                    field_key=str(body.get("field_key") or "general"),
                    target_role=str(body.get("target_role") or ""),
                    candidate_name=str(body.get("candidate_name") or ""),
                )
                self._send_json({"ok": True, "session": ivs})
                return

            if path == "/api/coaches/interview/answer":
                raw_iid = str(body.get("id") or "")
                if not raw_iid.isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                try:
                    ivs = submit_interview_answer(
                        app_state.memory.db_path, uid, int(raw_iid),
                        answer_text=str(body.get("answer") or ""),
                        speech_metrics=body.get("speech_metrics") if isinstance(body.get("speech_metrics"), dict) else None,
                        interrupted=bool(body.get("interrupted")),
                    )
                    self._send_json({"ok": True, "session": ivs})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/coaches/habits/save":
                dash = save_habit_profile(
                    app_state.memory.db_path, uid,
                    chronotype=str(body.get("chronotype") or "balanced"),
                    habits=body.get("habits") if isinstance(body.get("habits"), list) else [],
                )
                self._send_json({"ok": True, **dash})
                return

            if path == "/api/coaches/habits/toggle":
                record_topic_hit(app_state.memory.db_path, "habits")
                dash = toggle_habit_today(app_state.memory.db_path, uid, str(body.get("habit_id") or ""))
                self._send_json({"ok": True, **dash})
                return

            if path == "/api/media/video":
                prompt_v = str(body.get("prompt") or "").strip()
                dur_v = int(body.get("duration_sec") or 5)
                res_vid = generate_video_storyboard(prompt_v, out_dir=app_state.videos_dir, duration_sec=dur_v)
                self._send_json(res_vid, status=200 if res_vid.get("ok") else 400)
                return

            if path == "/api/skills/install":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت المهارات متاح للمالك فقط."}, 403)
                    return
                from providers_extra import inspect_and_install_github_skill, list_installed_skills
                repo_str = str(body.get("repo") or "").strip()
                res_sk = inspect_and_install_github_skill(repo_str, skills_dir=config.SKILLS_DIR)
                self._send_json({**res_sk, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if res_sk.get("ok") else 400)
                return

            if path == "/api/skills/toggle":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إدارة المهارات متاحة للمالك فقط."}, 403)
                    return
                from providers_extra import list_installed_skills, set_skill_enabled
                ok_t = set_skill_enabled(str(body.get("id") or ""), bool(body.get("enabled", True)), skills_dir=config.SKILLS_DIR)
                self._send_json({"ok": ok_t, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if ok_t else 404)
                return

            if path == "/api/skills/delete":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف المهارات متاح للمالك فقط."}, 403)
                    return
                from providers_extra import delete_installed_skill, list_installed_skills
                ok_d = delete_installed_skill(str(body.get("id") or ""), skills_dir=config.SKILLS_DIR)
                self._send_json({"ok": ok_d, "installed": list_installed_skills(config.SKILLS_DIR)}, status=200 if ok_d else 404)
                return

            if path == "/api/image/generate":
                from providers_extra import generate_image_cloudflare
                prompt_img = str(body.get("prompt") or "").strip()
                if not prompt_img:
                    self._send_json({"ok": False, "error": "اكتب وصف الصورة المطلوبة أولاً."}, 400)
                    return
                try:
                    img_res = generate_image_cloudflare(prompt_img, out_dir=config.get_generated_dir())
                    self._send_json(img_res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 503)
                return

            if path == "/api/media/local":
                from tools.builtin import extract_document_bytes, extract_youtube_transcript, ocr_image_bytes_local

                mode = str(body.get("mode") or "").strip().lower()
                youtube_url = str(body.get("youtube_url") or "").strip()
                filename = str(body.get("filename") or "upload.txt").strip()
                data_b64 = str(body.get("data_b64") or "").strip()
                lang = str(body.get("lang") or "").strip()
                try:
                    if mode == "youtube" or (not data_b64 and youtube_url):
                        self._send_json(extract_youtube_transcript(youtube_url, lang=lang or "ar,en"))
                        return
                    if not data_b64:
                        self._send_json({"ok": False, "error": "ارفع صورة أو ملف PDF/DOCX/TXT أو الصق رابط YouTube."}, 400)
                        return
                    raw_bytes = base64.b64decode(data_b64, validate=True)
                    ext = Path(filename).suffix.lower()
                    if mode == "ocr" or (mode != "document" and ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")):
                        self._send_json(ocr_image_bytes_local(raw_bytes, lang=lang))
                        return
                    self._send_json(extract_document_bytes(filename, raw_bytes))
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)[:220]}, 400)
                return

            if path == "/api/media/analyze":
                from providers_extra import analyze_media_gemini
                prompt_m = str(body.get("prompt") or "حلّل هذا المرفق بدقة وبالعربية.").strip()
                youtube_url = str(body.get("youtube_url") or "").strip()
                mime_type = str(body.get("mime_type") or "").strip()
                data_b64 = str(body.get("data_b64") or "").strip()
                try:
                    if youtube_url:
                        ans = analyze_media_gemini(prompt_m, youtube_url=youtube_url)
                    elif data_b64 and mime_type:
                        base64.b64decode(data_b64, validate=True)
                        ans = analyze_media_gemini(prompt_m, media_b64=data_b64, mime_type=mime_type)
                    else:
                        self._send_json({"ok": False, "error": "أرفق صورة/فيديو قصير أو رابط YouTube عام."}, 400)
                        return
                    self._send_json(ans)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/user/connections":
                svc = str(body.get("service") or "").strip().lower()
                label = str(body.get("label") or "").strip()
                secret = str(body.get("token") or "").strip()
                meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
                saved = app_state.memory.save_user_connection(uid, svc, label=label, secret_value=secret, meta=meta)
                self._send_json({**saved, "items": app_state.memory.get_user_connections(uid)}, status=200 if saved.get("ok") else 400)
                return

            if path == "/api/github/pr":
                if not is_owner:
                    self._send_json({"ok": False, "error": "إنشاء Pull Request متاح للمالك فقط."}, 403)
                    return
                from tools.builtin import create_github_pr_safe
                try:
                    pr = create_github_pr_safe(
                        str(body.get("repo") or ""),
                        str(body.get("path") or ""),
                        str(body.get("content") or ""),
                        str(body.get("title") or ""),
                        str(body.get("summary") or ""),
                    )
                    self._send_json(pr)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/tools/inspect":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فحص الأدوات الخارجية متاح للمالك فقط."}, 403)
                    return
                from tools.builtin import inspect_github_plugin
                try:
                    report = inspect_github_plugin(str(body.get("repo") or ""))
                    self._send_json(report)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/settings":
                try:
                    if not is_owner and any(k in body for k in ("system_directive", "auto_failover", "active_model", "auto_approve_audited_lessons")):
                        self._send_json({"error": "هذه الإعدادات متاحة للمالك فقط."}, 403)
                        return
                    patch = {}
                    for field in (
                        "thinking_level", "include_thoughts", "auto_failover", "auto_approve_audited_lessons", "max_history",
                        "voice_enabled", "active_model", "tts_model", "tts_voice", "tts_style",
                    ):
                        if field in body:
                            patch[field] = body[field]
                    if "github_repo" in body:
                        app_state.chats.set_chat_repo(str(body.get("github_repo") or ""), user_id=uid, user_role=urole)
                    if patch:
                        app_state.runtime_cfg.update(patch)
                    if "system_directive" in body:
                        if not is_owner:
                            self._send_json({"error": "تعديل التوجيه الأساسي مسموح للمالك فقط."}, 403)
                            return
                        config.save_system_directive(str(body["system_directive"] or ""))
                    cfg = app_state.runtime_cfg.get()
                    active_repo, active_branch = app_state.chats.get_chat_repo(None, uid, urole)
                    self._send_json(
                        {
                            "ok": True,
                            "active_model": cfg["active_model"],
                            "thinking_level": cfg["thinking_level"],
                            "include_thoughts": bool(cfg.get("include_thoughts", True)),
                            "auto_failover": bool(cfg.get("auto_failover", True)),
                            "auto_approve_audited_lessons": bool(cfg.get("auto_approve_audited_lessons", False)),
                            "max_history": int(cfg.get("max_history", 20)),
                            "voice_enabled": bool(cfg.get("voice_enabled", False)),
                            "tts_model": cfg.get("tts_model"),
                            "tts_voice": cfg.get("tts_voice"),
                            "tts_style": cfg.get("tts_style"),
                            "github_repo": active_repo,
                            "github_branch": active_branch,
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

                active_chat = app_state.chats.get_active_chat(uid, urole)
                chat_id = active_chat["id"]
                session_repo = str(active_chat.get("github_repo") or "")

                app_state.chats.append_message("user", prompt, chat_id=chat_id, user_id=uid, user_role=urole)
                max_history = int(app_state.runtime_cfg.get().get("max_history") or 20)
                window = app_state.chats.get_context_window(max_history, chat_id=chat_id, user_id=uid, user_role=urole)
                _hints = [
                    h for h in (
                        format_style_directive(app_state.memory.db_path, uid),
                        format_shared_brain_hint(app_state.memory.db_path, prompt),
                    ) if h
                ]
                if _hints:
                    window = [
                        {"role": "user", "content": "\n\n".join(_hints)},
                        {"role": "model", "content": "حاضر — هلتزم بأسلوبك وهستعين بالمعرفة العامة الموثّقة لو ناسبت السؤال."},
                        *window,
                    ]

                if path == "/chat":
                    ctx = app_state.tool_context(
                        allow_write=is_owner,
                        chat_id=chat_id,
                        session_repo=session_repo,
                        user_id=uid,
                        user_role=urole,
                    )
                    try:
                        res = app_state.router.generate(window, prompt, ctx)
                        meta = _meta_from_result(res)
                        app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                        updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                        self._send_json(
                            {
                                "reply": res["reply"],
                                "meta": meta,
                                "active_id": chat_id,
                                "github_repo": updated_repo,
                            }
                        )
                    except Exception as exc:
                        self._send_json({"error": f"خطأ أثناء المعالجة: {sanitize_output(str(exc))}"}, 502)
                    return

                # Server-Sent Events streaming endpoint (/chat/stream) with live step & thinking events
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

                ctx = app_state.tool_context(
                    allow_write=is_owner,
                    chat_id=chat_id,
                    session_repo=session_repo,
                    user_id=uid,
                    user_role=urole,
                    event_cb=_emit,
                )
                try:
                    _emit("status", {"message": "جاري التحليل والتنفيذ..."})
                    res = app_state.router.generate(window, prompt, ctx, event_cb=_emit)
                    if res.get("thinking"):
                        if not _emit("thinking", {"text": res["thinking"]}):
                            return
                    for piece in app_state.router.stream_chunks(res):
                        if not _emit("delta", {"text": piece}):
                            return
                    meta = _meta_from_result(res)
                    app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                    updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                    _emit("done", {"reply": res["reply"], "meta": meta, "active_id": chat_id, "github_repo": updated_repo})
                except Exception as exc:
                    _emit("error", {"error": f"خطأ أثناء المعالجة: {sanitize_output(str(exc))}"})
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_DELETE(self) -> None:
            path, query = self._parsed_url()
            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً."}, 401)
                return
            is_owner = bool(actor["is_owner"])
            uid = str(actor["user_id"])

            if path == "/api/auth/users":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                uid_del = (query.get("id") or [""])[0].strip()
                deleted = app_state.auth.delete_user(uid_del)
                self._send_json({"ok": deleted, "users": app_state.auth.list_users()}, status=200 if deleted else 404)
                return

            if path == "/api/decisions":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
                    return
                deleted = app_state.memory.delete_decision(int(raw_id))
                self._send_json({"ok": deleted, "items": app_state.memory.list_decision_log(40)}, status=200 if deleted else 404)
                return

            if path == "/api/profile":
                fk = (query.get("key") or [""])[0].strip()
                deleted = app_state.memory.delete_profile_fact(uid, fk)
                self._send_json({"ok": deleted, "items": app_state.memory.get_user_profile(uid)}, status=200 if deleted else 404)
                return

            if path == "/api/playbooks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف الوصفات متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف الوصفة غير صالح."}, 400)
                    return
                ok_del = delete_playbook(app_state.memory.db_path, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_playbooks(app_state.memory.db_path, 60)}, status=200 if ok_del else 404)
                return

            if path == "/api/voice/sample":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف عينة الصوت متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = app_state.voice.delete_sample(int(raw_id), owner_id=uid)
                self._send_json({"ok": ok_del, "samples": app_state.voice.list_samples(uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/docs":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                dn = (query.get("name") or [""])[0]
                ok_del = delete_personal_doc(app_state.memory.db_path, dn)
                self._send_json({"ok": ok_del, "items": list_personal_docs(app_state.memory.db_path)}, status=200 if ok_del else 404)
                return

            if path == "/api/routines":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_routine(app_state.memory.db_path, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_routines(app_state.memory.db_path)}, status=200 if ok_del else 404)
                return

            if path == "/api/goals":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_goal_plan(app_state.memory.db_path, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_goal_plans(app_state.memory.db_path)}, status=200 if ok_del else 404)
                return

            if path == "/api/notes":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_note(app_state.memory.db_path, uid, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_notes(app_state.memory.db_path, owner_id=uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/tasks":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_task(app_state.memory.db_path, uid, int(raw_id))
                self._send_json({"ok": ok_del, "items": list_tasks(app_state.memory.db_path, owner_id=uid)}, status=200 if ok_del else 404)
                return

            if path == "/api/analyze/session":
                if not is_owner:
                    self._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف غير صالح."}, 400)
                    return
                ok_del = delete_analysis_session(app_state.memory.db_path, uid, int(raw_id))
                self._send_json({"ok": ok_del}, status=200 if ok_del else 404)
                return

            if path == "/api/coaches/partner":
                code_del = (query.get("invite_code") or [""])[0].strip()
                if not code_del:
                    self._send_json({"error": "كود الدعوة مطلوب."}, 400)
                    return
                ok_pdel = delete_partner_session(app_state.memory.db_path, uid, code_del)
                self._send_json({"ok": ok_pdel}, status=200 if ok_pdel else 404)
                return

            if path == "/api/memory":
                if not is_owner:
                    self._send_json({"ok": False, "error": "حذف أو رفض الدروس متاح للمالك فقط."}, 403)
                    return
                raw_id = (query.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"error": "معرّف الدرس غير صالح."}, 400)
                    return
                deleted = app_state.memory.delete_lesson(int(raw_id))
                self._send_json(
                    {"ok": deleted, "items": app_state.memory.list_lessons(40), "stats": app_state.memory.stats()},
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
    auth_label = "حسابات مالك/مستخدمين" if state.auth.has_owner() else ("رمز دخول مفعّل" if config.get_access_token() else "مفتوح محلياً (قابل لتفعيل حساب مالك)")
    print(f"\n✅ {config.APP_NAME} v{config.APP_VERSION}")
    print(f"🌐 الرابط: http://{host}:{port}")
    print(f"🧠 الوضع: {mode_label}")
    print(f"🔒 الحماية: {auth_label}")
    print(f"🧰 الأدوات المسجّلة: {len(state.registry.list_tools())}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n🛑 تم إيقاف السيرفر بأمان.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
