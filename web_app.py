"""ZiMiL (زميل) v2.0.0 — multi-agent, cloud-ready HTTP/SSE server."""

from __future__ import annotations

import hashlib
import hmac
import base64
import json
import sys
import time
import threading
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import backup
import config
from auth import OWNER_SESSION_TTL_SECONDS, SESSION_COOKIE_NAME, AuthStore
from web_routes_hub import handle_hub_delete, handle_hub_get, handle_hub_post
from router_memory import (
    ChatStore,
    GenerationStopped,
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
from owner_biometrics import VALID_ACTIONS as _BIO_VALID_ACTIONS
from owner_biometrics import MAX_FAILURES as _BIO_MAX_FAILURES
from owner_biometrics import FaceProfileStore
from voice_guard import MOOD_LABELS_AR, VoiceProfileStore, extract_wav_features
from rules_guard import RULE_CATEGORIES, OwnerNotifyStore, ReportsStore, RulesStore, suggest_category
from task_state import CheckpointStore
from tool_catalog import TRUSTED_SOURCES_NOTE, ToolProposalsStore, catalog_install_fields, install_proposal

_GUEST_RATE_LOCK = __import__("threading").Lock()
_GUEST_RATE_BUCKETS: dict[str, list[float]] = {}


def _smtp_configured() -> bool:
    """True when ZiMiL can actually send mail (DOOZ_SMTP_USER + password set
    via `dooz key` on the owner's Termux — for Gmail that password is an App
    Password, NOT the account password)."""
    import os as _os

    return bool((_os.environ.get("DOOZ_SMTP_USER") or "").strip() and (_os.environ.get("DOOZ_SMTP_PASS") or "").strip())


def _owner_reset_email() -> str:
    """Record 31: owner-account password reset codes go ONLY to the owner's
    approved Gmail (the owner directive), configurable via ZIMIL_OWNER_EMAIL."""
    import os as _os

    return ((_os.environ.get("ZIMIL_OWNER_EMAIL") or "").strip().lower())


def _zimil_auto_voice_mood(mood_raw: object, feats: object) -> str:
    """Record 31: no manual degree picker — classify each sample automatically."""
    m = str(mood_raw or "auto").strip().lower()
    if m in ("normal", "tired", "happy", "calm", "loud"):
        return m
    try:
        rms = float((feats or {}).get("rms") or 0.0)  # type: ignore[attr-defined]
        f0 = float((feats or {}).get("f0_hz") or 0.0)  # type: ignore[attr-defined]
    except Exception:
        return "normal"
    if rms <= 0.0 and f0 <= 0.0:
        return "normal"
    if rms >= 0.16:
        return "loud"
    if f0 >= 215 and rms >= 0.07:
        return "happy"
    if 100 <= f0 <= 145 and rms < 0.07:
        return "tired"
    if rms <= 0.035:
        return "calm"
    return "normal"


def _zimil_send_smtp_email(to_addr: str, subject: str, body_text: str) -> bool:
    """Send one plain email through the configured SMTP relay. Returns False
    (never raises) when SMTP is unset or delivery fails — callers degrade to
    a clear Arabic error instead of crashing the request."""
    import os as _os
    import smtplib
    from email.message import EmailMessage

    user = (_os.environ.get("DOOZ_SMTP_USER") or "").strip()
    pw = (_os.environ.get("DOOZ_SMTP_PASS") or "").strip()
    if not user or not pw or not to_addr:
        return False
    host = (_os.environ.get("DOOZ_SMTP_HOST") or "smtp.gmail.com").strip()
    try:
        port = int((_os.environ.get("DOOZ_SMTP_PORT") or "587").strip())
    except ValueError:
        port = 587
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_addr
        msg.set_content(body_text)
        with smtplib.SMTP(host, port, timeout=10) as srv:
            srv.starttls()
            srv.login(user, pw)
            srv.send_message(msg)
        return True
    except Exception:
        return False


def _verify_owner_voice_b64(app_state: Any, owner_id: str, audio_b64: str) -> tuple[str, float]:
    """Record 18 (the owner): is this Telegram voice note REALLY the owner?

    Returns (decision, score) with decision in:
    - "owner"       — enrolled voiceprint matched the speaker threshold;
    - "not_owner"   — a voiceprint exists and this speaker is below it
                      (short blips count as not proven → not_owner);
    - "unavailable" — no voiceprint enrolled yet, audio missing, or the
                      .ogg could not be decoded (ffmpeg absent on the
                      server) — the caller may fall back to the
                      owner-chat rule, never to silent execution.
    """
    try:
        if not audio_b64:
            return "unavailable", 0.0
        samples = app_state.voice.list_samples(owner_id)
        if not samples:
            return "unavailable", 0.0
        import base64 as _b64

        from telegram_bot import convert_audio_to_wav16

        raw = _b64.b64decode(str(audio_b64))
        wav = convert_audio_to_wav16(raw, ".ogg")
        if not wav:
            return "unavailable", 0.0
        feats = extract_wav_features(wav)
        if float(feats.get("duration_s") or 0.0) < 1.2:
            return "not_owner", 0.0
        res = app_state.voice.verify(feats, owner_id)
        score = float(res.get("score") or 0.0)
        if res.get("speaker_is_owner"):
            return "owner", score
        return "not_owner", score
    except Exception:
        return "unavailable", 0.0


def _guest_scope_for_path(path: str, method: str) -> str | None:
    """Record 17: map a request path to its guest-mode scope (None = unmapped)."""
    p = path or ""
    if p in ("/chat", "/chat/stream") or p.startswith("/api/chats"):
        return "chat"
    if p.startswith("/api/voice") or p.startswith("/api/tts") or p.startswith("/api/live"):
        return "voice"
    if p.startswith("/api/memory") or p.startswith("/api/owner-memory") or p.startswith("/api/lessons") or p.startswith("/api/profile"):
        return "memory"
    if p.startswith(("/api/tools", "/api/github", "/api/system", "/api/search", "/api/agents", "/api/connectors", "/api/providers", "/api/backups")):
        return "tools"
    if method == "GET" and p.endswith(".html"):
        return "pages"
    return None


def seed_owner_lessons(memory) -> int:
    """Record 32c: persist the owner's strict standing lessons into ZiMiL's memory
    (idempotent — save_lesson dedups, so restarts never duplicate)."""
    seeds = [
        ("process", "التوثيق الفوري قاعدة صارمة", "طلب المالك الصريح المتكرر (Record 32b)",
         "أي معلومة موثقة أو حل مشكلة يُحفظ فوراً كدرس/قاعدة في ذاكرة زميل أثناء المحادثة من غير تأجيل ومن غير انتظار طلب.", "owner-strict,documentation"),
        ("process", "الإيقاف والاستئناف من نقطة التفتيش", "طلب المالك (Record 32c)",
         "ZiMiL يقدر يُوقَف في نص أي رد أو مهمة (زر الإيقاف) فيحفظ نقطة تفتيش (checkpoint) بالخطوات المنجزة، ويُستأنف بالظبط من مكانها مع تطبيق أي تعديل جديد يبعته المستخدم؛ وانقطاع الاتصال يحفظ المهمة تلقائياً بنفس الطريقة.", "owner-strict,checkpoint"),
        ("process", "تفكير زميل المستقل والتنبيه", "طلب المالك (Record 32c)",
         "زميل يفكر من نفسه دورياً أثناء تشغيله على جهاز المالك من غير طلب محدد، ولو فكّر في حاجة تستاهل يبلّغ المالك بأداة owner_notify (جرس) فيدخل يرد عليه في الغرفة الخاصة طبيعي.", "owner-strict,proactive"),
    ]
    saved = 0
    for kind, title, root, fix, tags in seeds:
        try:
            if memory.save_lesson(kind=kind, title=title, root_cause=root, fix=fix, status="verified", source_model="system", tags=tags):
                saved += 1
        except Exception:
            pass
    return saved


def build_continuation_prompt(cp: dict, instruction: str) -> str:
    """Record 32c: turn a paused checkpoint into a continuation brief."""
    steps = cp.get("steps") if isinstance(cp.get("steps"), list) else []
    steps_txt = "؛ ".join(str(x.get("title") or "") for x in steps if isinstance(x, dict)) or "لسه في البداية"
    return (
        "⏸️ استئناف مهمة متوقفة — أكمل من مكان ما وقفت بالظبط ولا تعيد خطوة اتعملت:\n"
        f"المهمة الأصلية: {cp.get('prompt') or '—'}\n"
        f"اللي اتنجز لحد الوقفة: {steps_txt}\n"
        f"سبب الوقفة: {cp.get('note') or 'إيقاف يدوي'}\n"
        f"أمر/تعديل المستخدم الجديد (طبّقه مع الاستئناف): {instruction or 'كمّل من غير تعديل إضافي'}"
    )



_TTS_BOUNDARY_CHARS = set(".!؟?\n…")


def split_tts_segments(text: str) -> list[dict[str, Any]]:
    """Cut a finished reply into speakable segments with exact char offsets,
    so the client can voice each segment the moment its words are visible
    (voice+text word-for-word sync). The first segment is kept short so audio
    starts almost immediately; later segments end at sentence boundaries."""
    text = text or ""
    segs: list[dict[str, Any]] = []
    n = len(text)
    i = 0
    idx = 0
    first = True
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        min_len = 18 if first else 110
        end = n
        j = i
        while j < n:
            if text[j] in _TTS_BOUNDARY_CHARS:
                k = j + 1
                while k < n and text[k] in _TTS_BOUNDARY_CHARS:
                    k += 1
                if k - i >= min_len or k >= n:
                    end = k
                    break
                j = k
                continue
            j += 1
        if end - i > 240:
            sp = text.rfind(" ", i + 90, i + 240)
            end = (sp + 1) if sp > i else min(n, i + 240)
        if end <= i:
            end = min(n, i + 1)
        seg = text[i:end]
        if seg.strip():
            segs.append({"index": idx, "start": i, "end": end, "text": seg})
            idx += 1
        i = end
        first = False
    return segs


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

        # Record 17 (the owner's 1-year rule): sweep registered USER accounts that
        # have been inactive for over a year (auth rows + chats + profile data).
        # The owner account is never purged. Silent on any failure.
        try:
            for _stale_uid in self.auth.purge_stale_users():
                self.chats.purge_user(_stale_uid)
                self.memory.purge_user_data(_stale_uid)
        except Exception:
            pass

        cfg = self.runtime_cfg.get()
        self.suite = AgentMemoryHub(db_path=self.memory.db_path)
        self.voice = VoiceProfileStore(db_path=self.memory.db_path)
        # Record 32: rules store (الظابط) + user reports + tool proposals.
        self.rules = RulesStore(db_path=self.memory.db_path)
        self.reports = ReportsStore(
            db_path=self.memory.db_path,
            reports_dir=Path(config.BASE_DIR) / "data" / "reports",
        )
        self.tool_proposals = ToolProposalsStore(db_path=self.memory.db_path)
        self.face = FaceProfileStore(db_path=self.memory.db_path)
        self.videos_dir = config.get_generated_videos_dir(Path(data_dir).resolve() if data_dir is not None else None)
        # Migrate legacy single global repo once onto the lone legacy chat (never copied to new chats).
        if cfg.get("github_repo"):
            self.chats.migrate_legacy_repo_once(str(cfg["github_repo"]))
        self.registry = build_default_registry(disabled_names=cfg.get("disabled_tools"))
        self.router = ModelRouter(self.memory, self.runtime_cfg, self.registry)
        # Record 32: inject active owner rules into every system prompt.
        self.memory.rules_store = self.rules
        # Record 32b: seed the owner's strict immediate-documentation rule once +
        # proactive owner notifications store (also used by owner_notify tool).
        try:
            self.rules.ensure_defaults()
        except Exception:
            pass
        self.notify = OwnerNotifyStore(db_path=self.memory.db_path)
        self.memory.notify_store = self.notify
        # Record 32c: checkpoints + generation registry + strict seed lessons.
        self.checkpoints = CheckpointStore(db_path=self.memory.db_path)
        self._gen_events: dict[str, threading.Event] = {}
        try:
            seed_owner_lessons(self.memory)
        except Exception:
            pass
        # Record 32c: ZiMiL thinks on his own while the server runs (owner bell pings).
        self.thinker = None
        try:
            import os as _os_env

            if _os_env.environ.get("ZIMIL_THINK_LOOP", "1") != "0":
                from think_loop import ProactiveThinker

                self.thinker = ProactiveThinker(
                    db_path=self.memory.db_path,
                    memory=self.memory,
                    notify=self.notify,
                    rules=self.rules,
                    reports=self.reports,
                    generate_fn=lambda _msgs, _prm, _c: self.router.generate(_msgs, _prm, _c),
                    ctx_factory=lambda: self.tool_context(
                        allow_write=True,
                        chat_id="owner-think",
                        user_id="owner",
                        user_role="owner",
                        assistant_name=self.auth.assistant_name("owner"),
                    ),
                )
                self.thinker.start()
        except Exception:
            self.thinker = None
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

    # Record 32c: live generation registry for stop/resume.
    def _begin_gen(self, chat_id: str) -> threading.Event:
        ev = threading.Event()
        self._gen_events[str(chat_id)] = ev
        return ev

    def _end_gen(self, chat_id: str, ev: threading.Event) -> None:
        if self._gen_events.get(str(chat_id)) is ev:
            self._gen_events.pop(str(chat_id), None)

    def request_stop(self, chat_id: str) -> bool:
        ev = self._gen_events.get(str(chat_id or ""))
        if ev is None:
            return False
        ev.set()
        return True

    def tool_context(
        self,
        allow_write: bool = False,
        chat_id: str | None = None,
        session_repo: str = "",
        user_id: str = "owner",
        user_role: str = "owner",
        event_cb: Any = None,
        assistant_name: str = "",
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
            assistant_name=assistant_name,
        )


def _telegram_webhook_gate(expected_sec: str, got_sec: str, client_ip: str) -> tuple[bool, str]:
    """Fail-closed Telegram webhook gate (v2.4.8).

    Empty secret => only loopback callers are allowed; set secret => constant-time compare.
    Returns (allowed, error_message).
    """
    if not expected_sec:
        if client_ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return True, ""
        return False, "Webhook غير مفعّل (سر تيليجرام غير مضبوط) — رفض للحماية."
    if not hmac.compare_digest(expected_sec, got_sec):
        return False, "Unauthorized webhook secret"
    return True, ""


def _manifest_json() -> dict[str, Any]:
    return {
        "name": "ZiMiL — زميل",
        "short_name": "ZiMiL",
        "version": config.APP_VERSION,
        "description": "زميل دوز (ZiMiL) — فريق 16 وكيلاً ذكياً بذاكرة علمية مستقلة وأمان عالي ومصادر موثوقة مجانية.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#08131d",
        "theme_color": "#2a8cb5",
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

    # Record 24: biometric cooldown + login lockout live in the auth DB
    # (auth store) so restarts cannot reset an attacker's counters.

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

        def _trusted_client_ip(self) -> str:
            # Record 26: CF-Connecting-IP is trusted only when CF-Ray is also
            # present (the Cloudflare edge sets it on every proxied request).
            # A directly exposed server must not let callers spoof their IP
            # to dodge rate limits / cooldown keys.
            if self.headers.get("CF-Ray") and self.headers.get("CF-Connecting-IP"):
                return str(self.headers.get("CF-Connecting-IP")).strip()
            return str(self.client_address[0] if self.client_address else "") or ""

        def _owner_device_fp(self) -> str:
            ua = (self.headers.get("User-Agent") or "").strip()
            return hashlib.sha256(ua.encode("utf-8", "ignore")).hexdigest()[:32] if ua else ""

        def _bio_cooldown_key(self) -> str:
            return self._owner_device_fp() + "|" + self._trusted_client_ip()

        def _guest_mode_here(self) -> dict[str, Any] | None:
            """Active guest config IF it targets this device, else None."""
            try:
                gm = app_state.auth.get_guest_mode()
            except Exception:
                return None
            if not gm.get("enabled"):
                return None
            target = str(gm.get("device_fp") or "")
            here = self._owner_device_fp()
            if target and here and target != here:
                return None
            return gm

        def _guest_blocked(self, path: str, method: str) -> bool:
            """Record 17 guest/phone-restriction gate (the owner): when guest mode
            targets THIS device, requests outside the owner's allowed scopes
            are refused — for user AND owner sessions alike, because the lent
            phone may still hold the owner's login. Unlock surfaces (biometric
            challenge/verify, the guest toggle itself, status/login/logout)
            always pass so the owner can re-authenticate and lift the lock."""
            gm = self._guest_mode_here()
            if not gm:
                return False
            p = path or ""
            if (
                p in ("/api/auth/status", "/api/auth/logout", "/api/auth/guest", "/api/health", "/health/mind", "/api/auth/login", "/api/auth/register", "/api/auth/verify-email", "/api/auth/resend-code", "/api/auth/password-reset", "/api/auth/password-reset/confirm")
                or p.startswith("/api/auth/biometric/")
            ):
                return False
            if method == "GET" and p in ("/api/settings", "/api/models"):
                return False
            scope = _guest_scope_for_path(p, method)
            if scope is None:
                return method != "GET"
            return scope not in (gm.get("allowed") or [])

        def _canonical_owner_id(self, uid: str = "") -> str:
            """One stable server-side id for all owner biometrics (never stored on devices)."""
            try:
                ow = app_state.auth.get_owner()
                if ow:
                    return str(ow["id"])
            except Exception:
                pass
            return str(uid or "owner")

        def _biometric_requirements(self, owner_id: str) -> tuple[bool, bool, dict[str, Any]]:
            face_needed = app_state.face.has_face(owner_id)
            vstatus = app_state.voice.training_status(owner_id)
            vlock = bool(app_state.voice.get_settings(owner_id).get("lock_enabled"))
            voice_needed = bool(face_needed and vstatus.get("ready") and vlock)
            return face_needed, voice_needed, vstatus

        def _check_biometric_token(self, owner_id: str, token: str, action: str) -> tuple[bool, str]:
            """Camera-first gate (the owner): once a face is enrolled, sensitive owner switches
            need a live, unexpired, face-marked challenge for THIS action. When the
            voiceprint is fully trained AND the voice lock is on, a matched voice
            sample must mark the same challenge too. Before enrollment (bootstrap)
            the challenge is not required — enrollment happens right after login."""
            face_needed, voice_needed, _vs = self._biometric_requirements(owner_id)
            chal = app_state.face.get_challenge(token or "")
            if not face_needed:
                # Bootstrap (no face yet): the only extra demand is the reset chain —
                # when a recovery email is saved, its code is mandatory for a wipe.
                if action == "owner_reset" and app_state.auth.recovery_email():
                    if (
                        chal and not chal.get("expired") and not chal.get("consumed")
                        and str(chal.get("action")) == action
                        and str(chal.get("owner_id")) == str(owner_id)
                        and chal.get("email_ok")
                    ):
                        return True, ""
                    return False, "📧 الريست محتاج كود إيميل الاسترداد — اطلبه من خانة إعادة التعيين واكتبه."
                return True, ""
            if not chal or chal.get("expired") or chal.get("consumed"):
                return False, "📷 لازم تأكيد الكاميرا أولاً — الكاميرا بتفتح لوحدها، خليك قدامها ثانيتين."
            if str(chal.get("action")) != action or str(chal.get("owner_id")) != str(owner_id):
                return False, "تحدي التأكيد ده مش للعملية دي — ابدأ التأكيد من جديد."
            if not chal.get("face_ok"):
                return False, "📷 بصمة وشك لسه مش متأكدة — أكّد بالكاميرا أولاً."
            # Reset chain (the owner record 15): camera + voice together, then the
            # recovery-email code ورا بعض. If the voice keeps failing, a verified
            # email code may substitute for the voice on THIS reset challenge
            # (face is always mandatory); once an email is saved, its code is
            # part of every wipe. Normal owner-on never accepts the email factor.
            if action == "owner_reset":
                if voice_needed and not chal.get("voice_ok") and not chal.get("email_ok"):
                    return False, "🎙️ بصمة صوتك لسه مش متأكدة — جرّب تاني مع الكاميرا، أو كمّل بكود الإيميل."
                if app_state.auth.recovery_email() and not chal.get("email_ok"):
                    return False, "📧 باقي كود إيميل الاسترداد — اكتبه بعد الكاميرا والصوت."
                return True, ""
            if voice_needed and not chal.get("voice_ok"):
                return False, "🎙️ بصمة صوتك مطلوبة مع الكاميرا — قول أي حاجة بصوتك مرة واحدة."
            return True, ""

        def _consume_biometric(self, token: str) -> None:
            if token:
                try:
                    app_state.face.consume(str(token))
                except Exception:
                    pass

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
            return self._is_direct_local()

        def _is_direct_local(self) -> bool:
            """Loopback peer, local Host and no proxy headers: a tunnel or proxy is never local."""
            peer = (self.client_address[0] if self.client_address else "").strip()
            if peer not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return False
            if any(self.headers.get(h) for h in ("CF-Connecting-IP", "X-Forwarded-For", "X-Forwarded-Host", "Forwarded")):
                return False
            host = urllib.parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
            return host in ("", "127.0.0.1", "localhost", "::1")

        def _cross_origin_blocked(self) -> bool:
            """Refuse state-changing requests sent by another website's page."""
            origin = (self.headers.get("Origin") or "").strip()
            if not origin or urllib.parse.urlsplit(origin).netloc == (self.headers.get("Host") or ""):
                return False
            allowed = config.get_allowed_origins()
            if "*" in allowed or origin in allowed:
                return False
            self.close_connection = True
            self._send_json({"ok": False, "error": "طلب من موقع غير مسموح."}, 403)
            return True

        def _resolve_actor(self) -> dict[str, Any]:
            has_owner = app_state.auth.has_owner()
            tok_enabled = bool(config.get_access_token())
            session_tok = (self.headers.get("X-Dooz-Session") or "").strip() or self._cookie_value(SESSION_COOKIE_NAME)
            if session_tok:
                s_user = app_state.auth.get_session_user(session_tok)
                if s_user:
                    if s_user["role"] == "owner":
                        bound_fp = app_state.auth.owner_device_fp()
                        here_fp = self._owner_device_fp()
                        if bound_fp and here_fp and bound_fp != here_fp:
                            # New device: owner session is withheld until the recognition phrase.
                            return {
                                "authenticated": False,
                                "user_id": "",
                                "username": "",
                                "display_name": "",
                                "role": "",
                                "is_owner": False,
                                "auth_mode": "device_challenge",
                                "has_owner": has_owner,
                                "token_auth_enabled": tok_enabled,
                                "device_challenge": True,
                            }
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
                        "device_challenge": False,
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

            if path == "/terms":
                self._send_bytes((index_path.parent / "terms.html").read_bytes(), "text/html; charset=utf-8")
                return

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

            if path == "/logic-lab":
                ll_path = index_path.parent / "logic-lab.html"
                if ll_path.is_file():
                    self._send_bytes(ll_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "logic-lab.html missing"}, 404)
                return

            if path == "/hub":
                hub_path = index_path.parent / "v250-hub.html"
                if hub_path.is_file():
                    self._send_bytes(hub_path.read_bytes(), "text/html; charset=utf-8")
                else:
                    self._send_json({"error": "v250-hub.html missing"}, 404)
                return

            if path in ("/app.css", "/app.js", "/zimil-v2.js", "/zimil-avatar.js", "/v250-hub.js"):
                asset_path = index_path.parent / path.lstrip("/")
                if asset_path.is_file():
                    ctype = "text/css; charset=utf-8" if path.endswith(".css") else "application/javascript; charset=utf-8"
                    self._send_bytes(asset_path.read_bytes(), ctype)
                else:
                    self._send_json({"error": f"{path} missing"}, 404)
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
                        "device_challenge": bool(actor.get("device_challenge")),
                        "passphrase_set": app_state.auth.has_owner_passphrase(),
                        "biometric_face_enrolled": bool(
                            app_state.face.has_face(self._canonical_owner_id(actor.get("user_id") or ""))
                        ) if actor.get("has_owner") else False,
                        "voice_training_ready": bool(
                            app_state.voice.training_status(self._canonical_owner_id(actor.get("user_id") or "")).get("ready")
                        ) if actor.get("has_owner") else False,
                        "recovery_email_set": bool(app_state.auth.recovery_email()) if actor.get("has_owner") else False,
                        "guest_mode": {
                            "active": bool(self._guest_mode_here()),
                            "allowed": (self._guest_mode_here() or {}).get("allowed") or [],
                        },
                        "user": {
                            "id": actor["user_id"],
                            "username": actor["username"],
                            "display_name": actor["display_name"],
                            "role": actor["role"],
                            "assistant_name": app_state.auth.assistant_name(actor["user_id"]),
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

            if self._guest_blocked(path, "GET"):
                self._send_json({"ok": False, "error": "🔒 وضع الضيف مفعّل على الجهاز ده من المالك — الوصول متحدد لأماكن معينة بس دلوقتي.", "guest_mode": True}, 403)
                return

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

            if path == "/api/chat/checkpoint":
                # Record 32c: paused-task checkpoint for the active (or given) chat.
                _cid = str((query.get("chat_id") or [""])[0])
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _cp_now = app_state.checkpoints.get_active(_cid) if _cid else None
                self._send_json({"ok": True, "checkpoint": _cp_now})
                return

            if path == "/api/reports/file":
                # Record 32: report media is owner-only.
                if not is_owner:
                    self._send_json({"error": "ملفات الشكاوى للمالك فقط."}, 403)
                    return
                _rid = str((query.get("id") or ["0"])[0])
                _fname = Path(str((query.get("name") or [""])[0])).name
                _rdir = app_state.reports.reports_dir / _rid
                _target = _rdir / _fname
                if not _fname or not _target.is_file() or _target.parent.resolve() != _rdir.resolve():
                    self._send_json({"error": "الملف مش موجود."}, 404)
                    return
                _ctypes = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
                self._send_bytes(_target.read_bytes(), _ctypes.get(_target.suffix.lower(), "application/octet-stream"))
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

            if handle_hub_get(self, app_state, path, query, uid, is_owner):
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


            if path == "/api/voice/profile":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تشوف بصمة صوتك على حسابك."}, 401)
                    return
                _oid = self._canonical_owner_id(uid) if is_owner else uid
                self._send_json({
                    "ok": True,
                    "settings": app_state.voice.get_settings(_oid),
                    "samples": app_state.voice.list_samples(_oid),
                    "moods": MOOD_LABELS_AR,
                    "voice_training": app_state.voice.training_status(_oid),
                    "face_enrolled": app_state.face.has_face(_oid) if is_owner else False,
                    "faces": app_state.face.list_faces(_oid) if is_owner else [],
                })
                return

            if path == "/api/offline-pack":
                # Record 25: compact per-account knowledge pack the client caches
                # so ZiMiL keeps answering from the user's own saved data while
                # the server or the internet is down. Full server power returns
                # automatically on reconnect and queued requests flush in order.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "تسجيل الدخول مطلوب لحزمة الأوفلاين."}, 403)
                    return
                _lessons = app_state.memory.list_lessons(limit=200, status="verified")
                self._send_json({
                    "ok": True,
                    "version": config.APP_VERSION,
                    "generated_at": time.time(),
                    "assistant_name": app_state.auth.assistant_name(uid),
                    "is_owner": bool(is_owner),
                    "lessons": [
                        {"kind": str(it.get("kind") or ""), "title": str(it.get("title") or ""), "fix": str(it.get("fix") or "")}
                        for it in _lessons
                    ],
                    "profile": app_state.memory.profile_prompt_context(uid),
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
            path, query = self._parsed_url()
            if self._cross_origin_blocked():
                return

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
                # Public sandboxed Telegram Bot webhook (text + FREE voice note transcription, read-only, zero tools)
                import os as _os
                from telegram_bot import (
                    extract_telegram_input,
                    get_chat_prefs,
                    handle_bot_command,
                    send_telegram_reply,
                    send_telegram_voice_bytes,
                )
                from provider_health import record_provider_call
                expected_sec = (_os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
                got_sec = str(self.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
                _wg_ok, _wg_err = _telegram_webhook_gate(expected_sec, got_sec, str(self.client_address[0] or ""))
                if not _wg_ok:
                    self._send_json({"ok": False, "error": _wg_err}, 403)
                    return
                msg_obj = body.get("message") or body.get("edited_message") or {}
                tok_tg = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
                parsed_tg = extract_telegram_input(msg_obj, tok_tg)
                if not parsed_tg.get("ok"):
                    chat_err = str(parsed_tg.get("chat_id") or "")
                    err_reply = str(parsed_tg.get("error_reply") or "")
                    if tok_tg and chat_err and err_reply:
                        send_telegram_reply(tok_tg, chat_err, err_reply)
                    self._send_json({"ok": True, "ignored": bool(parsed_tg.get("ignored")), "input_type": parsed_tg.get("input_type", "unknown")})
                    return
                txt_tg = str(parsed_tg["text"])
                chat_id_tg = str(parsed_tg["chat_id"])
                # Record 18 (the owner): voice-dictated lent-phone mode — a voice
                # note from ANYWHERE («تلفوني هيكون مع صاحبي، خليه يقدر
                # يستخدم كذا وكذا بس») wakes ZiMiL for THIS intent, but runs
                # ONLY after the speaker is proven the owner by voiceprint
                # (when enrolled); typed text keeps the owner-chat rule. A
                # proven stranger is refused out loud, never executed.
                if parsed_tg.get("input_type") == "voice":
                    from unified_commands import detect_guest_dictation as _detect_gdict
                    from unified_commands import detect_guest_mode_phrase as _detect_gphrase

                    if _detect_gdict(txt_tg) or _detect_gphrase(txt_tg):
                        from privacy_shield import is_owner_telegram as _is_owner_tg_early

                        _v_dec, _v_score = _verify_owner_voice_b64(
                            app_state, self._canonical_owner_id(), str(parsed_tg.get("audio_b64") or "")
                        )
                        _owner_chat_early = _is_owner_tg_early(chat_id_tg)
                        if _v_dec == "not_owner":
                            _refuse = "⛔ الصوت ده مش صوت المالك — ما نفّذتش وضع الضيف. لو أنت المالك: سجّل بصمة صوتك من ZiMiL (بصمة الوجه + الصوت) أو ابعت الأمر كتابةً من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "refused", "reply": _refuse})
                            return
                        if _v_dec == "unavailable" and not _owner_chat_early:
                            _refuse2 = "⛔ ما قدرتش أتأكد إن الصوت صوت المالك (بصمة الصوت لسه مش مفعّلة أو الصوت قصير/مش مفهوم) — فعّل «بصمة الوجه + الصوت» في ZiMiL الأول وبعدين ابعت تاني، أو اكتب الأمر من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse2)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "unverified", "reply": _refuse2})
                            return
                        from unified_commands import handle_unified_command as _huc_guest

                        _gres = _huc_guest(
                            txt_tg,
                            db_path=app_state.memory.db_path,
                            channel="telegram",
                            user_id=chat_id_tg,
                            is_owner=(_v_dec == "owner") or _owner_chat_early,
                            voice_verified=True if _v_dec == "owner" else None,
                        )
                        _greply = str((_gres or {}).get("reply") or "تم.")
                        if _v_dec == "owner":
                            _greply = "🎙️ تم التحقق بالصوت: الصوت صوت المالك ✅\n" + _greply
                        elif _v_dec == "unavailable":
                            _greply = "⚠️ ملحوظة: بصمة الصوت لسه مش مفعّلة على السيرفر — نفّذت بناءً على شات المالك. فعّل بصمة صوتك في ZiMiL لتأكيد إضافي بالصوت قبل أي تنفيذ عن بُعد.\n" + _greply
                        send_telegram_reply(tok_tg, chat_id_tg, _greply)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": _v_dec, "reply": _greply})
                        return
                cmd_res = handle_bot_command(txt_tg, chat_id_tg, app_state.memory.db_path)
                if cmd_res is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, cmd_res["reply"])
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": "command",
                        "command": cmd_res["command"],
                        "reply": cmd_res["reply"],
                    })
                    return
                # the owner directive (bridge record 9): wake gating applies to VOICE ONLY —
                # any text is answered freely; a voice note wakes ZiMiL ONLY on the
                # 2 strict phrases («رد يا زميل» / «بقول لك يا زميل»), otherwise silent.
                if parsed_tg.get("input_type") == "voice":
                    from wake_intent import evaluate_wake_intent
                    wv_tg = evaluate_wake_intent(txt_tg)
                    if not wv_tg.get("should_reply"):
                        self._send_json({"ok": True, "ignored": True, "input_type": "voice", "wake": "silenced"})
                        return
                    if wv_tg.get("mode") == "ack":
                        ack_tg = str(wv_tg.get("ack_reply") or "سامعك، أمرك.")
                        send_telegram_reply(tok_tg, chat_id_tg, ack_tg)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "reply": ack_tg, "wake": "ack"})
                        return
                    txt_tg = str(wv_tg.get("command_tail") or txt_tg)[:600]
                from privacy_shield import enforce_public_privacy, guard_identity_reply, is_owner_telegram
                from greeting_engine import format_turn_reply
                from quota_guard import record_and_check_quota
                from conversation_memory import (
                    consume_pending_confirmation,
                    get_history,
                    maybe_set_pending_action,
                    save_turn,
                )
                tg_is_owner = is_owner_telegram(chat_id_tg)
                # Passive voice learning (the owner record 15): the owner's own voice
                # notes quietly teach the voiceprint degree-by-degree from real
                # conversation — long before the voice lock becomes a primary factor.
                if tg_is_owner and parsed_tg.get("input_type") == "voice" and parsed_tg.get("audio_b64"):
                    try:
                        from telegram_bot import convert_audio_to_wav16
                        from voice_guard import classify_voice_state

                        _raw = base64.b64decode(str(parsed_tg["audio_b64"]))
                        _wav = convert_audio_to_wav16(_raw, ".ogg")
                        if _wav:
                            _feats = extract_wav_features(_wav)
                            if float(_feats.get("duration_s") or 0.0) >= 1.2:
                                _mood = str((classify_voice_state(_feats) or {}).get("state") or "normal")
                                if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                                    _mood = "normal"
                                app_state.voice.enroll(
                                    _feats, mood=_mood, label="محادثة صوتية",
                                    owner_id=self._canonical_owner_id(),
                                )
                    except Exception:
                        pass
                # Handle yes/start/cancel confirmations against the previous turn (e.g. "افتح كاميرا" -> "ابدا")
                conf_tg = consume_pending_confirmation(app_state.memory.db_path, chat_id_tg, txt_tg)
                if conf_tg is not None:
                    rep_cf = enforce_public_privacy(conf_tg["reply"], is_owner=tg_is_owner)
                    save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                    save_turn(app_state.memory.db_path, chat_id_tg, "assistant", rep_cf)
                    send_telegram_reply(tok_tg, chat_id_tg, rep_cf)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": rep_cf,
                        "source": "pending-confirm",
                    })
                    return
                guarded_tg = guard_identity_reply(txt_tg, chat_id_tg, app_state.memory.db_path, is_owner=tg_is_owner)
                if guarded_tg is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, guarded_tg)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": guarded_tg,
                        "source": "privacy-shield",
                    })
                    return
                now_ts = time.time()
                bkey = f"tg:{chat_id_tg}"
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(bkey, []) if now_ts - t < 60.0]
                    if len(bucket) >= 12:
                        self._send_json({"ok": True, "rate_limited": True})
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[bkey] = bucket
                q_info = record_and_check_quota(app_state.memory.db_path, bkey, "messages")
                turn_idx = max(0, q_info["used"] - 1)
                t0_tg = time.time()
                tg_ctx = ToolContext(
                    source="web" if tg_is_owner else "guest",
                    allow_write=False,
                    memory_api=app_state.memory if tg_is_owner else None,
                    chats_api=None,
                    session_repo="",
                    user_id="owner" if tg_is_owner else bkey,
                    user_role="owner" if tg_is_owner else "user",
                    assistant_name=app_state.auth.assistant_name("owner") if tg_is_owner else "",
                )
                tg_msgs = get_history(app_state.memory.db_path, chat_id_tg, limit=8) + [{"role": "user", "content": txt_tg}]
                res_tg = app_state.router.generate(tg_msgs, txt_tg, tg_ctx, allow_cache=True)
                ms_tg = int((time.time() - t0_tg) * 1000)
                src_tg = str(res_tg.get("source") or res_tg.get("model") or "local").split(":")[0]
                record_provider_call(app_state.memory.db_path, src_tg, ok=True, latency_ms=ms_tg)
                reply_tg = format_turn_reply(txt_tg, str(res_tg.get("reply") or ""), turn_index=turn_idx, seed=bkey)
                reply_tg = enforce_public_privacy(reply_tg, is_owner=tg_is_owner)[:3800]
                save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                save_turn(app_state.memory.db_path, chat_id_tg, "assistant", reply_tg)
                maybe_set_pending_action(app_state.memory.db_path, chat_id_tg, txt_tg, reply_tg)
                if q_info["warning"]:
                    reply_tg = (reply_tg + "\n\n" + q_info["warning"])[:3800]
                if parsed_tg.get("input_type") == "voice":
                    reply_tg = f"🎙️ سمعتك: «{txt_tg[:140]}»\n\n{reply_tg}"[:3800]
                try:
                    from offline_vault import record_vault_entry
                    record_vault_entry("telegram_" + parsed_tg.get("input_type", "text"), txt_tg, reply_tg, source=src_tg, vault_path=app_state.memory.db_path.parent / "learning_vault.jsonl")
                except Exception:
                    pass
                prefs_tg = get_chat_prefs(app_state.memory.db_path, chat_id_tg)
                sent_voice_tg = False
                if tg_is_owner and prefs_tg["voice_reply"] and reply_tg and len(reply_tg) <= 600:
                    try:
                        cfg_tts = app_state.runtime_cfg.get()
                        audio_tg, mime_tg, _meta_tg = synthesize_tts_gemini(
                            text=reply_tg,
                            model_id=str(cfg_tts.get("tts_model") or "").strip() or None,
                            voice=str(cfg_tts.get("tts_voice") or "").strip() or None,
                            style_key=str(cfg_tts.get("tts_style") or "msa_modern").strip(),
                        )
                        if audio_tg:
                            sent_voice_tg = send_telegram_voice_bytes(
                                tok_tg, chat_id_tg, audio_tg,
                                filename="zimil_reply.wav", mime_type=mime_tg,
                            )
                    except Exception:
                        sent_voice_tg = False
                if not sent_voice_tg:
                    send_telegram_reply(tok_tg, chat_id_tg, reply_tg)
                self._send_json({
                    "ok": True,
                    "chat_id": chat_id_tg,
                    "input_type": parsed_tg.get("input_type", "text"),
                    "stt": parsed_tg.get("stt", "none"),
                    "voice_reply_pref": prefs_tg["voice_reply"],
                    "voice_sent": sent_voice_tg,
                    "reply": reply_tg,
                    "source": str(res_tg.get("source") or res_tg.get("model") or "local"),
                })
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
                client_ip = self._trusted_client_ip() or "anon"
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
                from privacy_shield import enforce_public_privacy, guard_identity_reply
                from greeting_engine import format_turn_reply
                from quota_guard import record_and_check_quota
                guarded_g = guard_identity_reply(msg, client_ip, app_state.memory.db_path, is_owner=False)
                if guarded_g is not None:
                    self._send_json({"ok": True, "reply": guarded_g, "source": "privacy-shield", "latency_ms": 0})
                    return
                qg = record_and_check_quota(app_state.memory.db_path, f"guest:{client_ip}", "messages")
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
                g_reply = format_turn_reply(msg, str(res_g.get("reply") or ""), turn_index=max(0, qg["used"] - 1), seed=client_ip)
                g_reply = enforce_public_privacy(g_reply, is_owner=False)
                if qg["warning"]:
                    g_reply += "\n\n" + qg["warning"]
                self._send_json({
                    "ok": True,
                    "reply": g_reply,
                    "source": str(res_g.get("source") or res_g.get("model") or "guest"),
                    "latency_ms": int(res_g.get("latency_ms") or 0),
                })
                return

            if path == "/api/auth/register":
                # Record 18 (the owner): the user registers HIMSELF with his own
                # email + password — the owner no longer creates accounts
                # one by one. When SMTP is configured on the server, the
                # inbox must be proven with the emailed code before any
                # session exists (Record 31: also without SMTP — the account
                # stays pending, no session, until SMTP is set + verified).
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لسه مفيش حساب مالك على السيرفر — الإعداد الأول من جهاز السيرفر."}, 409)
                    return
                if body.get("accept_terms") is not True:
                    self._send_json({"ok": False, "error": "لازم توافق على شروط الاستخدام علشان تكمل التسجيل."}, 400)
                    return
                try:
                    _reg_user = app_state.auth.create_self_user(
                        str(body.get("email") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if _smtp_configured():
                    _mail_sent = False
                    try:
                        _reg_code = app_state.auth.issue_email_code(_reg_user["email"], "register")
                        _mail_sent = _zimil_send_smtp_email(
                            _reg_user["email"],
                            "ZiMiL — كود تأكيد حسابك",
                            f"كود تأكيد حسابك في ZiMiL هو: {_reg_code}\n"
                            "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                        )
                    except ValueError:
                        _mail_sent = False
                    if not _mail_sent:
                        # Record 31 (the owner): never silently strand the user at a
                        # code prompt for a code that never arrived. The
                        # account stays pending-unverified; resend works once
                        # SMTP is fixed via `dooz key`.
                        self._send_json({"ok": False, "error": "الحساب اتعمل لكن تعذّر إرسال كود التأكيد إلى إيميلك — تأكد من ضبط SMTP على السيرفر بأمر (dooz key) في Termux ثم اطلب كوداً جديداً من زر «إعادة إرسال الكود». لن يتم أي تسجيل دخول قبل تأكيد الإيميل بالكود.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                        return
                    self._send_json({"ok": True, "needs_verification": True, "email": _reg_user["email"], "mail_sent": _mail_sent, "message": "📧 الحساب اتعمل — اكتب كود التأكيد اللي وصلّك على إيميلك (صالح 10 دقائق)."})
                    return
                # Record 31 (the owner): NO silent unconfirmed accounts. Without
                # SMTP no code can arrive, so the account stays pending and
                # NO session is issued — it activates once SMTP is set via
                # `dooz key` and the emailed code is verified (resend works
                # then). Login is gated for unverified emails in auth.py.
                self._send_json({"ok": False, "error": "الحساب اتعمل لكن سيرفر الإيميل (SMTP) مش مضبوط على السيرفر بعد، فمفيش كود تأكيد هيوصلك دلوقتي. من فضلك كلّم الإدارة تضبط SMTP بأمر (dooz key) في Termux، وبعدين اطلب كود جديد من زر «ابعت تاني» — الحساب هيتفعّل فوراً أول ما تكتب الكود. لن يتم أي تسجيل دخول قبل تأكيد الإيميل.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                return

            if path == "/api/auth/verify-email":
                _ver_email = str(body.get("email") or "")
                if app_state.auth.verify_email_code(_ver_email, str(body.get("code") or ""), "register"):
                    _ver_user = app_state.auth.confirm_user_email(_ver_email)
                    if not _ver_user:
                        self._send_json({"ok": False, "error": "الحساب مش موجود."}, 404)
                        return
                    _ver_token = app_state.auth.create_session_for_user(_ver_user["id"])
                    self._send_json(
                        {"ok": True, "user": {"id": _ver_user["id"], "username": _ver_user["username"], "display_name": _ver_user["display_name"], "role": _ver_user["role"], "email": _ver_user["email"], "email_verified": True}, "message": "✅ إيميلك اتأكد — أهلاً بيك في ZiMiL."},
                        extra_cookies=[self._session_cookie_header(_ver_token)],
                    )
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو انتهى (10 دقائق/3 محاولات) — اطلب كود جديد."}, 400)
                return

            if path in ("/api/auth/resend-code", "/api/auth/password-reset"):
                # Record 18: code delivery for register/reset — always a
                # generic {"ok": true} so nobody can probe which emails exist.
                _rc_purpose = "reset" if path == "/api/auth/password-reset" else "register"
                _rc_email = str(body.get("email") or "")
                if _rc_purpose == "reset":
                    _rc_user = app_state.auth.user_by_email(_rc_email)
                    _rc_role = ""
                    if _rc_user:
                        try:
                            _rc_role = str(_rc_user.get("role") or "")  # type: ignore[attr-defined]
                        except Exception:
                            try:
                                _rc_role = str(_rc_user["role"] or "")  # type: ignore[index]
                            except Exception:
                                _rc_role = ""
                    if _rc_role == "owner" and _rc_email.strip().lower() != _owner_reset_email():
                        self._send_json({"ok": False, "error": "استرداد كلمة مرور حساب المالك يتم فقط عبر إيميل المالك المعتمد المعرّف على السيرفر."}, 403)
                        return
                if not _smtp_configured():
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password)."}, 503)
                    return
                if app_state.auth.user_by_email(_rc_email):
                    try:
                        _rc_code = app_state.auth.issue_email_code(_rc_email, _rc_purpose)
                        if _rc_purpose == "reset":
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود استرداد كلمة المرور",
                                f"كود استرداد كلمة مرور حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش الاسترداد، تجاهل الرسالة وغيّر كلمة مرور بريدك لو حد غيرك طلبه.",
                            )
                        else:
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود تأكيد حسابك",
                                f"كود تأكيد حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                            )
                    except ValueError:
                        pass  # resend cooldown — stay generic
                    except Exception:
                        pass
                self._send_json({"ok": True})
                return

            if path == "/api/auth/password-reset/confirm":
                _rp_email = str(body.get("email") or "")
                try:
                    _rp_ok = app_state.auth.reset_user_password_by_code(
                        _rp_email, str(body.get("code") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if not _rp_ok:
                    self._send_json({"ok": False, "error": "الكود غلط أو انتهى — اطلب كود استرداد جديد."}, 400)
                    return
                _rp_user = app_state.auth.user_by_email(_rp_email)
                _rp_payload = {"ok": True, "message": "✅ كلمة المرور اتغيّرت — أهلاً بيك من جديد."}
                if _rp_user:
                    _rp_token = app_state.auth.create_session_for_user(_rp_user["id"])
                    self._send_json(_rp_payload, extra_cookies=[self._session_cookie_header(_rp_token)])
                    return
                self._send_json(_rp_payload)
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
                    token = app_state.auth.create_session_for_user(owner["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                    app_state.auth.bind_owner_device(self._owner_device_fp())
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
                import auth as _auth_mod
                _client_ip = str(self.client_address[0] or "unknown")
                if body.get("username") or body.get("password"):
                    _uname_key = "user:" + str(body.get("username") or "").strip().lower()
                    _ip_key = "ipuser:" + _client_ip
                    if app_state.auth.login_locked(_uname_key) or app_state.auth.login_locked(_ip_key, max_failures=15):
                        self._send_json(
                            {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                            429,
                        )
                        return
                    try:
                        res = app_state.auth.authenticate(
                            str(body.get("username") or ""),
                            str(body.get("password") or ""),
                        )
                    except ValueError:
                        # Record 31: correct password but the inbox was never
                        # verified — guide to code confirmation, no lockout hit.
                        self._send_json({"ok": False, "needs_verification": True, "email": str(body.get("username") or "").strip().lower(), "error": "الحساب لسه مش متفعل — أكّد إيميلك بكود التأكيد الأول (خانة «إنشاء حساب جديد» ← اكتب الكود)، أو اطلب كود جديد من «ابعت تاني» بعد ضبط SMTP."})
                        return
                    if not res:
                        app_state.auth.record_login_failure(_uname_key)
                        app_state.auth.record_login_failure(_ip_key)
                        self._send_json({"ok": False, "error": "بيانات الدخول غير صحيحة."}, 401)
                        return
                    app_state.auth.record_login_success(_uname_key)
                    app_state.auth.record_login_success(_ip_key)
                    token, user = res
                    if user.get("role") == "user" and not user.get("email_verified") and _smtp_configured():
                        # Record 18: account created by email but not yet proven
                        # — no session until the emailed code is confirmed.
                        self._send_json({"ok": False, "needs_verification": True, "email": user.get("email") or "", "error": "أكّد إيميلك بالكود اللي وصلّك على بريدك الأول (خانة «حساب جديد بالإيميل» ← تأكيد الكود)، أو اطلب كود جديد."})
                        return
                    if user.get("role") == "owner":
                        app_state.auth.bind_owner_device(self._owner_device_fp())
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
                _token_key = "ip:" + _client_ip
                if app_state.auth.login_locked(_token_key):
                    self._send_json(
                        {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                        429,
                    )
                    return
                provided = str(body.get("token") or "").strip()
                if not provided or not hmac.compare_digest(provided, required):
                    app_state.auth.record_login_failure(_token_key)
                    self._send_json({"ok": False, "error": "رمز الدخول غير صحيح."}, 401)
                    return
                app_state.auth.record_login_success(_token_key)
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
                        "dooz_token=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                        + ("; Secure" if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else ""),
                    ],
                )
                return

            if path == "/api/auth/owner/phrase":
                # Owner recognition from a NEW device via the small secret phrase (the owner directive).
                import auth as _auth_mod
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد."}, 409)
                    return
                if not app_state.auth.has_owner_passphrase():
                    self._send_json(
                        {"ok": False, "error": "لم يتم تعيين كلمة التعرف بعد — سجّل دخولك الأول من جهازك ثم اعمل «تعيين كلمة التعرف»."},
                        409,
                    )
                    return
                _pk = "phrase:owner"
                if app_state.auth.login_locked(_pk):
                    self._send_json({"ok": False, "error": "تم إيقاف التعرف مؤقتاً بعد محاولات فاشلة — حاول بعد دقائق قليلة."}, 429)
                    return
                if not app_state.auth.verify_owner_passphrase(str(body.get("phrase") or "")):
                    app_state.auth.record_login_failure(_pk)
                    self._send_json({"ok": False, "error": "كلمة التعرف غير صحيحة."}, 401)
                    return
                app_state.auth.record_login_success(_pk)
                owner_row = app_state.auth.get_owner()
                if not owner_row:
                    self._send_json({"ok": False, "error": "حساب المالك غير موجود."}, 409)
                    return
                # Camera-first (the owner): once the owner's face is enrolled, the phrase
                # alone no longer opens owner mode — a live camera-marked challenge is required.
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(str(owner_row["id"]), _bio_tok, "owner_on")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                self._consume_biometric(_bio_tok)
                token = app_state.auth.create_session_for_user(owner_row["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._send_json(
                    {"ok": True, "is_owner": True, "user": owner_row},
                    extra_cookies=[self._session_cookie_header(token)],
                )
                return

            # ---- Owner biometrics: camera-first challenges + voice training (server-only data) ----
            if path == "/api/auth/biometric/challenge":
                _action = str(body.get("action") or "owner_on")
                if _action not in _BIO_VALID_ACTIONS:
                    self._send_json({"ok": False, "error": "إجراء غير معروف للتأكيد البيومتري."}, 400)
                    return
                if app_state.auth.has_owner():
                    _oid = self._canonical_owner_id()
                else:
                    _a0 = self._resolve_actor()
                    if not (_a0.get("is_owner") and _a0.get("auth_mode") == "local_open"):
                        self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد — فعّل حساب المالك أولاً من الجهاز المحلي."}, 409)
                        return
                    _oid = "owner"
                _wait = app_state.auth.bio_cooldown_until(self._bio_cooldown_key()) - time.time()
                if _wait > 0:
                    self._send_json({"ok": False, "error": f"⛔ استنى {int(_wait) + 1} ثانية وبعدين جرّب تاني.", "locked": True}, 429)
                    return
                _chal = app_state.face.create_challenge(_oid, _action, channel="web")
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    "ok": True,
                    "token": _chal["token"],
                    "action": _action,
                    "expires_in": _chal["expires_in"],
                    "face_enrolled": _face_needed,
                    "voice_needed": _voice_needed,
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/face/enroll":
                _a0 = self._resolve_actor()
                if not _a0.get("authenticated") or not _a0.get("is_owner"):
                    self._send_json({"ok": False, "error": "تسجيل بصمة الوجه متاح للمالك بعد تسجيل الدخول فقط."}, 403)
                    return
                _oid = self._canonical_owner_id(_a0.get("user_id") or "")
                try:
                    _rec = app_state.face.enroll_face(_oid, body.get("frames") or [], str(body.get("label") or ""), embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_rec, "face_enrolled": True})
                return

            if path == "/api/auth/biometric/face/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                try:
                    _vres = app_state.face.verify_face(_oid, body.get("frames") or [], embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                _attempts_left = _BIO_MAX_FAILURES
                _locked = False
                if _vres.get("matched"):
                    app_state.face.mark_face(_tok, float(_vres.get("score") or 0.0))
                elif _vres.get("enrolled"):
                    _fails = app_state.face.bump_failure(_tok, "face")
                    _attempts_left = max(0, _BIO_MAX_FAILURES - _fails)
                    _locked = _fails >= _BIO_MAX_FAILURES
                    if _locked:
                        app_state.face.consume(_tok)
                        app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    **_vres,
                    "face_ok": bool(_vres.get("matched")),
                    "attempts_left": _attempts_left,
                    "locked": _locked,
                    "lock_message": "⛔ محاولات غلط كتير — اتقفل التحدي ده، ابدأ من جديد." if _locked else None,
                    "action": _chal.get("action"),
                    "voice_needed": _voice_needed,
                    "voice_ready": bool(_vstatus.get("ready")),
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/voice/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.has_face(_oid) and not _chal.get("face_ok"):
                    self._send_json({"ok": False, "error": "📷 أكّد بالكاميرا أولاً — وبعدها نحفظ صوتك.", "camera_required": True}, 403)
                    return
                try:
                    _feats = body.get("features")
                    if not _feats and body.get("wav_b64"):
                        _feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(_feats, dict):
                        self._send_json({"ok": False, "error": "أرسل wav_b64 (مقطع صوتي قصير)."}, 400)
                        return
                    _vset = app_state.voice.get_settings(_oid)
                    _vbefore = app_state.voice.training_status(_oid)
                    if _vbefore.get("ready") and _vset.get("lock_enabled"):
                        _vr = app_state.voice.verify(_feats, owner_id=_oid)
                        # the owner record 16: once the FACE has passed live, the gate
                        # stays with him on voice (noise/other voices around him):
                        # he gets more voice retries to bring the mic closer and
                        # re-speak — the challenge TTL still bounds brute force.
                        _voice_cap = 6 if _chal.get("face_ok") else _BIO_MAX_FAILURES
                        _attempts_left = _voice_cap
                        _locked = False
                        if _vr.get("speaker_is_owner"):
                            app_state.face.mark_voice(_tok, float(_vr.get("score") or 0.0))
                        else:
                            _fails = app_state.face.bump_failure(_tok, "voice")
                            _attempts_left = max(0, _voice_cap - _fails)
                            _locked = _fails >= _voice_cap
                            if _locked:
                                app_state.face.consume(_tok)
                                app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                        self._send_json({
                            "ok": True, "mode": "verify", **_vr,
                            "face_ok": bool(_chal.get("face_ok")),
                            "voice_ok": bool(_vr.get("speaker_is_owner")),
                            "attempts_left": _attempts_left,
                            "locked": _locked,
                            "lock_message": "⛔ جرّبت كتير والصوت لسه مش متأكد — اتقفل التحدي ده، ابدأ من جديد (في مكان أهدى أو المايك أقرب)." if _locked else None,
                            "voice_training": _vbefore,
                        })
                        return
                    if float(_feats.get("duration_s") or 0.0) < 1.2:
                        self._send_json({"ok": False, "error": "المقطع قصير زيادة — اتكلم ثانيتين على الأقل عشان بصمة صوتك تتقاس صح."}, 400)
                        return
                    _mood = str(body.get("mood") or "")
                    if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                        _mood = (_vbefore.get("missing_moods") or ["normal"])[0]
                    _rec = app_state.voice.enroll(_feats, mood=_mood, owner_id=_oid)
                    _vafter = app_state.voice.training_status(_oid)
                    self._send_json({
                        "ok": True, "mode": "enroll", "item": _rec,
                        "face_ok": bool(_chal.get("face_ok")),
                        "voice_ok": bool(_chal.get("voice_ok")),
                        "voice_training": _vafter,
                        "message": _vafter.get("message"),
                    })
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/auth/biometric/email/start":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول (وضع المالك ← نسيت كل حاجة) وبعدين اطلب كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _stored_email = app_state.auth.recovery_email()
                if not _stored_email:
                    self._send_json({"ok": False, "error": "لسه مفيش إيميل استرداد محفوظ — احفظه من الإعدادات: «بصمة الوجه + الصوت» وبكلمة مرورك.", "camera_required": True}, 409)
                    return
                import os as _os

                _smtp_user = (_os.environ.get("DOOZ_SMTP_USER") or "").strip()
                _smtp_pass = (_os.environ.get("DOOZ_SMTP_PASS") or "").strip()
                if not _smtp_user or not _smtp_pass:
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password).", "camera_required": True}, 503)
                    return
                if time.time() - app_state.face.last_email_code_at(_oid) < 60:
                    self._send_json({"ok": False, "error": "استنى دقيقة قبل طلب كود جديد."}, 429)
                    return
                _code = app_state.face.create_email_code(_oid, _stored_email)
                def _deliver_recovery() -> None:
                    _zimil_send_smtp_email(
                        _stored_email,
                        "ZiMiL — كود إعادة تعيين حساب المالك",
                        f"كود إعادة تعيين حساب المالك في ZiMiL هو: {_code}\n"
                        "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتوش، تجاهل الرسالة (وغيّر كلمة مرور جيميلك لو حد غيرك طلبه).",
                    )

                threading.Thread(target=_deliver_recovery, daemon=True).start()
                _mail_masked = (_stored_email[0] + "***@" + _stored_email.split("@", 1)[-1]) if "@" in _stored_email else "إيميلك"
                self._send_json({"ok": True, "message": f"📧 الكود اتبعت على {_mail_masked} — صالح 10 دقائق."})
                return

            if path == "/api/auth/biometric/email/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول وبعدين أكّد كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.verify_email_code(_oid, str(body.get("code") or "")):
                    app_state.face.mark_email(_tok)
                    self._send_json({"ok": True, "email_ok": True, "message": "✅ الإيميل اتأكد — دوس «إعادة تعيين» وهيتنفّذ."})
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو خلص — اكتب أحدث كود من إيميلك (3 محاولات كحد أقصى وبعدها الكود بيتلغي)."})
                return

            if path == "/api/auth/owner/reset":
                _tok = str(body.get("token") or body.get("code") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "التحدي خلص أو غلط — ابدأ من تيليجرام بـ /ownerreset تاني.", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _face_needed, _voice_needed, _vst = self._biometric_requirements(_oid)
                _ok_bio, _err_bio = self._check_biometric_token(_oid, _tok, "owner_reset")
                _telegram_bootstrap = (not _face_needed) and str(_chal.get("channel")) == "telegram"
                if not _ok_bio or (not _face_needed and not _chal.get("email_ok") and not _telegram_bootstrap):
                    # Channels that may wipe the account: face+voice challenge,
                    # a verified recovery-email code, or (pre-enrollment only) a
                    # code issued inside the OWNER's Telegram chat. Never an
                    # anonymous web hit.
                    self._send_json({
                        "ok": False,
                        "error": _err_bio or "لإعادة التعيين: أكّد بالكاميرا (+الصوت) أو بكود إيميل الاسترداد — أو ابدأ من تيليجرام بـ /ownerreset confirm.",
                        "camera_required": True,
                    }, 403)
                    return
                _res = app_state.auth.reset_owner_account()
                if not _res.get("ok"):
                    self._send_json({"ok": False, "error": str(_res.get("error") or "تعذر المسح.")}, 409)
                    return
                self._send_json({"ok": True, "message": "✅ تم مسح حساب المالك وكل بصماته من السيرفر. أنشئ حساباً جديداً من تيليجرام بـ /ownercreate أو من الجهاز المحلي."})
                return

            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"], "device_challenge": bool(actor.get("device_challenge"))}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if self._guest_blocked(path, "POST"):
                self._send_json({"ok": False, "error": "🔒 وضع الضيف مفعّل على الجهاز ده من المالك — الوصول متحدد لأماكن معينة بس دلوقتي.", "guest_mode": True}, 403)
                return

            if path == "/api/auth/assistant-name":
                try:
                    app_state.auth.set_assistant_name(uid or "", str(body.get("name") or ""))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True})
                return

            if path == "/api/auth/guest":
                # Record 17: owner toggles the lent-phone restriction. Enabling
                # targets THIS device fingerprint; lifting it needs the live
                # biometric gate (action guest_toggle) like other sensitive
                # switches. Telegram (owner chat) toggles via unified phrases.
                if not is_owner:
                    self._send_json({"ok": False, "error": "وضع الضيف يتحكم فيه المالك فقط."}, 403)
                    return
                _gtok = str(body.get("biometric_token") or "")
                _gok, _gerr = self._check_biometric_token(self._canonical_owner_id(uid), _gtok, "guest_toggle")
                if not _gok:
                    self._send_json({"ok": False, "error": _gerr, "camera_required": True}, 403)
                    return
                _genabled = bool(body.get("enabled"))
                _gallowed = body.get("allowed") if isinstance(body.get("allowed"), list) else None
                _gm2 = app_state.auth.set_guest_mode(_genabled, _gallowed, self._owner_device_fp() if _genabled else "")
                self._consume_biometric(_gtok)
                self._send_json({"ok": True, "guest_mode": _gm2})
                return

            if path == "/api/auth/me/email":
                # Record 17: a regular user attaches the email that restores
                # his account data on a new phone (password-checked).
                if urole != "user" or is_owner:
                    self._send_json({"ok": False, "error": "إيميل الاسترجاع للمستخدمين العاديين — المالك بيحفظ إيميل الاسترداد من خانته الخاصة."}, 403)
                    return
                try:
                    _mer = app_state.auth.set_user_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_mer})
                return

            if path == "/api/auth/owner/passphrase":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعيين كلمة التعرف متاح للمالك فقط."}, 403)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "passphrase_set")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    app_state.auth.set_owner_passphrase_checked(
                        uid, str(body.get("password") or ""), str(body.get("phrase") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._consume_biometric(_bio_tok)
                self._send_json({"ok": True, "message": "تم تعيين كلمة التعرف وربط هذا الجهاز."})
                return

            if path == "/api/auth/owner/email":
                if not is_owner or uid == "owner" or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "حفظ إيميل الاسترداد متاح لحساب المالك المسجل فقط."}, 403)
                    return
                try:
                    _saved = app_state.auth.set_recovery_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, "message": "اتحفظ إيميل الاسترداد على السيرفر ✓ — هيتبعت عليه كود عند إعادة التعيين فقط."})
                return

            if path == "/api/auth/owner/unbind":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فك الارتباط متاح للمالك فقط."}, 403)
                    return
                app_state.auth.unbind_owner_device()
                self._send_json({"ok": True, "message": "تم فك ارتباط الجهاز — يُطلب التعرف من أي جهاز عند الدخول القادم."})
                return

            if path == "/api/auth/owner/update":
                if not is_owner or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تعديل بيانات المالك متاح لحساب المالك فقط."}, 403)
                    return
                if uid == "owner":
                    self._send_json({"ok": False, "error": "سجّل دخولك بحساب المالك أولاً."}, 401)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "owner_update")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    updated = app_state.auth.update_owner(
                        owner_id=uid,
                        current_password=str(body.get("current_password") or ""),
                        new_username=str(body.get("new_username") or ""),
                        new_password=str(body.get("new_password") or ""),
                        new_display_name=str(body.get("new_display_name") or ""),
                    )
                    self._consume_biometric(_bio_tok)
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
                        email=str(body.get("email") or ""),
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
                    _cid = str(body.get("chat_id") or "").strip()
                    if _cid and not (is_owner and _cid.startswith("owner-")):
                        _cid = ""
                    self._send_json(
                        app_state.chats.create_chat(
                            str(title) if title else None,
                            github_repo=repo,
                            github_branch=branch,
                            user_id=uid,
                            user_role=urole,
                            chat_id=_cid,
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
                        assistant_name=app_state.auth.assistant_name(uid),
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
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تسجّل بصمة صوتك على حسابك."}, 403)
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
                        mood=_zimil_auto_voice_mood(body.get("mood"), feats),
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
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تفعّل قفل بصمة صوتك على حسابك."}, 403)
                    return
                thr = body.get("threshold")
                st_v = app_state.voice.set_lock(
                    enabled=bool(body.get("enabled", False)),
                    threshold=float(thr) if thr is not None else None,
                    owner_id=uid,
                )
                self._send_json({"ok": True, "settings": st_v})
                return

            if path == "/api/voice/approve":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول لتفعيل بصمة صوتك."}, 403)
                    return
                self._send_json({"ok": True, "settings": app_state.voice.approve(owner_id=uid)})
                return

            if path == "/api/rules":
                # Record 32: owner standing rules (الظابط place) — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مكان القواعد للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _r = app_state.rules.create(
                            str(body.get("body") or ""),
                            title=str(body.get("title") or ""),
                            category=str(body.get("category") or ""),
                            applies_to=str(body.get("applies_to") or "all"),
                            audience=str(body.get("audience") or "owner"),
                        )
                        self._send_json({"ok": True, "rule": _r})
                    elif _act == "update":
                        _r = app_state.rules.update(
                            int(body.get("id") or 0),
                            title=body.get("title"),
                            body=body.get("body"),
                            category=body.get("category"),
                            applies_to=body.get("applies_to"),
                            audience=body.get("audience"),
                        )
                        self._send_json({"ok": bool(_r), "rule": _r})
                    elif _act == "delete":
                        _r = app_state.rules.delete(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_r)})
                    elif _act == "suggest":
                        self._send_json({"ok": True, "category": suggest_category(str(body.get("body") or ""))})
                    else:
                        self._send_json({"ok": True, "grouped": app_state.rules.list_grouped(), "categories": RULE_CATEGORIES})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/reports/create":
                # Record 32: any logged-in user can flag a problem on a reply.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تبعت بلاغ."}, 403)
                    return
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                _rep = app_state.reports.create(
                    user_id=uid,
                    username=str(body.get("username") or uid)[:60],
                    chat_id=str(body.get("chat_id") or ""),
                    reply_excerpt=str(body.get("reply_excerpt") or ""),
                    note=str(body.get("note") or ""),
                )
                _exts = {
                    "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                    "video": {".mp4", ".webm", ".mov"},
                    "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                }
                _saved = []
                for _i, _m in enumerate(_media_in[:6]):
                    if not isinstance(_m, dict):
                        continue
                    _kind = str(_m.get("kind") or "image")
                    if _kind not in _exts:
                        continue
                    _oname = Path(str(_m.get("name") or f"file{_i}")).name
                    _ext = Path(_oname).suffix.lower()
                    if _ext not in _exts[_kind]:
                        continue
                    _b64 = str(_m.get("b64") or "")
                    if _b64.startswith("data:") and "," in _b64:
                        _b64 = _b64.split(",", 1)[1]
                    try:
                        _raw = base64.b64decode(_b64, validate=False)
                    except Exception:
                        continue
                    if not _raw or len(_raw) > 25 * 1024 * 1024:
                        continue
                    _dest = app_state.reports.report_dir(_rep["id"]) / f"{_i}{_ext}"
                    _dest.write_bytes(_raw)
                    _saved.append({"kind": _kind, "name": _dest.name, "orig_name": _oname[:80], "size": len(_raw)})
                if _saved:
                    app_state.reports.set_media(_rep["id"], _saved)
                self._send_json({"ok": True, "report": app_state.reports.get(_rep["id"])})
                return

            if path == "/api/reports/list":
                if not is_owner:
                    self._send_json({"ok": False, "error": "شكاوى المستخدمين للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "reports": app_state.reports.list_reports(limit=100)})
                return

            if path == "/api/owner/corrections":
                # Record 32: owner fixes ZimiL's mistake from anywhere — saved as a lesson.
                # Record 32b: owner may attach screenshot/photo/video showing the error.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصحيح زميل متاح للمالك فقط."}, 403)
                    return
                _corr = str(body.get("correction") or "").strip()
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                if len(_corr) < 3 and not _media_in:
                    self._send_json({"ok": False, "error": "اكتب التصحيح الأول أو ارفق صورة/فيديو الغلط."}, 400)
                    return
                _saved_names = []
                if _media_in:
                    _cdir = Path(config.BASE_DIR) / "data" / "corrections" / str(int(time.time()))
                    _cdir.mkdir(parents=True, exist_ok=True)
                    _exts = {
                        "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                        "video": {".mp4", ".webm", ".mov"},
                        "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                    }
                    for _i, _m in enumerate(_media_in[:6]):
                        if not isinstance(_m, dict):
                            continue
                        _kind = str(_m.get("kind") or "image")
                        if _kind not in _exts:
                            continue
                        _oname = Path(str(_m.get("name") or f"file{_i}")).name
                        _ext = Path(_oname).suffix.lower()
                        if _ext not in _exts[_kind]:
                            continue
                        _b64 = str(_m.get("b64") or "")
                        if _b64.startswith("data:") and "," in _b64:
                            _b64 = _b64.split(",", 1)[1]
                        try:
                            _raw = base64.b64decode(_b64, validate=False)
                        except Exception:
                            continue
                        if not _raw or len(_raw) > 25 * 1024 * 1024:
                            continue
                        _dest = _cdir / f"{_i}{_ext}"
                        _dest.write_bytes(_raw)
                        _saved_names.append(f"{_dest.name} ({_oname[:40]})")
                _fix = _corr[:2000]
                if _saved_names:
                    _fix = (_fix + "\n[مرفقات توضح الغلط محفوظة في: " + ", ".join(_saved_names) + "]").strip()
                try:
                    app_state.router.memory.save_lesson(
                        kind="correction",
                        title="تصحيح المالك على رد زميل",
                        root_cause=f"رد سابق: {str(body.get('original') or '')[:300]}",
                        fix=_fix or "انظر مرفقات الغلط المحفوظة.",
                        status="verified",
                        source_model="owner",
                        tags="owner-correction",
                    )
                    self._send_json({"ok": True, "message": "✅ اتحفظ التصحيح كدرس — زميل هيتعلم منه"})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/proposals":
                # Record 32: proposed tools with approval-gated self-install — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "اقتراحات الأدوات للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _fields = {
                            k: body.get(k)
                            for k in ("name", "title_ar", "purpose_ar", "why_ar", "strength_pct", "kind", "source_url", "install_cmd", "probe", "trust_ar")
                            if body.get(k) is not None
                        }
                        _p = app_state.tool_proposals.create(**_fields)
                        self._send_json({"ok": True, "proposal": _p})
                    elif _act == "install":
                        _prop = app_state.tool_proposals.get(int(body.get("id") or 0))
                        if not _prop:
                            self._send_json({"ok": False, "error": "الاقتراح مش موجود."}, 404)
                            return
                        _updated = install_proposal(
                            app_state.tool_proposals,
                            _prop,
                            tools_dir=Path(config.BASE_DIR) / "data" / "tools",
                        )
                        self._send_json({"ok": bool(_updated and _updated.get("status") == "installed"), "proposal": _updated})
                    else:
                        self._send_json({"ok": True, "proposals": app_state.tool_proposals.list_proposals(), "trusted_note": TRUSTED_SOURCES_NOTE})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/owner/notify":
                # Record 32b: ZiMiL's proactive pings to the owner — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تنبيهات زميل للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _n = app_state.notify.create(
                            title=str(body.get("title") or ""),
                            body=str(body.get("body") or ""),
                            kind=str(body.get("kind") or "ask"),
                            chat_id=str(body.get("chat_id") or ""),
                        )
                        self._send_json({"ok": True, "notification": _n, "pending": app_state.notify.pending_count()})
                    elif _act == "resolve":
                        _n = app_state.notify.resolve(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_n), "notification": _n, "pending": app_state.notify.pending_count()})
                    else:
                        self._send_json({"ok": True, "items": app_state.notify.list_items(limit=50), "pending": app_state.notify.pending_count()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/chat/stop":
                # Record 32c: stop the running generation in this chat (handler checkpoints it).
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _ok = app_state.request_stop(_cid)
                self._send_json({"ok": _ok, "message": "⏹ اتوقف عند أقرب نقطة آمنة واتحفظ مكان المهمة — كمّل في أي وقت" if _ok else "مفيش توليد شغال في الشات ده دلوقتي."})
                return

            if path == "/api/chat/resume":
                # Record 32c: resume a paused task from its checkpoint, folding in any new instruction.
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _cp = app_state.checkpoints.get_active(_cid)
                if not _cp:
                    self._send_json({"ok": False, "error": "مفيش مهمة واقفة في الشات ده دلوقتي."}, 404)
                    return
                _instr = str(body.get("instruction") or "").strip()
                _visible = "▶️ كمّل المهمة من مكان ما وقفت" + (f" — {_instr}" if _instr else "")
                app_state.chats.append_message("user", _visible, chat_id=_cid, user_id=uid, user_role=urole)
                _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                _win = app_state.chats.get_context_window(_max_hist, chat_id=_cid, user_id=uid, user_role=urole)
                _win = [
                    {"role": "user", "content": build_continuation_prompt(_cp, _instr or "كمّل")},
                    {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط من غير ما أعيد اللي اتعمل."},
                    *_win,
                ]
                try:
                    _repo_now, _ = app_state.chats.get_chat_repo(_cid, uid, urole)
                except Exception:
                    _repo_now = ""
                _steps_acc3: list[dict[str, Any]] = []

                def _collect3(_ev2: str, _pl2: Any) -> None:
                    if _ev2 == "step" and isinstance(_pl2, dict):
                        _steps_acc3.append(_pl2)

                _rctx = app_state.tool_context(
                    allow_write=is_owner,
                    chat_id=_cid,
                    session_repo=str(_repo_now or ""),
                    user_id=uid,
                    user_role=urole,
                    event_cb=_collect3,
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                _ev3 = app_state._begin_gen(_cid)
                try:
                    _rctx.cancel_event = _ev3
                except Exception:
                    pass
                try:
                    _res = app_state.router.generate(_win, _visible, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_cid, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(_cid)
                    self._send_json({"ok": True, "reply": _res["reply"], "meta": _meta, "active_id": _cid})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note="أوقفها المستخدم أثناء الاستئناف", status="paused")
                    _pt = "⏸️ وقفت تاني أثناء الاستئناف واتحفظ مكانها — تقدر تكملها تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note=f"انقطع الاتصال أثناء الاستئناف: {str(exc)[:140]}", status="paused")
                    _pt = "⏸️ حصل انقطاع أثناء الاستئناف فاتحفظ مكانها تاني — كمّل تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                finally:
                    app_state._end_gen(_cid, _ev3)
                return

            if path == "/api/tools/install_catalog":
                # Record 32b: install a lifecycle-catalog tool from INSIDE ZiMiL — the tap IS the approval.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت الأدوات من الكتالوج للمالك فقط."}, 403)
                    return
                try:
                    from tool_catalog import build_catalog as _bc

                    _tid = str(body.get("tool_id") or body.get("id") or "").strip()
                    _cat = _bc(app_state.registry.list_tools())
                    _entry = None
                    for _e in (_cat.get("available") or []):
                        if str(_e.get("id") or "") == _tid:
                            _entry = _e
                            break
                    if not _entry:
                        self._send_json({"ok": False, "error": "الأداة مش في قائمة المتاح للتثبيت (يمكن تكون مثبّتة خلاص)."}, 404)
                        return
                    _prop = app_state.tool_proposals.create(**catalog_install_fields(_entry))
                    _updated = install_proposal(app_state.tool_proposals, _prop, tools_dir=Path(config.BASE_DIR) / "data" / "tools")
                    self._send_json({
                        "ok": bool(_updated and _updated.get("status") == "installed"),
                        "proposal": _updated,
                        "catalog": _bc(app_state.registry.list_tools()),
                        "trusted_note": TRUSTED_SOURCES_NOTE,
                    })
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/reports/review":
                # Record 32b: ZiMiL himself reviews a user report WITH its media, then
                # presents understanding + fix options and waits for «تمام اشتغل».
                if not is_owner:
                    self._send_json({"ok": False, "error": "مراجعة الشكاوى للمالك فقط."}, 403)
                    return
                _rep = app_state.reports.get(int(body.get("id") or 0))
                if not _rep:
                    self._send_json({"ok": False, "error": "البلاغ مش موجود."}, 404)
                    return
                _rdir = app_state.reports.report_dir(int(_rep["id"]))
                _inv: list[str] = []
                _vision_parts: list[str] = []
                _mimes = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}
                for _m in (_rep.get("media") or []):
                    if not isinstance(_m, dict):
                        continue
                    _fname = Path(str(_m.get("name") or "")).name
                    _shown = str(_m.get("orig_name") or _fname or "ملف")
                    _media_path = _rdir / _fname
                    if _fname and _media_path.is_file():
                        _inv.append(f"{_m.get('kind')}: {_shown} ({_m.get('size')} بايت)")
                        _cap = 4_000_000 if str(_m.get("kind")) == "video" else 2_000_000
                        if str(_m.get("kind")) in ("image", "video") and len(_vision_parts) < 2 and _media_path.stat().st_size <= _cap:
                            try:
                                from providers_extra import analyze_media_gemini

                                _ans = analyze_media_gemini(
                                    "ده مرفق في شكوى مستخدم على رد ذكاء اصطناعي. صِف بدقة بالعربية: إيه اللي ظاهر، وفين الغلط أو المشكلة بالظبط؟",
                                    media_b64=base64.b64encode(_media_path.read_bytes()).decode("ascii"),
                                    mime_type=_mimes.get(_media_path.suffix.lower(), "image/jpeg"),
                                )
                                _txt = ""
                                if isinstance(_ans, dict):
                                    _txt = str(_ans.get("text") or _ans.get("answer") or _ans.get("reply") or "")
                                    if not _txt and _ans.get("ok") is False:
                                        _txt = ""
                                if _txt.strip():
                                    _vision_parts.append(f"[تحليل مرفق {_shown}]\n{_txt.strip()[:1500]}")
                            except Exception:
                                pass
                    else:
                        _inv.append(f"{_m.get('kind')}: {_shown} (الملف مش موجود على الجهاز)")
                _rprompt = (
                    "🚩 راجِع شكوى مستخدم على أحد ردودك — بالملفات والمرفقات — وبعدين اعرض فهمك وحلّك، واستنى «تمام اشتغل» من المالك قبل أي تعديل.\n"
                    f"المستخدم: {str(_rep.get('username') or _rep.get('user_id') or 'مستخدم')} (بلاغ رقم {_rep['id']})\n"
                    f"ملاحظة المستخدم: {str(_rep.get('note') or '—')}\n"
                    f"مقتطف الرد اللي اعترض عليه: {str(_rep.get('reply_excerpt') or '—')[:600]}\n"
                    f"المرفقات: {('; '.join(_inv) if _inv else 'مفيش مرفقات')}\n"
                    + (("\n".join(_vision_parts) + "\n") if _vision_parts else "")
                    + "راجِع كويس وقول بالترتيب: ١) فهمت إيه من الشكوى والمرفقات؟ ٢) المشكلة فين بالظبط وحصلت ليه؟ "
                    "٣) هنعدّل إيه وفين بالظبط؟ ٤) لو فيه أكتر من حل اعرضهم، واقترح من عندك الحل الأضمن والأذكى لو فيه فكرة أحسن. "
                    "٥) لو محتاجين أداة جديدة (من GitHub أو منصة موثوقة) قولّي اسمها ودرجة ثقتها وقوتها وطريقة تثبيتها — ومتثبّتش حاجة غير بعد موافقة المالك."
                )
                try:
                    _thread = "owner-private-reports"
                    _payload = app_state.chats.summary_payload(uid, urole)
                    if _thread not in {c["id"] for c in (_payload.get("chats") or [])}:
                        app_state.chats.create_chat("🚩 مراجعة الشكاوى", user_id=uid, user_role=urole, chat_id=_thread)
                    app_state.chats.append_message("user", _rprompt, chat_id=_thread, user_id=uid, user_role=urole)
                    _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                    _win = app_state.chats.get_context_window(_max_hist, chat_id=_thread, user_id=uid, user_role=urole)
                    _rctx = app_state.tool_context(
                        allow_write=True,
                        chat_id=_thread,
                        user_id=uid,
                        user_role=urole,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    _res = app_state.router.generate(_win, _rprompt, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_thread, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, "reply": _res["reply"], "chat_id": _thread})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/catalog":
                # Record 31: full tool lifecycle belongs to the owner's bridge.
                if not is_owner:
                    self._send_json({"ok": False, "error": "كتالوج الأدوات الكامل متاح للمالك فقط."}, 403)
                    return
                try:
                    from tool_catalog import build_catalog

                    self._send_json({"ok": True, "catalog": build_catalog(app_state.registry.list_tools())})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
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

            if handle_hub_post(self, app_state, path, body, uid, is_owner):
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
                # Record 32: owner-private chat («أنا وزميلي» / rules) is owner-only.
                if str(body.get("chat_id") or "").startswith("owner-") and not is_owner:
                    self._send_json({"error": "شاشة «أنا وزميلي» وقواعد المالك خاصة بالمالك فقط."}, 403)
                    return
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

                # Record 32c: paused-task continuation — a new message while a task
                # is paused folds into it: resume from the checkpoint WITH the new
                # instruction applied (stop-then-redirect flow). Generation is
                # registered so /api/chat/stop can halt it at the nearest safe point.
                _cp_base_prompt = prompt
                _cp_active = app_state.checkpoints.get_active(chat_id)
                if _cp_active and str(_cp_active.get("status") or "") == "paused":
                    _cp_base_prompt = str(_cp_active.get("prompt") or prompt)
                    window = [
                        {"role": "user", "content": build_continuation_prompt(_cp_active, prompt)},
                        {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط وهطبق تعديلك الجديد معاها من غير ما أعيد اللي اتعمل."},
                        *window,
                    ]
                _gen_ev = app_state._begin_gen(chat_id)

                if path == "/chat":
                    _steps_acc: list[dict[str, Any]] = []

                    def _collect_step(_ev: str, _pl: Any) -> None:
                        if _ev == "step" and isinstance(_pl, dict):
                            _steps_acc.append(_pl)

                    ctx = app_state.tool_context(
                        allow_write=is_owner,
                        chat_id=chat_id,
                        session_repo=session_repo,
                        user_id=uid,
                        user_role=urole,
                        event_cb=_collect_step,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    try:
                        ctx.cancel_event = _gen_ev
                    except Exception:
                        pass
                    try:
                        res = app_state.router.generate(window, prompt, ctx)
                        meta = _meta_from_result(res)
                        app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                        app_state.checkpoints.clear(chat_id)
                        updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                        self._send_json(
                            {
                                "reply": res["reply"],
                                "meta": meta,
                                "active_id": chat_id,
                                "github_repo": updated_repo,
                            }
                        )
                    except GenerationStopped:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note="أوقفها المستخدم", status="paused")
                        _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    except Exception as exc:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                        _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    finally:
                        app_state._end_gen(chat_id, _gen_ev)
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
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                try:
                    ctx.cancel_event = _gen_ev
                except Exception:
                    pass
                _steps_acc2: list[dict[str, Any]] = []

                def _emit2(event: str, payload: dict[str, Any]) -> bool:
                    if event == "step" and isinstance(payload, dict):
                        _steps_acc2.append(payload)
                    return _emit(event, payload)

                try:
                    _emit("status", {"message": "جاري التحليل والتنفيذ..."})
                    res = app_state.router.generate(window, prompt, ctx, event_cb=_emit2)
                    meta = _meta_from_result(res)
                    # Record 32c: persist the finished reply BEFORE streaming chunks,
                    # so a net cut mid-stream can never lose a completed answer.
                    app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(chat_id)
                    updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                    if res.get("thinking"):
                        _emit("thinking", {"text": res["thinking"]})
                    for piece in app_state.router.stream_chunks(res):
                        if not _emit("delta", {"text": piece}):
                            break
                    _emit("done", {"reply": res["reply"], "meta": meta, "active_id": chat_id, "github_repo": updated_repo})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note="أوقفها المستخدم", status="paused")
                    _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                    _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                finally:
                    app_state._end_gen(chat_id, _gen_ev)
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_POST(self) -> None:
            path, query = self._parsed_url()
            if self._cross_origin_blocked():
                return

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
                # Public sandboxed Telegram Bot webhook (text + FREE voice note transcription, read-only, zero tools)
                import os as _os
                from telegram_bot import (
                    extract_telegram_input,
                    get_chat_prefs,
                    handle_bot_command,
                    send_telegram_reply,
                    send_telegram_voice_bytes,
                )
                from provider_health import record_provider_call
                expected_sec = (_os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
                got_sec = str(self.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()
                _wg_ok, _wg_err = _telegram_webhook_gate(expected_sec, got_sec, str(self.client_address[0] or ""))
                if not _wg_ok:
                    self._send_json({"ok": False, "error": _wg_err}, 403)
                    return
                msg_obj = body.get("message") or body.get("edited_message") or {}
                tok_tg = (_os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
                parsed_tg = extract_telegram_input(msg_obj, tok_tg)
                if not parsed_tg.get("ok"):
                    chat_err = str(parsed_tg.get("chat_id") or "")
                    err_reply = str(parsed_tg.get("error_reply") or "")
                    if tok_tg and chat_err and err_reply:
                        send_telegram_reply(tok_tg, chat_err, err_reply)
                    self._send_json({"ok": True, "ignored": bool(parsed_tg.get("ignored")), "input_type": parsed_tg.get("input_type", "unknown")})
                    return
                txt_tg = str(parsed_tg["text"])
                chat_id_tg = str(parsed_tg["chat_id"])
                # Record 18 (the owner): voice-dictated lent-phone mode — a voice
                # note from ANYWHERE («تلفوني هيكون مع صاحبي، خليه يقدر
                # يستخدم كذا وكذا بس») wakes ZiMiL for THIS intent, but runs
                # ONLY after the speaker is proven the owner by voiceprint
                # (when enrolled); typed text keeps the owner-chat rule. A
                # proven stranger is refused out loud, never executed.
                if parsed_tg.get("input_type") == "voice":
                    from unified_commands import detect_guest_dictation as _detect_gdict
                    from unified_commands import detect_guest_mode_phrase as _detect_gphrase

                    if _detect_gdict(txt_tg) or _detect_gphrase(txt_tg):
                        from privacy_shield import is_owner_telegram as _is_owner_tg_early

                        _v_dec, _v_score = _verify_owner_voice_b64(
                            app_state, self._canonical_owner_id(), str(parsed_tg.get("audio_b64") or "")
                        )
                        _owner_chat_early = _is_owner_tg_early(chat_id_tg)
                        if _v_dec == "not_owner":
                            _refuse = "⛔ الصوت ده مش صوت المالك — ما نفّذتش وضع الضيف. لو أنت المالك: سجّل بصمة صوتك من ZiMiL (بصمة الوجه + الصوت) أو ابعت الأمر كتابةً من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "refused", "reply": _refuse})
                            return
                        if _v_dec == "unavailable" and not _owner_chat_early:
                            _refuse2 = "⛔ ما قدرتش أتأكد إن الصوت صوت المالك (بصمة الصوت لسه مش مفعّلة أو الصوت قصير/مش مفهوم) — فعّل «بصمة الوجه + الصوت» في ZiMiL الأول وبعدين ابعت تاني، أو اكتب الأمر من شات المالك."
                            send_telegram_reply(tok_tg, chat_id_tg, _refuse2)
                            self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": "unverified", "reply": _refuse2})
                            return
                        from unified_commands import handle_unified_command as _huc_guest

                        _gres = _huc_guest(
                            txt_tg,
                            db_path=app_state.memory.db_path,
                            channel="telegram",
                            user_id=chat_id_tg,
                            is_owner=(_v_dec == "owner") or _owner_chat_early,
                            voice_verified=True if _v_dec == "owner" else None,
                        )
                        _greply = str((_gres or {}).get("reply") or "تم.")
                        if _v_dec == "owner":
                            _greply = "🎙️ تم التحقق بالصوت: الصوت صوت المالك ✅\n" + _greply
                        elif _v_dec == "unavailable":
                            _greply = "⚠️ ملحوظة: بصمة الصوت لسه مش مفعّلة على السيرفر — نفّذت بناءً على شات المالك. فعّل بصمة صوتك في ZiMiL لتأكيد إضافي بالصوت قبل أي تنفيذ عن بُعد.\n" + _greply
                        send_telegram_reply(tok_tg, chat_id_tg, _greply)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "guest_voice": _v_dec, "reply": _greply})
                        return
                cmd_res = handle_bot_command(txt_tg, chat_id_tg, app_state.memory.db_path)
                if cmd_res is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, cmd_res["reply"])
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": "command",
                        "command": cmd_res["command"],
                        "reply": cmd_res["reply"],
                    })
                    return
                # the owner directive (bridge record 9): wake gating applies to VOICE ONLY —
                # any text is answered freely; a voice note wakes ZiMiL ONLY on the
                # 2 strict phrases («رد يا زميل» / «بقول لك يا زميل»), otherwise silent.
                if parsed_tg.get("input_type") == "voice":
                    from wake_intent import evaluate_wake_intent
                    wv_tg = evaluate_wake_intent(txt_tg)
                    if not wv_tg.get("should_reply"):
                        self._send_json({"ok": True, "ignored": True, "input_type": "voice", "wake": "silenced"})
                        return
                    if wv_tg.get("mode") == "ack":
                        ack_tg = str(wv_tg.get("ack_reply") or "سامعك، أمرك.")
                        send_telegram_reply(tok_tg, chat_id_tg, ack_tg)
                        self._send_json({"ok": True, "chat_id": chat_id_tg, "input_type": "voice", "reply": ack_tg, "wake": "ack"})
                        return
                    txt_tg = str(wv_tg.get("command_tail") or txt_tg)[:600]
                from privacy_shield import enforce_public_privacy, guard_identity_reply, is_owner_telegram
                from greeting_engine import format_turn_reply
                from quota_guard import record_and_check_quota
                from conversation_memory import (
                    consume_pending_confirmation,
                    get_history,
                    maybe_set_pending_action,
                    save_turn,
                )
                tg_is_owner = is_owner_telegram(chat_id_tg)
                # Passive voice learning (the owner record 15): the owner's own voice
                # notes quietly teach the voiceprint degree-by-degree from real
                # conversation — long before the voice lock becomes a primary factor.
                if tg_is_owner and parsed_tg.get("input_type") == "voice" and parsed_tg.get("audio_b64"):
                    try:
                        from telegram_bot import convert_audio_to_wav16
                        from voice_guard import classify_voice_state

                        _raw = base64.b64decode(str(parsed_tg["audio_b64"]))
                        _wav = convert_audio_to_wav16(_raw, ".ogg")
                        if _wav:
                            _feats = extract_wav_features(_wav)
                            if float(_feats.get("duration_s") or 0.0) >= 1.2:
                                _mood = str((classify_voice_state(_feats) or {}).get("state") or "normal")
                                if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                                    _mood = "normal"
                                app_state.voice.enroll(
                                    _feats, mood=_mood, label="محادثة صوتية",
                                    owner_id=self._canonical_owner_id(),
                                )
                    except Exception:
                        pass
                # Handle yes/start/cancel confirmations against the previous turn (e.g. "افتح كاميرا" -> "ابدا")
                conf_tg = consume_pending_confirmation(app_state.memory.db_path, chat_id_tg, txt_tg)
                if conf_tg is not None:
                    rep_cf = enforce_public_privacy(conf_tg["reply"], is_owner=tg_is_owner)
                    save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                    save_turn(app_state.memory.db_path, chat_id_tg, "assistant", rep_cf)
                    send_telegram_reply(tok_tg, chat_id_tg, rep_cf)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": rep_cf,
                        "source": "pending-confirm",
                    })
                    return
                guarded_tg = guard_identity_reply(txt_tg, chat_id_tg, app_state.memory.db_path, is_owner=tg_is_owner)
                if guarded_tg is not None:
                    send_telegram_reply(tok_tg, chat_id_tg, guarded_tg)
                    self._send_json({
                        "ok": True,
                        "chat_id": chat_id_tg,
                        "input_type": parsed_tg.get("input_type", "text"),
                        "reply": guarded_tg,
                        "source": "privacy-shield",
                    })
                    return
                now_ts = time.time()
                bkey = f"tg:{chat_id_tg}"
                with _GUEST_RATE_LOCK:
                    bucket = [t for t in _GUEST_RATE_BUCKETS.get(bkey, []) if now_ts - t < 60.0]
                    if len(bucket) >= 12:
                        self._send_json({"ok": True, "rate_limited": True})
                        return
                    bucket.append(now_ts)
                    _GUEST_RATE_BUCKETS[bkey] = bucket
                q_info = record_and_check_quota(app_state.memory.db_path, bkey, "messages")
                turn_idx = max(0, q_info["used"] - 1)
                t0_tg = time.time()
                tg_ctx = ToolContext(
                    source="web" if tg_is_owner else "guest",
                    allow_write=False,
                    memory_api=app_state.memory if tg_is_owner else None,
                    chats_api=None,
                    session_repo="",
                    user_id="owner" if tg_is_owner else bkey,
                    user_role="owner" if tg_is_owner else "user",
                    assistant_name=app_state.auth.assistant_name("owner") if tg_is_owner else "",
                )
                tg_msgs = get_history(app_state.memory.db_path, chat_id_tg, limit=8) + [{"role": "user", "content": txt_tg}]
                res_tg = app_state.router.generate(tg_msgs, txt_tg, tg_ctx, allow_cache=True)
                ms_tg = int((time.time() - t0_tg) * 1000)
                src_tg = str(res_tg.get("source") or res_tg.get("model") or "local").split(":")[0]
                record_provider_call(app_state.memory.db_path, src_tg, ok=True, latency_ms=ms_tg)
                reply_tg = format_turn_reply(txt_tg, str(res_tg.get("reply") or ""), turn_index=turn_idx, seed=bkey)
                reply_tg = enforce_public_privacy(reply_tg, is_owner=tg_is_owner)[:3800]
                save_turn(app_state.memory.db_path, chat_id_tg, "user", txt_tg)
                save_turn(app_state.memory.db_path, chat_id_tg, "assistant", reply_tg)
                maybe_set_pending_action(app_state.memory.db_path, chat_id_tg, txt_tg, reply_tg)
                if q_info["warning"]:
                    reply_tg = (reply_tg + "\n\n" + q_info["warning"])[:3800]
                if parsed_tg.get("input_type") == "voice":
                    reply_tg = f"🎙️ سمعتك: «{txt_tg[:140]}»\n\n{reply_tg}"[:3800]
                try:
                    from offline_vault import record_vault_entry
                    record_vault_entry("telegram_" + parsed_tg.get("input_type", "text"), txt_tg, reply_tg, source=src_tg, vault_path=app_state.memory.db_path.parent / "learning_vault.jsonl")
                except Exception:
                    pass
                prefs_tg = get_chat_prefs(app_state.memory.db_path, chat_id_tg)
                sent_voice_tg = False
                if tg_is_owner and prefs_tg["voice_reply"] and reply_tg and len(reply_tg) <= 600:
                    try:
                        cfg_tts = app_state.runtime_cfg.get()
                        audio_tg, mime_tg, _meta_tg = synthesize_tts_gemini(
                            text=reply_tg,
                            model_id=str(cfg_tts.get("tts_model") or "").strip() or None,
                            voice=str(cfg_tts.get("tts_voice") or "").strip() or None,
                            style_key=str(cfg_tts.get("tts_style") or "msa_modern").strip(),
                        )
                        if audio_tg:
                            sent_voice_tg = send_telegram_voice_bytes(
                                tok_tg, chat_id_tg, audio_tg,
                                filename="zimil_reply.wav", mime_type=mime_tg,
                            )
                    except Exception:
                        sent_voice_tg = False
                if not sent_voice_tg:
                    send_telegram_reply(tok_tg, chat_id_tg, reply_tg)
                self._send_json({
                    "ok": True,
                    "chat_id": chat_id_tg,
                    "input_type": parsed_tg.get("input_type", "text"),
                    "stt": parsed_tg.get("stt", "none"),
                    "voice_reply_pref": prefs_tg["voice_reply"],
                    "voice_sent": sent_voice_tg,
                    "reply": reply_tg,
                    "source": str(res_tg.get("source") or res_tg.get("model") or "local"),
                })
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
                client_ip = self._trusted_client_ip() or "anon"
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
                from privacy_shield import enforce_public_privacy, guard_identity_reply
                from greeting_engine import format_turn_reply
                from quota_guard import record_and_check_quota
                guarded_g = guard_identity_reply(msg, client_ip, app_state.memory.db_path, is_owner=False)
                if guarded_g is not None:
                    self._send_json({"ok": True, "reply": guarded_g, "source": "privacy-shield", "latency_ms": 0})
                    return
                qg = record_and_check_quota(app_state.memory.db_path, f"guest:{client_ip}", "messages")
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
                g_reply = format_turn_reply(msg, str(res_g.get("reply") or ""), turn_index=max(0, qg["used"] - 1), seed=client_ip)
                g_reply = enforce_public_privacy(g_reply, is_owner=False)
                if qg["warning"]:
                    g_reply += "\n\n" + qg["warning"]
                self._send_json({
                    "ok": True,
                    "reply": g_reply,
                    "source": str(res_g.get("source") or res_g.get("model") or "guest"),
                    "latency_ms": int(res_g.get("latency_ms") or 0),
                })
                return

            if path == "/api/auth/register":
                # Record 18 (the owner): the user registers HIMSELF with his own
                # email + password — the owner no longer creates accounts
                # one by one. When SMTP is configured on the server, the
                # inbox must be proven with the emailed code before any
                # session exists (Record 31: also without SMTP — the account
                # stays pending, no session, until SMTP is set + verified).
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لسه مفيش حساب مالك على السيرفر — الإعداد الأول من جهاز السيرفر."}, 409)
                    return
                if body.get("accept_terms") is not True:
                    self._send_json({"ok": False, "error": "لازم توافق على شروط الاستخدام علشان تكمل التسجيل."}, 400)
                    return
                try:
                    _reg_user = app_state.auth.create_self_user(
                        str(body.get("email") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if _smtp_configured():
                    _mail_sent = False
                    try:
                        _reg_code = app_state.auth.issue_email_code(_reg_user["email"], "register")
                        _mail_sent = _zimil_send_smtp_email(
                            _reg_user["email"],
                            "ZiMiL — كود تأكيد حسابك",
                            f"كود تأكيد حسابك في ZiMiL هو: {_reg_code}\n"
                            "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                        )
                    except ValueError:
                        _mail_sent = False
                    if not _mail_sent:
                        # Record 31 (the owner): never silently strand the user at a
                        # code prompt for a code that never arrived. The
                        # account stays pending-unverified; resend works once
                        # SMTP is fixed via `dooz key`.
                        self._send_json({"ok": False, "error": "الحساب اتعمل لكن تعذّر إرسال كود التأكيد إلى إيميلك — تأكد من ضبط SMTP على السيرفر بأمر (dooz key) في Termux ثم اطلب كوداً جديداً من زر «إعادة إرسال الكود». لن يتم أي تسجيل دخول قبل تأكيد الإيميل بالكود.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                        return
                    self._send_json({"ok": True, "needs_verification": True, "email": _reg_user["email"], "mail_sent": _mail_sent, "message": "📧 الحساب اتعمل — اكتب كود التأكيد اللي وصلّك على إيميلك (صالح 10 دقائق)."})
                    return
                # Record 31 (the owner): NO silent unconfirmed accounts. Without
                # SMTP no code can arrive, so the account stays pending and
                # NO session is issued — it activates once SMTP is set via
                # `dooz key` and the emailed code is verified (resend works
                # then). Login is gated for unverified emails in auth.py.
                self._send_json({"ok": False, "error": "الحساب اتعمل لكن سيرفر الإيميل (SMTP) مش مضبوط على السيرفر بعد، فمفيش كود تأكيد هيوصلك دلوقتي. من فضلك كلّم الإدارة تضبط SMTP بأمر (dooz key) في Termux، وبعدين اطلب كود جديد من زر «ابعت تاني» — الحساب هيتفعّل فوراً أول ما تكتب الكود. لن يتم أي تسجيل دخول قبل تأكيد الإيميل.", "mail_sent": False, "email": _reg_user["email"]}, 503)
                return

            if path == "/api/auth/verify-email":
                _ver_email = str(body.get("email") or "")
                if app_state.auth.verify_email_code(_ver_email, str(body.get("code") or ""), "register"):
                    _ver_user = app_state.auth.confirm_user_email(_ver_email)
                    if not _ver_user:
                        self._send_json({"ok": False, "error": "الحساب مش موجود."}, 404)
                        return
                    _ver_token = app_state.auth.create_session_for_user(_ver_user["id"])
                    self._send_json(
                        {"ok": True, "user": {"id": _ver_user["id"], "username": _ver_user["username"], "display_name": _ver_user["display_name"], "role": _ver_user["role"], "email": _ver_user["email"], "email_verified": True}, "message": "✅ إيميلك اتأكد — أهلاً بيك في ZiMiL."},
                        extra_cookies=[self._session_cookie_header(_ver_token)],
                    )
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو انتهى (10 دقائق/3 محاولات) — اطلب كود جديد."}, 400)
                return

            if path in ("/api/auth/resend-code", "/api/auth/password-reset"):
                # Record 18: code delivery for register/reset — always a
                # generic {"ok": true} so nobody can probe which emails exist.
                _rc_purpose = "reset" if path == "/api/auth/password-reset" else "register"
                _rc_email = str(body.get("email") or "")
                if _rc_purpose == "reset":
                    _rc_user = app_state.auth.user_by_email(_rc_email)
                    _rc_role = ""
                    if _rc_user:
                        try:
                            _rc_role = str(_rc_user.get("role") or "")  # type: ignore[attr-defined]
                        except Exception:
                            try:
                                _rc_role = str(_rc_user["role"] or "")  # type: ignore[index]
                            except Exception:
                                _rc_role = ""
                    if _rc_role == "owner" and _rc_email.strip().lower() != _owner_reset_email():
                        self._send_json({"ok": False, "error": "استرداد كلمة مرور حساب المالك يتم فقط عبر إيميل المالك المعتمد المعرّف على السيرفر."}, 403)
                        return
                if not _smtp_configured():
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password)."}, 503)
                    return
                if app_state.auth.user_by_email(_rc_email):
                    try:
                        _rc_code = app_state.auth.issue_email_code(_rc_email, _rc_purpose)
                        if _rc_purpose == "reset":
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود استرداد كلمة المرور",
                                f"كود استرداد كلمة مرور حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش الاسترداد، تجاهل الرسالة وغيّر كلمة مرور بريدك لو حد غيرك طلبه.",
                            )
                        else:
                            _zimil_send_smtp_email(
                                _rc_email.strip().lower(),
                                "ZiMiL — كود تأكيد حسابك",
                                f"كود تأكيد حسابك في ZiMiL هو: {_rc_code}\n"
                                "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتش إنشاء الحساب، تجاهل الرسالة.",
                            )
                    except ValueError:
                        pass  # resend cooldown — stay generic
                    except Exception:
                        pass
                self._send_json({"ok": True})
                return

            if path == "/api/auth/password-reset/confirm":
                _rp_email = str(body.get("email") or "")
                try:
                    _rp_ok = app_state.auth.reset_user_password_by_code(
                        _rp_email, str(body.get("code") or ""), str(body.get("password") or "")
                    )
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                if not _rp_ok:
                    self._send_json({"ok": False, "error": "الكود غلط أو انتهى — اطلب كود استرداد جديد."}, 400)
                    return
                _rp_user = app_state.auth.user_by_email(_rp_email)
                _rp_payload = {"ok": True, "message": "✅ كلمة المرور اتغيّرت — أهلاً بيك من جديد."}
                if _rp_user:
                    _rp_token = app_state.auth.create_session_for_user(_rp_user["id"])
                    self._send_json(_rp_payload, extra_cookies=[self._session_cookie_header(_rp_token)])
                    return
                self._send_json(_rp_payload)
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
                    token = app_state.auth.create_session_for_user(owner["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                    app_state.auth.bind_owner_device(self._owner_device_fp())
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
                import auth as _auth_mod
                _client_ip = str(self.client_address[0] or "unknown")
                if body.get("username") or body.get("password"):
                    _uname_key = "user:" + str(body.get("username") or "").strip().lower()
                    _ip_key = "ipuser:" + _client_ip
                    if app_state.auth.login_locked(_uname_key) or app_state.auth.login_locked(_ip_key, max_failures=15):
                        self._send_json(
                            {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                            429,
                        )
                        return
                    try:
                        res = app_state.auth.authenticate(
                            str(body.get("username") or ""),
                            str(body.get("password") or ""),
                        )
                    except ValueError:
                        # Record 31: correct password but the inbox was never
                        # verified — guide to code confirmation, no lockout hit.
                        self._send_json({"ok": False, "needs_verification": True, "email": str(body.get("username") or "").strip().lower(), "error": "الحساب لسه مش متفعل — أكّد إيميلك بكود التأكيد الأول (خانة «إنشاء حساب جديد» ← اكتب الكود)، أو اطلب كود جديد من «ابعت تاني» بعد ضبط SMTP."})
                        return
                    if not res:
                        app_state.auth.record_login_failure(_uname_key)
                        app_state.auth.record_login_failure(_ip_key)
                        self._send_json({"ok": False, "error": "بيانات الدخول غير صحيحة."}, 401)
                        return
                    app_state.auth.record_login_success(_uname_key)
                    app_state.auth.record_login_success(_ip_key)
                    token, user = res
                    if user.get("role") == "user" and not user.get("email_verified") and _smtp_configured():
                        # Record 18: account created by email but not yet proven
                        # — no session until the emailed code is confirmed.
                        self._send_json({"ok": False, "needs_verification": True, "email": user.get("email") or "", "error": "أكّد إيميلك بالكود اللي وصلّك على بريدك الأول (خانة «حساب جديد بالإيميل» ← تأكيد الكود)، أو اطلب كود جديد."})
                        return
                    if user.get("role") == "owner":
                        app_state.auth.bind_owner_device(self._owner_device_fp())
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
                _token_key = "ip:" + _client_ip
                if app_state.auth.login_locked(_token_key):
                    self._send_json(
                        {"ok": False, "error": "تم إيقاف تسجيل الدخول مؤقتاً بعد محاولات فاشلة متتالية — حاول بعد دقائق قليلة."},
                        429,
                    )
                    return
                provided = str(body.get("token") or "").strip()
                if not provided or not hmac.compare_digest(provided, required):
                    app_state.auth.record_login_failure(_token_key)
                    self._send_json({"ok": False, "error": "رمز الدخول غير صحيح."}, 401)
                    return
                app_state.auth.record_login_success(_token_key)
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
                        "dooz_token=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                        + ("; Secure" if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else ""),
                    ],
                )
                return

            if path == "/api/auth/owner/phrase":
                # Owner recognition from a NEW device via the small secret phrase (the owner directive).
                import auth as _auth_mod
                if not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد."}, 409)
                    return
                if not app_state.auth.has_owner_passphrase():
                    self._send_json(
                        {"ok": False, "error": "لم يتم تعيين كلمة التعرف بعد — سجّل دخولك الأول من جهازك ثم اعمل «تعيين كلمة التعرف»."},
                        409,
                    )
                    return
                _pk = "phrase:owner"
                if app_state.auth.login_locked(_pk):
                    self._send_json({"ok": False, "error": "تم إيقاف التعرف مؤقتاً بعد محاولات فاشلة — حاول بعد دقائق قليلة."}, 429)
                    return
                if not app_state.auth.verify_owner_passphrase(str(body.get("phrase") or "")):
                    app_state.auth.record_login_failure(_pk)
                    self._send_json({"ok": False, "error": "كلمة التعرف غير صحيحة."}, 401)
                    return
                app_state.auth.record_login_success(_pk)
                owner_row = app_state.auth.get_owner()
                if not owner_row:
                    self._send_json({"ok": False, "error": "حساب المالك غير موجود."}, 409)
                    return
                # Camera-first (the owner): once the owner's face is enrolled, the phrase
                # alone no longer opens owner mode — a live camera-marked challenge is required.
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(str(owner_row["id"]), _bio_tok, "owner_on")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                self._consume_biometric(_bio_tok)
                token = app_state.auth.create_session_for_user(owner_row["id"], ttl_seconds=OWNER_SESSION_TTL_SECONDS)
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._send_json(
                    {"ok": True, "is_owner": True, "user": owner_row},
                    extra_cookies=[self._session_cookie_header(token)],
                )
                return

            # ---- Owner biometrics: camera-first challenges + voice training (server-only data) ----
            if path == "/api/auth/biometric/challenge":
                _action = str(body.get("action") or "owner_on")
                if _action not in _BIO_VALID_ACTIONS:
                    self._send_json({"ok": False, "error": "إجراء غير معروف للتأكيد البيومتري."}, 400)
                    return
                if app_state.auth.has_owner():
                    _oid = self._canonical_owner_id()
                else:
                    _a0 = self._resolve_actor()
                    if not (_a0.get("is_owner") and _a0.get("auth_mode") == "local_open"):
                        self._send_json({"ok": False, "error": "لا يوجد حساب مالك بعد — فعّل حساب المالك أولاً من الجهاز المحلي."}, 409)
                        return
                    _oid = "owner"
                _wait = app_state.auth.bio_cooldown_until(self._bio_cooldown_key()) - time.time()
                if _wait > 0:
                    self._send_json({"ok": False, "error": f"⛔ استنى {int(_wait) + 1} ثانية وبعدين جرّب تاني.", "locked": True}, 429)
                    return
                _chal = app_state.face.create_challenge(_oid, _action, channel="web")
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    "ok": True,
                    "token": _chal["token"],
                    "action": _action,
                    "expires_in": _chal["expires_in"],
                    "face_enrolled": _face_needed,
                    "voice_needed": _voice_needed,
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/face/enroll":
                _a0 = self._resolve_actor()
                if not _a0.get("authenticated") or not _a0.get("is_owner"):
                    self._send_json({"ok": False, "error": "تسجيل بصمة الوجه متاح للمالك بعد تسجيل الدخول فقط."}, 403)
                    return
                _oid = self._canonical_owner_id(_a0.get("user_id") or "")
                try:
                    _rec = app_state.face.enroll_face(_oid, body.get("frames") or [], str(body.get("label") or ""), embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_rec, "face_enrolled": True})
                return

            if path == "/api/auth/biometric/face/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                try:
                    _vres = app_state.face.verify_face(_oid, body.get("frames") or [], embedding=body.get("embedding"))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                _attempts_left = _BIO_MAX_FAILURES
                _locked = False
                if _vres.get("matched"):
                    app_state.face.mark_face(_tok, float(_vres.get("score") or 0.0))
                elif _vres.get("enrolled"):
                    _fails = app_state.face.bump_failure(_tok, "face")
                    _attempts_left = max(0, _BIO_MAX_FAILURES - _fails)
                    _locked = _fails >= _BIO_MAX_FAILURES
                    if _locked:
                        app_state.face.consume(_tok)
                        app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                _face_needed, _voice_needed, _vstatus = self._biometric_requirements(_oid)
                self._send_json({
                    **_vres,
                    "face_ok": bool(_vres.get("matched")),
                    "attempts_left": _attempts_left,
                    "locked": _locked,
                    "lock_message": "⛔ محاولات غلط كتير — اتقفل التحدي ده، ابدأ من جديد." if _locked else None,
                    "action": _chal.get("action"),
                    "voice_needed": _voice_needed,
                    "voice_ready": bool(_vstatus.get("ready")),
                    "voice_training": _vstatus,
                })
                return

            if path == "/api/auth/biometric/voice/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "تحدي التأكيد خلص أو غلط — ابدأ التأكيد من جديد (3 دقائق).", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.has_face(_oid) and not _chal.get("face_ok"):
                    self._send_json({"ok": False, "error": "📷 أكّد بالكاميرا أولاً — وبعدها نحفظ صوتك.", "camera_required": True}, 403)
                    return
                try:
                    _feats = body.get("features")
                    if not _feats and body.get("wav_b64"):
                        _feats = extract_wav_features(base64.b64decode(str(body["wav_b64"]), validate=True))
                    if not isinstance(_feats, dict):
                        self._send_json({"ok": False, "error": "أرسل wav_b64 (مقطع صوتي قصير)."}, 400)
                        return
                    _vset = app_state.voice.get_settings(_oid)
                    _vbefore = app_state.voice.training_status(_oid)
                    if _vbefore.get("ready") and _vset.get("lock_enabled"):
                        _vr = app_state.voice.verify(_feats, owner_id=_oid)
                        # the owner record 16: once the FACE has passed live, the gate
                        # stays with him on voice (noise/other voices around him):
                        # he gets more voice retries to bring the mic closer and
                        # re-speak — the challenge TTL still bounds brute force.
                        _voice_cap = 6 if _chal.get("face_ok") else _BIO_MAX_FAILURES
                        _attempts_left = _voice_cap
                        _locked = False
                        if _vr.get("speaker_is_owner"):
                            app_state.face.mark_voice(_tok, float(_vr.get("score") or 0.0))
                        else:
                            _fails = app_state.face.bump_failure(_tok, "voice")
                            _attempts_left = max(0, _voice_cap - _fails)
                            _locked = _fails >= _voice_cap
                            if _locked:
                                app_state.face.consume(_tok)
                                app_state.auth.set_bio_cooldown(self._bio_cooldown_key(), 60)
                        self._send_json({
                            "ok": True, "mode": "verify", **_vr,
                            "face_ok": bool(_chal.get("face_ok")),
                            "voice_ok": bool(_vr.get("speaker_is_owner")),
                            "attempts_left": _attempts_left,
                            "locked": _locked,
                            "lock_message": "⛔ جرّبت كتير والصوت لسه مش متأكد — اتقفل التحدي ده، ابدأ من جديد (في مكان أهدى أو المايك أقرب)." if _locked else None,
                            "voice_training": _vbefore,
                        })
                        return
                    if float(_feats.get("duration_s") or 0.0) < 1.2:
                        self._send_json({"ok": False, "error": "المقطع قصير زيادة — اتكلم ثانيتين على الأقل عشان بصمة صوتك تتقاس صح."}, 400)
                        return
                    _mood = str(body.get("mood") or "")
                    if _mood not in ("normal", "tired", "happy", "calm", "loud"):
                        _mood = (_vbefore.get("missing_moods") or ["normal"])[0]
                    _rec = app_state.voice.enroll(_feats, mood=_mood, owner_id=_oid)
                    _vafter = app_state.voice.training_status(_oid)
                    self._send_json({
                        "ok": True, "mode": "enroll", "item": _rec,
                        "face_ok": bool(_chal.get("face_ok")),
                        "voice_ok": bool(_chal.get("voice_ok")),
                        "voice_training": _vafter,
                        "message": _vafter.get("message"),
                    })
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/auth/biometric/email/start":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول (وضع المالك ← نسيت كل حاجة) وبعدين اطلب كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _stored_email = app_state.auth.recovery_email()
                if not _stored_email:
                    self._send_json({"ok": False, "error": "لسه مفيش إيميل استرداد محفوظ — احفظه من الإعدادات: «بصمة الوجه + الصوت» وبكلمة مرورك.", "camera_required": True}, 409)
                    return
                import os as _os

                _smtp_user = (_os.environ.get("DOOZ_SMTP_USER") or "").strip()
                _smtp_pass = (_os.environ.get("DOOZ_SMTP_PASS") or "").strip()
                if not _smtp_user or not _smtp_pass:
                    self._send_json({"ok": False, "error": "سيرفر الإيميل (SMTP) مش مهيأ على السيرفر — ضيف DOOZ_SMTP_USER وDOOZ_SMTP_PASS بـ dooz key (للجيميل: App Password).", "camera_required": True}, 503)
                    return
                if time.time() - app_state.face.last_email_code_at(_oid) < 60:
                    self._send_json({"ok": False, "error": "استنى دقيقة قبل طلب كود جديد."}, 429)
                    return
                _code = app_state.face.create_email_code(_oid, _stored_email)
                def _deliver_recovery() -> None:
                    _zimil_send_smtp_email(
                        _stored_email,
                        "ZiMiL — كود إعادة تعيين حساب المالك",
                        f"كود إعادة تعيين حساب المالك في ZiMiL هو: {_code}\n"
                        "الكود صالح 10 دقائق واستخدام واحد فقط. لو ما طلبتوش، تجاهل الرسالة (وغيّر كلمة مرور جيميلك لو حد غيرك طلبه).",
                    )

                threading.Thread(target=_deliver_recovery, daemon=True).start()
                _mail_masked = (_stored_email[0] + "***@" + _stored_email.split("@", 1)[-1]) if "@" in _stored_email else "إيميلك"
                self._send_json({"ok": True, "message": f"📧 الكود اتبعت على {_mail_masked} — صالح 10 دقائق."})
                return

            if path == "/api/auth/biometric/email/verify":
                _tok = str(body.get("token") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed") or str(_chal.get("action")) != "owner_reset":
                    self._send_json({"ok": False, "error": "ابدأ إعادة التعيين الأول وبعدين أكّد كود الإيميل."}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                if app_state.face.verify_email_code(_oid, str(body.get("code") or "")):
                    app_state.face.mark_email(_tok)
                    self._send_json({"ok": True, "email_ok": True, "message": "✅ الإيميل اتأكد — دوس «إعادة تعيين» وهيتنفّذ."})
                    return
                self._send_json({"ok": False, "error": "الكود غلط أو خلص — اكتب أحدث كود من إيميلك (3 محاولات كحد أقصى وبعدها الكود بيتلغي)."})
                return

            if path == "/api/auth/owner/reset":
                _tok = str(body.get("token") or body.get("code") or "")
                _chal = app_state.face.get_challenge(_tok)
                if not _chal or _chal.get("expired") or _chal.get("consumed"):
                    self._send_json({"ok": False, "error": "التحدي خلص أو غلط — ابدأ من تيليجرام بـ /ownerreset تاني.", "camera_required": True}, 403)
                    return
                _oid = str(_chal.get("owner_id") or "owner")
                _face_needed, _voice_needed, _vst = self._biometric_requirements(_oid)
                _ok_bio, _err_bio = self._check_biometric_token(_oid, _tok, "owner_reset")
                _telegram_bootstrap = (not _face_needed) and str(_chal.get("channel")) == "telegram"
                if not _ok_bio or (not _face_needed and not _chal.get("email_ok") and not _telegram_bootstrap):
                    # Channels that may wipe the account: face+voice challenge,
                    # a verified recovery-email code, or (pre-enrollment only) a
                    # code issued inside the OWNER's Telegram chat. Never an
                    # anonymous web hit.
                    self._send_json({
                        "ok": False,
                        "error": _err_bio or "لإعادة التعيين: أكّد بالكاميرا (+الصوت) أو بكود إيميل الاسترداد — أو ابدأ من تيليجرام بـ /ownerreset confirm.",
                        "camera_required": True,
                    }, 403)
                    return
                _res = app_state.auth.reset_owner_account()
                if not _res.get("ok"):
                    self._send_json({"ok": False, "error": str(_res.get("error") or "تعذر المسح.")}, 409)
                    return
                self._send_json({"ok": True, "message": "✅ تم مسح حساب المالك وكل بصماته من السيرفر. أنشئ حساباً جديداً من تيليجرام بـ /ownercreate أو من الجهاز المحلي."})
                return

            actor = self._resolve_actor()
            if not actor["authenticated"]:
                self._send_json({"error": "مطلوب تسجيل الدخول أولاً.", "auth_mode": actor["auth_mode"], "device_challenge": bool(actor.get("device_challenge"))}, 401)
                return

            uid, urole, is_owner = actor["user_id"], actor["role"], bool(actor["is_owner"])

            if self._guest_blocked(path, "POST"):
                self._send_json({"ok": False, "error": "🔒 وضع الضيف مفعّل على الجهاز ده من المالك — الوصول متحدد لأماكن معينة بس دلوقتي.", "guest_mode": True}, 403)
                return

            if path == "/api/auth/assistant-name":
                try:
                    app_state.auth.set_assistant_name(uid or "", str(body.get("name") or ""))
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True})
                return

            if path == "/api/auth/guest":
                # Record 17: owner toggles the lent-phone restriction. Enabling
                # targets THIS device fingerprint; lifting it needs the live
                # biometric gate (action guest_toggle) like other sensitive
                # switches. Telegram (owner chat) toggles via unified phrases.
                if not is_owner:
                    self._send_json({"ok": False, "error": "وضع الضيف يتحكم فيه المالك فقط."}, 403)
                    return
                _gtok = str(body.get("biometric_token") or "")
                _gok, _gerr = self._check_biometric_token(self._canonical_owner_id(uid), _gtok, "guest_toggle")
                if not _gok:
                    self._send_json({"ok": False, "error": _gerr, "camera_required": True}, 403)
                    return
                _genabled = bool(body.get("enabled"))
                _gallowed = body.get("allowed") if isinstance(body.get("allowed"), list) else None
                _gm2 = app_state.auth.set_guest_mode(_genabled, _gallowed, self._owner_device_fp() if _genabled else "")
                self._consume_biometric(_gtok)
                self._send_json({"ok": True, "guest_mode": _gm2})
                return

            if path == "/api/auth/me/email":
                # Record 17: a regular user attaches the email that restores
                # his account data on a new phone (password-checked).
                if urole != "user" or is_owner:
                    self._send_json({"ok": False, "error": "إيميل الاسترجاع للمستخدمين العاديين — المالك بيحفظ إيميل الاسترداد من خانته الخاصة."}, 403)
                    return
                try:
                    _mer = app_state.auth.set_user_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, **_mer})
                return

            if path == "/api/auth/owner/passphrase":
                if not is_owner:
                    self._send_json({"ok": False, "error": "تعيين كلمة التعرف متاح للمالك فقط."}, 403)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "passphrase_set")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    app_state.auth.set_owner_passphrase_checked(
                        uid, str(body.get("password") or ""), str(body.get("phrase") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                app_state.auth.bind_owner_device(self._owner_device_fp())
                self._consume_biometric(_bio_tok)
                self._send_json({"ok": True, "message": "تم تعيين كلمة التعرف وربط هذا الجهاز."})
                return

            if path == "/api/auth/owner/email":
                if not is_owner or uid == "owner" or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "حفظ إيميل الاسترداد متاح لحساب المالك المسجل فقط."}, 403)
                    return
                try:
                    _saved = app_state.auth.set_recovery_email_checked(
                        uid, str(body.get("password") or ""), str(body.get("email") or "")
                    )
                except PermissionError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 403)
                    return
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self._send_json({"ok": True, "message": "اتحفظ إيميل الاسترداد على السيرفر ✓ — هيتبعت عليه كود عند إعادة التعيين فقط."})
                return

            if path == "/api/auth/owner/unbind":
                if not is_owner:
                    self._send_json({"ok": False, "error": "فك الارتباط متاح للمالك فقط."}, 403)
                    return
                app_state.auth.unbind_owner_device()
                self._send_json({"ok": True, "message": "تم فك ارتباط الجهاز — يُطلب التعرف من أي جهاز عند الدخول القادم."})
                return

            if path == "/api/auth/owner/update":
                if not is_owner or not app_state.auth.has_owner():
                    self._send_json({"ok": False, "error": "تعديل بيانات المالك متاح لحساب المالك فقط."}, 403)
                    return
                if uid == "owner":
                    self._send_json({"ok": False, "error": "سجّل دخولك بحساب المالك أولاً."}, 401)
                    return
                _bio_tok = str(body.get("biometric_token") or "")
                _bio_ok, _bio_err = self._check_biometric_token(self._canonical_owner_id(uid), _bio_tok, "owner_update")
                if not _bio_ok:
                    self._send_json({"ok": False, "error": _bio_err, "camera_required": True}, 403)
                    return
                try:
                    updated = app_state.auth.update_owner(
                        owner_id=uid,
                        current_password=str(body.get("current_password") or ""),
                        new_username=str(body.get("new_username") or ""),
                        new_password=str(body.get("new_password") or ""),
                        new_display_name=str(body.get("new_display_name") or ""),
                    )
                    self._consume_biometric(_bio_tok)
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
                        email=str(body.get("email") or ""),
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
                    _cid = str(body.get("chat_id") or "").strip()
                    if _cid and not (is_owner and _cid.startswith("owner-")):
                        _cid = ""
                    self._send_json(
                        app_state.chats.create_chat(
                            str(title) if title else None,
                            github_repo=repo,
                            github_branch=branch,
                            user_id=uid,
                            user_role=urole,
                            chat_id=_cid,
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
                        assistant_name=app_state.auth.assistant_name(uid),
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
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تسجّل بصمة صوتك على حسابك."}, 403)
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
                        mood=_zimil_auto_voice_mood(body.get("mood"), feats),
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
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تفعّل قفل بصمة صوتك على حسابك."}, 403)
                    return
                thr = body.get("threshold")
                st_v = app_state.voice.set_lock(
                    enabled=bool(body.get("enabled", False)),
                    threshold=float(thr) if thr is not None else None,
                    owner_id=uid,
                )
                self._send_json({"ok": True, "settings": st_v})
                return

            if path == "/api/voice/approve":
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول لتفعيل بصمة صوتك."}, 403)
                    return
                self._send_json({"ok": True, "settings": app_state.voice.approve(owner_id=uid)})
                return

            if path == "/api/rules":
                # Record 32: owner standing rules (الظابط place) — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "مكان القواعد للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _r = app_state.rules.create(
                            str(body.get("body") or ""),
                            title=str(body.get("title") or ""),
                            category=str(body.get("category") or ""),
                            applies_to=str(body.get("applies_to") or "all"),
                            audience=str(body.get("audience") or "owner"),
                        )
                        self._send_json({"ok": True, "rule": _r})
                    elif _act == "update":
                        _r = app_state.rules.update(
                            int(body.get("id") or 0),
                            title=body.get("title"),
                            body=body.get("body"),
                            category=body.get("category"),
                            applies_to=body.get("applies_to"),
                            audience=body.get("audience"),
                        )
                        self._send_json({"ok": bool(_r), "rule": _r})
                    elif _act == "delete":
                        _r = app_state.rules.delete(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_r)})
                    elif _act == "suggest":
                        self._send_json({"ok": True, "category": suggest_category(str(body.get("body") or ""))})
                    else:
                        self._send_json({"ok": True, "grouped": app_state.rules.list_grouped(), "categories": RULE_CATEGORIES})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/reports/create":
                # Record 32: any logged-in user can flag a problem on a reply.
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تبعت بلاغ."}, 403)
                    return
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                _rep = app_state.reports.create(
                    user_id=uid,
                    username=str(body.get("username") or uid)[:60],
                    chat_id=str(body.get("chat_id") or ""),
                    reply_excerpt=str(body.get("reply_excerpt") or ""),
                    note=str(body.get("note") or ""),
                )
                _exts = {
                    "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                    "video": {".mp4", ".webm", ".mov"},
                    "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                }
                _saved = []
                for _i, _m in enumerate(_media_in[:6]):
                    if not isinstance(_m, dict):
                        continue
                    _kind = str(_m.get("kind") or "image")
                    if _kind not in _exts:
                        continue
                    _oname = Path(str(_m.get("name") or f"file{_i}")).name
                    _ext = Path(_oname).suffix.lower()
                    if _ext not in _exts[_kind]:
                        continue
                    _b64 = str(_m.get("b64") or "")
                    if _b64.startswith("data:") and "," in _b64:
                        _b64 = _b64.split(",", 1)[1]
                    try:
                        _raw = base64.b64decode(_b64, validate=False)
                    except Exception:
                        continue
                    if not _raw or len(_raw) > 25 * 1024 * 1024:
                        continue
                    _dest = app_state.reports.report_dir(_rep["id"]) / f"{_i}{_ext}"
                    _dest.write_bytes(_raw)
                    _saved.append({"kind": _kind, "name": _dest.name, "orig_name": _oname[:80], "size": len(_raw)})
                if _saved:
                    app_state.reports.set_media(_rep["id"], _saved)
                self._send_json({"ok": True, "report": app_state.reports.get(_rep["id"])})
                return

            if path == "/api/reports/list":
                if not is_owner:
                    self._send_json({"ok": False, "error": "شكاوى المستخدمين للمالك فقط."}, 403)
                    return
                self._send_json({"ok": True, "reports": app_state.reports.list_reports(limit=100)})
                return

            if path == "/api/owner/corrections":
                # Record 32: owner fixes ZimiL's mistake from anywhere — saved as a lesson.
                # Record 32b: owner may attach screenshot/photo/video showing the error.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تصحيح زميل متاح للمالك فقط."}, 403)
                    return
                _corr = str(body.get("correction") or "").strip()
                _media_in = body.get("media") or []
                if not isinstance(_media_in, list):
                    _media_in = []
                if len(_corr) < 3 and not _media_in:
                    self._send_json({"ok": False, "error": "اكتب التصحيح الأول أو ارفق صورة/فيديو الغلط."}, 400)
                    return
                _saved_names = []
                if _media_in:
                    _cdir = Path(config.BASE_DIR) / "data" / "corrections" / str(int(time.time()))
                    _cdir.mkdir(parents=True, exist_ok=True)
                    _exts = {
                        "image": {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                        "video": {".mp4", ".webm", ".mov"},
                        "audio": {".webm", ".ogg", ".mp4", ".mp3", ".wav", ".m4a"},
                    }
                    for _i, _m in enumerate(_media_in[:6]):
                        if not isinstance(_m, dict):
                            continue
                        _kind = str(_m.get("kind") or "image")
                        if _kind not in _exts:
                            continue
                        _oname = Path(str(_m.get("name") or f"file{_i}")).name
                        _ext = Path(_oname).suffix.lower()
                        if _ext not in _exts[_kind]:
                            continue
                        _b64 = str(_m.get("b64") or "")
                        if _b64.startswith("data:") and "," in _b64:
                            _b64 = _b64.split(",", 1)[1]
                        try:
                            _raw = base64.b64decode(_b64, validate=False)
                        except Exception:
                            continue
                        if not _raw or len(_raw) > 25 * 1024 * 1024:
                            continue
                        _dest = _cdir / f"{_i}{_ext}"
                        _dest.write_bytes(_raw)
                        _saved_names.append(f"{_dest.name} ({_oname[:40]})")
                _fix = _corr[:2000]
                if _saved_names:
                    _fix = (_fix + "\n[مرفقات توضح الغلط محفوظة في: " + ", ".join(_saved_names) + "]").strip()
                try:
                    app_state.router.memory.save_lesson(
                        kind="correction",
                        title="تصحيح المالك على رد زميل",
                        root_cause=f"رد سابق: {str(body.get('original') or '')[:300]}",
                        fix=_fix or "انظر مرفقات الغلط المحفوظة.",
                        status="verified",
                        source_model="owner",
                        tags="owner-correction",
                    )
                    self._send_json({"ok": True, "message": "✅ اتحفظ التصحيح كدرس — زميل هيتعلم منه"})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/proposals":
                # Record 32: proposed tools with approval-gated self-install — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "اقتراحات الأدوات للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _fields = {
                            k: body.get(k)
                            for k in ("name", "title_ar", "purpose_ar", "why_ar", "strength_pct", "kind", "source_url", "install_cmd", "probe", "trust_ar")
                            if body.get(k) is not None
                        }
                        _p = app_state.tool_proposals.create(**_fields)
                        self._send_json({"ok": True, "proposal": _p})
                    elif _act == "install":
                        _prop = app_state.tool_proposals.get(int(body.get("id") or 0))
                        if not _prop:
                            self._send_json({"ok": False, "error": "الاقتراح مش موجود."}, 404)
                            return
                        _updated = install_proposal(
                            app_state.tool_proposals,
                            _prop,
                            tools_dir=Path(config.BASE_DIR) / "data" / "tools",
                        )
                        self._send_json({"ok": bool(_updated and _updated.get("status") == "installed"), "proposal": _updated})
                    else:
                        self._send_json({"ok": True, "proposals": app_state.tool_proposals.list_proposals(), "trusted_note": TRUSTED_SOURCES_NOTE})
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/owner/notify":
                # Record 32b: ZiMiL's proactive pings to the owner — owner only.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تنبيهات زميل للمالك فقط."}, 403)
                    return
                _act = str(body.get("action") or "list")
                try:
                    if _act == "create":
                        _n = app_state.notify.create(
                            title=str(body.get("title") or ""),
                            body=str(body.get("body") or ""),
                            kind=str(body.get("kind") or "ask"),
                            chat_id=str(body.get("chat_id") or ""),
                        )
                        self._send_json({"ok": True, "notification": _n, "pending": app_state.notify.pending_count()})
                    elif _act == "resolve":
                        _n = app_state.notify.resolve(int(body.get("id") or 0))
                        self._send_json({"ok": bool(_n), "notification": _n, "pending": app_state.notify.pending_count()})
                    else:
                        self._send_json({"ok": True, "items": app_state.notify.list_items(limit=50), "pending": app_state.notify.pending_count()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/chat/stop":
                # Record 32c: stop the running generation in this chat (handler checkpoints it).
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _ok = app_state.request_stop(_cid)
                self._send_json({"ok": _ok, "message": "⏹ اتوقف عند أقرب نقطة آمنة واتحفظ مكان المهمة — كمّل في أي وقت" if _ok else "مفيش توليد شغال في الشات ده دلوقتي."})
                return

            if path == "/api/chat/resume":
                # Record 32c: resume a paused task from its checkpoint, folding in any new instruction.
                _cid = str(body.get("chat_id") or "").strip()
                if not _cid:
                    _act = app_state.chats.get_active_chat(uid, urole)
                    _cid = str(_act.get("id") or "")
                _cp = app_state.checkpoints.get_active(_cid)
                if not _cp:
                    self._send_json({"ok": False, "error": "مفيش مهمة واقفة في الشات ده دلوقتي."}, 404)
                    return
                _instr = str(body.get("instruction") or "").strip()
                _visible = "▶️ كمّل المهمة من مكان ما وقفت" + (f" — {_instr}" if _instr else "")
                app_state.chats.append_message("user", _visible, chat_id=_cid, user_id=uid, user_role=urole)
                _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                _win = app_state.chats.get_context_window(_max_hist, chat_id=_cid, user_id=uid, user_role=urole)
                _win = [
                    {"role": "user", "content": build_continuation_prompt(_cp, _instr or "كمّل")},
                    {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط من غير ما أعيد اللي اتعمل."},
                    *_win,
                ]
                try:
                    _repo_now, _ = app_state.chats.get_chat_repo(_cid, uid, urole)
                except Exception:
                    _repo_now = ""
                _steps_acc3: list[dict[str, Any]] = []

                def _collect3(_ev2: str, _pl2: Any) -> None:
                    if _ev2 == "step" and isinstance(_pl2, dict):
                        _steps_acc3.append(_pl2)

                _rctx = app_state.tool_context(
                    allow_write=is_owner,
                    chat_id=_cid,
                    session_repo=str(_repo_now or ""),
                    user_id=uid,
                    user_role=urole,
                    event_cb=_collect3,
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                _ev3 = app_state._begin_gen(_cid)
                try:
                    _rctx.cancel_event = _ev3
                except Exception:
                    pass
                try:
                    _res = app_state.router.generate(_win, _visible, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_cid, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(_cid)
                    self._send_json({"ok": True, "reply": _res["reply"], "meta": _meta, "active_id": _cid})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note="أوقفها المستخدم أثناء الاستئناف", status="paused")
                    _pt = "⏸️ وقفت تاني أثناء الاستئناف واتحفظ مكانها — تقدر تكملها تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=_cid, user_id=uid, prompt=str(_cp.get("prompt") or _visible), steps=_steps_acc3, note=f"انقطع الاتصال أثناء الاستئناف: {str(exc)[:140]}", status="paused")
                    _pt = "⏸️ حصل انقطاع أثناء الاستئناف فاتحفظ مكانها تاني — كمّل تاني في أي وقت."
                    app_state.chats.append_message("model", _pt, meta={"stopped": True}, chat_id=_cid, user_id=uid, user_role=urole)
                    self._send_json({"ok": False, "stopped": True, "reply": _pt, "active_id": _cid})
                finally:
                    app_state._end_gen(_cid, _ev3)
                return

            if path == "/api/tools/install_catalog":
                # Record 32b: install a lifecycle-catalog tool from INSIDE ZiMiL — the tap IS the approval.
                if not is_owner:
                    self._send_json({"ok": False, "error": "تثبيت الأدوات من الكتالوج للمالك فقط."}, 403)
                    return
                try:
                    from tool_catalog import build_catalog as _bc

                    _tid = str(body.get("tool_id") or body.get("id") or "").strip()
                    _cat = _bc(app_state.registry.list_tools())
                    _entry = None
                    for _e in (_cat.get("available") or []):
                        if str(_e.get("id") or "") == _tid:
                            _entry = _e
                            break
                    if not _entry:
                        self._send_json({"ok": False, "error": "الأداة مش في قائمة المتاح للتثبيت (يمكن تكون مثبّتة خلاص)."}, 404)
                        return
                    _prop = app_state.tool_proposals.create(**catalog_install_fields(_entry))
                    _updated = install_proposal(app_state.tool_proposals, _prop, tools_dir=Path(config.BASE_DIR) / "data" / "tools")
                    self._send_json({
                        "ok": bool(_updated and _updated.get("status") == "installed"),
                        "proposal": _updated,
                        "catalog": _bc(app_state.registry.list_tools()),
                        "trusted_note": TRUSTED_SOURCES_NOTE,
                    })
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/reports/review":
                # Record 32b: ZiMiL himself reviews a user report WITH its media, then
                # presents understanding + fix options and waits for «تمام اشتغل».
                if not is_owner:
                    self._send_json({"ok": False, "error": "مراجعة الشكاوى للمالك فقط."}, 403)
                    return
                _rep = app_state.reports.get(int(body.get("id") or 0))
                if not _rep:
                    self._send_json({"ok": False, "error": "البلاغ مش موجود."}, 404)
                    return
                _rdir = app_state.reports.report_dir(int(_rep["id"]))
                _inv: list[str] = []
                _vision_parts: list[str] = []
                _mimes = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}
                for _m in (_rep.get("media") or []):
                    if not isinstance(_m, dict):
                        continue
                    _fname = Path(str(_m.get("name") or "")).name
                    _shown = str(_m.get("orig_name") or _fname or "ملف")
                    _media_path = _rdir / _fname
                    if _fname and _media_path.is_file():
                        _inv.append(f"{_m.get('kind')}: {_shown} ({_m.get('size')} بايت)")
                        _cap = 4_000_000 if str(_m.get("kind")) == "video" else 2_000_000
                        if str(_m.get("kind")) in ("image", "video") and len(_vision_parts) < 2 and _media_path.stat().st_size <= _cap:
                            try:
                                from providers_extra import analyze_media_gemini

                                _ans = analyze_media_gemini(
                                    "ده مرفق في شكوى مستخدم على رد ذكاء اصطناعي. صِف بدقة بالعربية: إيه اللي ظاهر، وفين الغلط أو المشكلة بالظبط؟",
                                    media_b64=base64.b64encode(_media_path.read_bytes()).decode("ascii"),
                                    mime_type=_mimes.get(_media_path.suffix.lower(), "image/jpeg"),
                                )
                                _txt = ""
                                if isinstance(_ans, dict):
                                    _txt = str(_ans.get("text") or _ans.get("answer") or _ans.get("reply") or "")
                                    if not _txt and _ans.get("ok") is False:
                                        _txt = ""
                                if _txt.strip():
                                    _vision_parts.append(f"[تحليل مرفق {_shown}]\n{_txt.strip()[:1500]}")
                            except Exception:
                                pass
                    else:
                        _inv.append(f"{_m.get('kind')}: {_shown} (الملف مش موجود على الجهاز)")
                _rprompt = (
                    "🚩 راجِع شكوى مستخدم على أحد ردودك — بالملفات والمرفقات — وبعدين اعرض فهمك وحلّك، واستنى «تمام اشتغل» من المالك قبل أي تعديل.\n"
                    f"المستخدم: {str(_rep.get('username') or _rep.get('user_id') or 'مستخدم')} (بلاغ رقم {_rep['id']})\n"
                    f"ملاحظة المستخدم: {str(_rep.get('note') or '—')}\n"
                    f"مقتطف الرد اللي اعترض عليه: {str(_rep.get('reply_excerpt') or '—')[:600]}\n"
                    f"المرفقات: {('; '.join(_inv) if _inv else 'مفيش مرفقات')}\n"
                    + (("\n".join(_vision_parts) + "\n") if _vision_parts else "")
                    + "راجِع كويس وقول بالترتيب: ١) فهمت إيه من الشكوى والمرفقات؟ ٢) المشكلة فين بالظبط وحصلت ليه؟ "
                    "٣) هنعدّل إيه وفين بالظبط؟ ٤) لو فيه أكتر من حل اعرضهم، واقترح من عندك الحل الأضمن والأذكى لو فيه فكرة أحسن. "
                    "٥) لو محتاجين أداة جديدة (من GitHub أو منصة موثوقة) قولّي اسمها ودرجة ثقتها وقوتها وطريقة تثبيتها — ومتثبّتش حاجة غير بعد موافقة المالك."
                )
                try:
                    _thread = "owner-private-reports"
                    _payload = app_state.chats.summary_payload(uid, urole)
                    if _thread not in {c["id"] for c in (_payload.get("chats") or [])}:
                        app_state.chats.create_chat("🚩 مراجعة الشكاوى", user_id=uid, user_role=urole, chat_id=_thread)
                    app_state.chats.append_message("user", _rprompt, chat_id=_thread, user_id=uid, user_role=urole)
                    _max_hist = int(app_state.runtime_cfg.get().get("max_history") or 20)
                    _win = app_state.chats.get_context_window(_max_hist, chat_id=_thread, user_id=uid, user_role=urole)
                    _rctx = app_state.tool_context(
                        allow_write=True,
                        chat_id=_thread,
                        user_id=uid,
                        user_role=urole,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    _res = app_state.router.generate(_win, _rprompt, _rctx)
                    _meta = _meta_from_result(_res)
                    app_state.chats.append_message("model", _res["reply"], meta=_meta, chat_id=_thread, user_id=uid, user_role=urole)
                    self._send_json({"ok": True, "reply": _res["reply"], "chat_id": _thread})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/tools/catalog":
                # Record 31: full tool lifecycle belongs to the owner's bridge.
                if not is_owner:
                    self._send_json({"ok": False, "error": "كتالوج الأدوات الكامل متاح للمالك فقط."}, 403)
                    return
                try:
                    from tool_catalog import build_catalog

                    self._send_json({"ok": True, "catalog": build_catalog(app_state.registry.list_tools())})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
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

            if handle_hub_post(self, app_state, path, body, uid, is_owner):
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
                # Record 32: owner-private chat («أنا وزميلي» / rules) is owner-only.
                if str(body.get("chat_id") or "").startswith("owner-") and not is_owner:
                    self._send_json({"error": "شاشة «أنا وزميلي» وقواعد المالك خاصة بالمالك فقط."}, 403)
                    return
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

                # Record 32c: paused-task continuation — a new message while a task
                # is paused folds into it: resume from the checkpoint WITH the new
                # instruction applied (stop-then-redirect flow). Generation is
                # registered so /api/chat/stop can halt it at the nearest safe point.
                _cp_base_prompt = prompt
                _cp_active = app_state.checkpoints.get_active(chat_id)
                if _cp_active and str(_cp_active.get("status") or "") == "paused":
                    _cp_base_prompt = str(_cp_active.get("prompt") or prompt)
                    window = [
                        {"role": "user", "content": build_continuation_prompt(_cp_active, prompt)},
                        {"role": "model", "content": "حاضر — هكمل المهمة من مكان ما وقفت بالظبط وهطبق تعديلك الجديد معاها من غير ما أعيد اللي اتعمل."},
                        *window,
                    ]
                _gen_ev = app_state._begin_gen(chat_id)

                if path == "/chat":
                    _steps_acc: list[dict[str, Any]] = []

                    def _collect_step(_ev: str, _pl: Any) -> None:
                        if _ev == "step" and isinstance(_pl, dict):
                            _steps_acc.append(_pl)

                    ctx = app_state.tool_context(
                        allow_write=is_owner,
                        chat_id=chat_id,
                        session_repo=session_repo,
                        user_id=uid,
                        user_role=urole,
                        event_cb=_collect_step,
                        assistant_name=app_state.auth.assistant_name(uid),
                    )
                    try:
                        ctx.cancel_event = _gen_ev
                    except Exception:
                        pass
                    try:
                        res = app_state.router.generate(window, prompt, ctx)
                        meta = _meta_from_result(res)
                        app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                        app_state.checkpoints.clear(chat_id)
                        updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                        self._send_json(
                            {
                                "reply": res["reply"],
                                "meta": meta,
                                "active_id": chat_id,
                                "github_repo": updated_repo,
                            }
                        )
                    except GenerationStopped:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note="أوقفها المستخدم", status="paused")
                        _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    except Exception as exc:
                        app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                        _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                        app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                        self._send_json({"reply": _ptext, "meta": {"stopped": True}, "active_id": chat_id, "stopped": True})
                    finally:
                        app_state._end_gen(chat_id, _gen_ev)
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
                    assistant_name=app_state.auth.assistant_name(uid),
                )
                try:
                    ctx.cancel_event = _gen_ev
                except Exception:
                    pass
                _steps_acc2: list[dict[str, Any]] = []

                def _emit2(event: str, payload: dict[str, Any]) -> bool:
                    if event == "step" and isinstance(payload, dict):
                        _steps_acc2.append(payload)
                    return _emit(event, payload)

                try:
                    _emit("status", {"message": "جاري التحليل والتنفيذ..."})
                    res = app_state.router.generate(window, prompt, ctx, event_cb=_emit2)
                    meta = _meta_from_result(res)
                    # Record 32c/32d: persist BEFORE streaming so a net cut never
                    # loses a finished answer; emit voice segments in sync with
                    # the visible text when the client asked for voice.
                    app_state.chats.append_message("model", res["reply"], meta=meta, chat_id=chat_id, user_id=uid, user_role=urole)
                    app_state.checkpoints.clear(chat_id)
                    updated_repo, _ = app_state.chats.get_chat_repo(chat_id, uid, urole)
                    if res.get("thinking"):
                        if not _emit("thinking", {"text": res["thinking"]}):
                            return
                    _voice_on = bool(body.get("voice")) if isinstance(body, dict) else False
                    _segs = split_tts_segments(res["reply"]) if _voice_on else []
                    _seg_i = 0
                    _pos = 0
                    for piece in app_state.router.stream_chunks(res):
                        if not _emit("delta", {"text": piece}):
                            return
                        _pos += len(piece)
                        while _seg_i < len(_segs) and _segs[_seg_i]["end"] <= _pos:
                            if not _emit("tts_segment", _segs[_seg_i]):
                                return
                            _seg_i += 1
                    while _seg_i < len(_segs):
                        if not _emit("tts_segment", _segs[_seg_i]):
                            return
                        _seg_i += 1
                    _emit("done", {"reply": res["reply"], "meta": meta, "active_id": chat_id, "github_repo": updated_repo})
                except GenerationStopped:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note="أوقفها المستخدم", status="paused")
                    _ptext = "⏸️ وقفت المهمة وحفظت مكانها بالظبط — ابعت «كمّل» أو أي تعديل جديد وهكمل من مكان ما وقفت من غير ما أعيد اللي اتعمل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                except Exception as exc:
                    app_state.checkpoints.save(chat_id=chat_id, user_id=uid, prompt=_cp_base_prompt, steps=_steps_acc2, note=f"انقطع الاتصال أثناء التنفيذ: {str(exc)[:140]}", status="paused")
                    _ptext = "⏸️ حصل انقطاع أثناء تنفيذ المهمة فحفظتها في مكانها بالظبط — لما ترجع ابعت «كمّل» وهكمل من نفس النقطة من غير مشاكل."
                    app_state.chats.append_message("model", _ptext, meta={"stopped": True}, chat_id=chat_id, user_id=uid, user_role=urole)
                    _emit("stopped", {"reply": _ptext, "steps": _steps_acc2})
                finally:
                    app_state._end_gen(chat_id, _gen_ev)
                return

            self._send_json({"error": f"المسار غير موجود: {path}"}, 404)

        def do_DELETE(self) -> None:
            path, query = self._parsed_url()
            if self._cross_origin_blocked():
                return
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
                if not uid or uid in ("guest", "guest-widget"):
                    self._send_json({"ok": False, "error": "سجّل دخولك الأول عشان تحذف عينات صوتك."}, 403)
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

            if handle_hub_delete(self, app_state, path, query, uid, is_owner):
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
