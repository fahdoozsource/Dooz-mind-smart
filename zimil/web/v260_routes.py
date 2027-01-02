"""ZiMiL v2.4.2 Modular Route Dispatcher (`v260_routes.py`):
- `GET  /api/search/all?q=...`   → Hybrid BM25 cross-tool knowledge linker
- `POST /api/eval/reply`         → Local Self-Eval Rubric + 1-tap fix prompt
- `GET  /api/router/plan?q=...`  → Smart Task Router provider selection plan
- `POST /api/chat/stream`        → Live Streaming SSE (`text/event-stream`) with avatar stage events & Self-Eval
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from zimil.brain.accuracy_guard import check_claim_calibration, list_correction_rules, record_correction
from zimil.studio.ad_studio import build_ad_campaign, list_ad_campaigns
from zimil.brain.agent_arena import decide_tool_request, get_arena_board, record_arena_outcome, submit_tool_request
from zimil.ops.apk_updater import get_apk_update_info
from zimil.studio.builder_architect import build_agent_prompt, generate_smart_build, inspect_builder_tools, request_missing_builder_tools
from zimil.studio.builder_studio import create_project, get_project_html, list_projects
from zimil.brain.cross_verify import verify_with_two_models
from zimil.brain.deep_thinker import deep_analyze
from zimil.brain.goal_radar import build_daily_priorities
from zimil.memory.memory_fts import search_memory_fts, weekly_digest
from zimil.studio.music_studio import build_colab_music_notebook, draft_song, list_music_genres, produce_song
from zimil.knowledge.study_coach import generate_cards_from_knowledge, list_due_study_cards, review_study_card
from zimil.memory.knowledge_autopilot import (
    decide_pending_knowledge,
    get_source_registry_summary,
    list_conflicts,
    list_pending_knowledge,
    lookup_local_knowledge,
    verify_and_store_finding,
)
from zimil.memory.memory_linker import search_all_knowledge
from zimil.core.privacy_shield import enforce_public_privacy, guard_identity_reply
from zimil.providers.provider_health import record_provider_call
from zimil.ops.quota_guard import execute_multi_cleanup, get_quota_status, preview_multi_cleanup
from zimil.ops.security_sentinel import get_security_events, inspect_message_security
from zimil.brain.self_eval import evaluate_reply
from zimil.brain.smart_router import choose_provider_plan
from zimil.ops.termux_helper import explain_termux_error, list_active_termux_errors, log_termux_error, resolve_termux_error
from zimil.studio.tools_radar import scan_tools_radar
from zimil.studio.trend_radar import analyze_search_queries, fetch_trends
from zimil.web.unified_commands import handle_unified_command
from zimil.voice.wake_intent import check_wake_intent


def handle_v260_get(handler: Any, app_state: Any, path: str, query: dict[str, list[str]], uid: str, is_owner: bool, session_key: str = "") -> bool:
    db_path = app_state.memory.db_path
    if path == "/api/search/all":
        if not is_owner:
            handler._send_json({"ok": False, "error": "البحث الموحّد متاح للمالك فقط."}, 403)
            return True
        q = (query.get("q") or [""])[0]
        handler._send_json({"ok": True, **search_all_knowledge(db_path, uid, q)})
        return True

    if path == "/api/hq/self-proposals":
        if not is_owner:
            handler._send_json({"ok": False, "error": "اقتراحات زميل للمالك فقط."}, 403)
            return True
        from zimil.ops.self_proposals import status as _sp_status55

        handler._send_json(_sp_status55())
        return True

    if path == "/api/hq/study":
        if not is_owner:
            handler._send_json({"ok": False, "error": "خطة المذاكرة للمالك فقط."}, 403)
            return True
        from zimil.brain.study_cycle import status as _sc55
        from zimil.brain.study_cycle import today_plan as _plan55

        handler._send_json({"ok": True, "plan": _plan55(), "status": _sc55()})
        return True

    if path == "/api/hq/change-log":
        if not is_owner:
            handler._send_json({"ok": False, "error": "سجل تغييرات المشروع للمالك فقط."}, 403)
            return True
        from zimil.ops.change_log import list_changes

        handler._send_json({"ok": True, "changes": list_changes(limit=200)})
        return True

    if path == "/api/hq/state":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المقرّ للمالك فقط."}, 403)
            return True
        from zimil.ops.hq_state import _record_user_detail_access, build_hq_state

        state = build_hq_state(db_path, app_state)
        for listed_user in state.get("users") or []:
            target_id = str(listed_user.get("id") or "")
            if target_id:
                _record_user_detail_access(db_path, uid, target_id, "view_user_list")
        handler._send_json(state)
        return True

    if path == "/api/hq/users":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المستخدمون للمالك فقط."}, 403)
            return True
        from zimil.ops.hq_state import _record_user_detail_access, enriched_users

        users = enriched_users(db_path)
        for listed_user in users:
            target_id = str(listed_user.get("id") or "")
            if target_id:
                _record_user_detail_access(db_path, uid, target_id, "view_user_list")
        handler._send_json({"ok": True, "users": users})
        return True

    if path == "/api/hq/user":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تفاصيل المستخدمين متاحة للمالك فقط."}, 403)
            return True
        target_user_id = str((query.get("id") or [""])[0]).strip()
        if not target_user_id:
            handler._send_json({"ok": False, "error": "حدد المستخدم المطلوب."}, 400)
            return True
        from zimil.ops.hq_state import user_detail

        detail = user_detail(db_path, app_state, target_user_id, uid)
        if not detail:
            handler._send_json({"ok": False, "error": "المستخدم غير موجود أو لا توجد بيانات متاحة."}, 404)
            return True
        handler._send_json(detail)
        return True

    if path == "/api/router/plan":
        q = (query.get("q") or [""])[0]
        handler._send_json({"ok": True, **choose_provider_plan(db_path, q)})
        return True

    if path == "/api/arena/board":
        if not is_owner:
            handler._send_json({"ok": False, "error": "لوحة الميدان والرتب متاحة للمالك فقط."}, 403)
            return True
        handler._send_json(get_arena_board(db_path))
        return True

    if path == "/api/quota/status":
        handler._send_json(get_quota_status(db_path, uid))
        return True

    if path == "/api/logo/download":
        from zimil.core import config
        logo_file = config.UI_DIR / "icon-512.png"
        if not logo_file.is_file():
            handler._send_json({"ok": False, "error": "ملف الشعار غير موجود."}, 404)
            return True
        raw = logo_file.read_bytes()
        handler.send_response(200)
        handler.send_header("Content-Type", "image/png")
        handler.send_header("Content-Disposition", 'attachment; filename="ZiMiL-logo.png"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
        return True

    if path == "/api/cleanup/preview":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المعاينة متاحة للمالك فقط."}, 403)
            return True
        handler._send_json(preview_multi_cleanup(db_path))
        return True

    if path == "/api/trends":
        geo = (query.get("geo") or ["EG"])[0]
        mode = (query.get("mode") or ["daily"])[0]
        offline = (query.get("offline") or ["0"])[0] == "1"
        handler._send_json(fetch_trends(geo=geo, mode=mode, allow_network=not offline))
        return True

    if path == "/api/tools/radar":
        if not is_owner:
            handler._send_json({"ok": False, "error": "رادار الأدوات الموثوقة متاح للمالك فقط."}, 403)
            return True
        handler._send_json(scan_tools_radar())
        return True

    if path == "/api/security/log":
        if not is_owner:
            handler._send_json({"ok": False, "error": "سجل الأمان وصدّ الاحتيال متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "events": get_security_events(db_path)})
        return True

    if path == "/api/ads/list":
        handler._send_json({"ok": True, "campaigns": list_ad_campaigns(db_path, user_id=uid)})
        return True

    if path == "/api/knowledge/search":
        q = (query.get("q") or [""])[0]
        handler._send_json(lookup_local_knowledge(db_path, q))
        return True

    if path == "/api/knowledge/conflicts":
        if not is_owner:
            handler._send_json({"ok": False, "error": "سجل تعارضات الذاكرة متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "conflicts": list_conflicts(db_path)})
        return True

    if path == "/api/knowledge/sources":
        handler._send_json(get_source_registry_summary())
        return True

    if path == "/api/knowledge/pending":
        if not is_owner:
            handler._send_json({"ok": False, "error": "قائمة الموافقة متاحة للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "pending": list_pending_knowledge(db_path)})
        return True

    if path == "/api/apk/latest":
        cv = (query.get("client_version") or [""])[0]
        live = (query.get("live") or ["0"])[0] == "1"
        handler._send_json(get_apk_update_info(client_version=cv, allow_network=live))
        return True

    if path == "/api/builder/stack":
        tgt = (query.get("target") or ["website"])[0]
        handler._send_json(inspect_builder_tools(tgt))
        return True

    if path == "/api/memory/fts":
        q = (query.get("q") or [""])[0]
        handler._send_json(search_memory_fts(db_path, q, vault_path=db_path.parent / "learning_vault.jsonl"))
        return True

    if path == "/api/memory/weekly":
        handler._send_json(weekly_digest(db_path, vault_path=db_path.parent / "learning_vault.jsonl"))
        return True

    if path == "/api/study/cards":
        handler._send_json({"ok": True, "cards": list_due_study_cards(db_path)})
        return True

    if path == "/api/music/genres":
        handler._send_json({"ok": True, "genres": list_music_genres()})
        return True

    if path == "/api/music/audio":
        sid = re.sub(r"[^a-zA-Z0-9_]", "", (query.get("id") or [""])[0])
        wav_file = (db_path.parent / "music_previews" / f"{sid}.wav").resolve()
        allowed_dir = (db_path.parent / "music_previews").resolve()
        if not sid or allowed_dir not in wav_file.parents or not wav_file.is_file():
            handler._send_json({"ok": False, "error": "ملف الصوت غير موجود."}, 404)
            return True
        handler._send_bytes(wav_file.read_bytes(), "audio/wav")
        return True

    if path == "/api/goals/daily":
        handler._send_json(build_daily_priorities(db_path))
        return True

    if path == "/api/theme":
        from zimil.core import config as _cfg
        handler._send_json({"ok": True, "version": _cfg.APP_VERSION, "theme": _cfg.BRAND_THEME})
        return True

    if path == "/api/accuracy/rules":
        handler._send_json({"ok": True, "rules": list_correction_rules(db_path)})
        return True

    if path == "/api/music/colab-notebook":
        sid = re.sub(r"[^a-zA-Z0-9_]", "", (query.get("id") or [""])[0])
        try:
            res = build_colab_music_notebook(db_path, sid)
            payload = json.dumps(res["notebook"], ensure_ascii=False, indent=2).encode("utf-8")
            handler._send_bytes(
                payload,
                "application/x-ipynb+json; charset=utf-8",
                extra_headers={"Content-Disposition": f'attachment; filename="{res["filename"]}"'},
            )
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 404)
        return True

    if path == "/api/build/list":
        handler._send_json({"ok": True, "projects": list_projects(db_path, user_id=uid)})
        return True

    if path == "/api/build/download":
        try:
            pid = int((query.get("id") or ["0"])[0])
        except ValueError:
            pid = 0
        got = get_project_html(db_path, pid)
        if not got:
            handler._send_json({"ok": False, "error": "المشروع غير موجود."}, 404)
            return True
        title, code = got
        raw = code.encode("utf-8")
        safe_name = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in title).strip("_")[:32] or f"zimil_build_{pid}"
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Disposition", f'attachment; filename="{safe_name}.html"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
        return True

    if path == "/api/termux/inbox":
        if not is_owner:
            handler._send_json({"ok": False, "error": "صندوق أخطاء Termux متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "errors": list_active_termux_errors(db_path)})
        return True

    return False


def _sse_packet(event: str, payload: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


def handle_v260_post(handler: Any, app_state: Any, path: str, body: dict[str, Any], uid: str, is_owner: bool, session_key: str = "") -> bool:
    db_path = app_state.memory.db_path

    if path == "/api/hq/user/action":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إدارة حسابات المستخدمين متاحة للمالك فقط."}, 403)
            return True
        target_user_id = str(body.get("user_id") or "").strip()
        action = str(body.get("action") or "").strip()
        if not target_user_id:
            handler._send_json({"ok": False, "error": "حدد المستخدم المطلوب."}, 400)
            return True
        if body.get("confirm") is not True:
            handler._send_json({"ok": False, "error": "أكد العملية صراحة قبل تنفيذها."}, 400)
            return True
        try:
            from zimil.ops.hq_state import _record_user_detail_access

            if action == "revoke_sessions":
                from zimil.ops.auth import AuthStore

                revoked = AuthStore(db_path=db_path).revoke_user_sessions(target_user_id)
                _record_user_detail_access(db_path, uid, target_user_id, "revoke_sessions")
                handler._send_json({
                    "ok": True,
                    "action": action,
                    "revoked_sessions": revoked,
                    "message": "تم إلغاء جلسات المستخدم. سيحتاج إلى تسجيل الدخول من جديد على أجهزته.",
                })
                return True

            if action == "set_permission":
                from zimil.ops.auth import AuthStore
                from zimil.ops.phone_actions import set_phone_permission

                target_user = AuthStore(db_path=db_path).get_user_by_id(target_user_id)
                if not target_user or str(target_user.get("role") or "") != "user":
                    handler._send_json({"ok": False, "error": "المستخدم غير موجود أو غير قابل للتعديل."}, 404)
                    return True
                scope = str(body.get("scope") or "").strip()
                status = str(body.get("status") or "").strip().lower()
                updated = set_phone_permission(db_path, target_user_id, scope, status)
                _record_user_detail_access(
                    db_path, uid, target_user_id, f"permission:{scope}:{status}"
                )
                handler._send_json({
                    "ok": True,
                    "action": action,
                    "permission": updated,
                    "message": "تم تحديث إذن المستخدم داخل زميل.",
                })
                return True

            handler._send_json({"ok": False, "error": "الإجراء المطلوب غير مدعوم."}, 400)
            return True
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
            return True

    if path == "/api/eval/reply":
        res = evaluate_reply(str(body.get("question") or ""), str(body.get("reply") or ""))
        handler._send_json({"ok": True, **res})
        return True

    if path == "/api/termux/explain":
        handler._send_json(explain_termux_error(str(body.get("error") or "")))
        return True

    if path == "/api/wake/check":
        ov = body.get("owner_voice_match")
        handler._send_json({
            "ok": True,
            **check_wake_intent(
                str(body.get("text") or ""),
                db_path=db_path,
                user_id=uid,
                in_followup_window=bool(body.get("in_followup_window")),
                owner_voice_match=ov if isinstance(ov, bool) else None,
            ),
        })
        return True

    if path == "/api/trends/analyze":
        raw_q = body.get("queries")
        if isinstance(raw_q, str):
            queries = [x.strip() for x in raw_q.replace("،", "\n").splitlines() if x.strip()]
        elif isinstance(raw_q, list):
            queries = [str(x).strip() for x in raw_q if str(x).strip()]
        else:
            queries = []
        handler._send_json({"ok": True, **analyze_search_queries(queries)})
        return True

    if path == "/api/security/check":
        handler._send_json({
            "ok": True,
            **inspect_message_security(
                str(body.get("text") or ""),
                db_path=db_path,
                user_id=str(body.get("user_id") or uid),
                channel=str(body.get("channel") or "web"),
                is_owner=bool(body.get("simulate_public") is not True and is_owner),
            ),
        })
        return True

    if path == "/api/ads/generate":
        try:
            pack = build_ad_campaign(
                str(body.get("product") or ""),
                audience=str(body.get("audience") or ""),
                platform=str(body.get("platform") or "facebook"),
                goal=str(body.get("goal") or "رسائل واتساب ومبيعات"),
                tone=str(body.get("tone") or "مصري ودي ومقنع"),
                offer=str(body.get("offer") or ""),
                db_path=db_path,
                user_id=uid,
            )
            handler._send_json(pack)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/knowledge/ingest":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إضافة دروس مباشرة متاحة للمالك فقط."}, 403)
            return True
        try:
            res = verify_and_store_finding(
                db_path,
                topic=str(body.get("topic") or ""),
                claim=str(body.get("claim") or ""),
                source_url=str(body.get("source_url") or ""),
                agent_id=str(body.get("agent_id") or "seeker"),
                recorded_date=str(body.get("recorded_date") or ""),
                extra_sources=body.get("extra_sources") if isinstance(body.get("extra_sources"), list) else None,
            )
            if res.get("needs_audience_decision"):
                try:
                    app_state.notify.create(
                        title="❓ قرار مطلوب منك: للمالك فقط أم للجميع؟",
                        body=(
                            f"معلومة جديدة وصلت: {res.get('topic')} (المؤشر {res.get('combined_index')}%). "
                            "اتحفظت مرشحة ومش مفعّلة. قرر: للمالك بس ولا للجميع؟ "
                            "من تبويب الذاكرة تقدر تعدّل أو تمسح، وهتظهر في كل تقرير دوري لحد ما تحسمها."
                        ),
                        kind="audience",
                        chat_id="owner-digest",
                    )
                except Exception:
                    pass
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/knowledge/decide":
        if not is_owner:
            handler._send_json({"ok": False, "error": "الموافقة متاحة للمالك فقط."}, 403)
            return True
        handler._send_json(decide_pending_knowledge(db_path, int(body.get("id") or 0), bool(body.get("approve"))))
        return True

    if path == "/api/builder/architect":
        handler._send_json(build_agent_prompt(str(body.get("goal") or ""), target=str(body.get("target") or "website")))
        return True

    if path == "/api/study/generate":
        handler._send_json(generate_cards_from_knowledge(db_path, limit=int(body.get("limit") or 10)))
        return True

    if path == "/api/study/review":
        handler._send_json(review_study_card(db_path, int(body.get("card_id") or 0), bool(body.get("remembered"))))
        return True

    if path == "/api/verify/dual":
        q = str(body.get("question") or "")
        draft = str(body.get("draft") or "")
        res = verify_with_two_models(q, draft, draft_source=str(body.get("source") or "primary"))
        handler._send_json(res)
        return True

    if path == "/api/accuracy/check":
        handler._send_json(check_claim_calibration(str(body.get("reply") or ""), has_sources=body.get("has_sources")))
        return True

    if path == "/api/accuracy/correct":
        try:
            res = record_correction(
                db_path,
                str(body.get("topic") or "عام"),
                str(body.get("wrong_pattern") or ""),
                str(body.get("right_rule") or ""),
            )
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/music/draft":
        try:
            from tools.registry import ToolContext
            ctx = ToolContext(
                source="web" if is_owner else "guest",
                allow_write=False,
                memory_api=app_state.memory if is_owner else None,
                chats_api=None,
                session_repo="",
                user_id=uid,
                user_role="owner" if is_owner else "user",
            ) if bool(body.get("use_llm")) else None
            res = draft_song(
                db_path,
                str(body.get("idea") or ""),
                genre=str(body.get("genre") or "romantic"),
                dialect=str(body.get("dialect") or "egyptian"),
                router=app_state.router if ctx else None,
                ctx=ctx,
            )
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/music/produce":
        res = produce_song(
            db_path,
            str(body.get("id") or ""),
            approved=bool(body.get("approved", False)),
        )
        handler._send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/voice/transcribe":
        import base64
        from zimil.web.telegram_bot import transcribe_voice_note
        b64 = str(body.get("audio_base64") or "").split(",")[-1].strip()
        if not b64:
            handler._send_json({"ok": False, "error": "مفيش صوت مرفوع."}, 400)
            return True
        try:
            raw = base64.b64decode(b64[:4_000_000])
            txt, engine = transcribe_voice_note(raw, ext=str(body.get("ext") or ".webm"))
            handler._send_json({"ok": bool(txt), "text": txt, "engine": engine})
        except Exception as exc:
            handler._send_json({"ok": False, "error": str(exc)[:120]}, 400)
        return True

    if path == "/api/builder/generate":
        from tools.registry import ToolContext
        ctx = ToolContext(
            source="web" if is_owner else "guest",
            allow_write=False,
            memory_api=app_state.memory if is_owner else None,
            chats_api=None,
            session_repo="",
            user_id=uid,
            user_role="owner" if is_owner else "user",
        )
        res = generate_smart_build(app_state.router, str(body.get("goal") or ""), target=str(body.get("target") or "website"), ctx=ctx)
        res["reply"] = enforce_public_privacy(str(res.get("reply") or ""), is_owner=is_owner)
        handler._send_json(res)
        return True

    if path == "/api/think":
        try:
            from tools.registry import ToolContext
            use_ai = bool(body.get("use_llm"))
            ctx = ToolContext(
                source="web" if is_owner else "guest",
                allow_write=False,
                memory_api=app_state.memory if is_owner else None,
                chats_api=None,
                session_repo="",
                user_id=uid,
                user_role="owner" if is_owner else "user",
            ) if use_ai else None
            res = deep_analyze(
                str(body.get("question") or ""),
                db_path=db_path,
                router=app_state.router if use_ai else None,
                ctx=ctx,
            )
            if res.get("synthesis"):
                res["synthesis"] = enforce_public_privacy(res["synthesis"], is_owner=is_owner)
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/builder/request-tools":
        if not is_owner:
            handler._send_json({"ok": False, "error": "طلب الأدوات متاح للمالك فقط."}, 403)
            return True
        handler._send_json(request_missing_builder_tools(db_path, target=str(body.get("target") or "website")))
        return True

    if path == "/api/build/create":
        try:
            proj = create_project(
                db_path,
                kind=str(body.get("kind") or "website"),
                title=str(body.get("title") or ""),
                description=str(body.get("description") or ""),
                user_id=uid,
            )
            handler._send_json(proj)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/termux/log":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        handler._send_json(log_termux_error(db_path, str(body.get("command") or ""), str(body.get("error") or "")))
        return True

    if path == "/api/termux/resolve":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        handler._send_json(resolve_termux_error(db_path, int(body.get("id") or 0), str(body.get("status") or "resolved")))
        return True

    if path == "/api/hq/self-proposals":
        if not is_owner:
            handler._send_json({"ok": False, "error": "اقتراحات زميل للمالك فقط."}, 403)
            return True
        from zimil.ops.self_proposals import act as _sp_act55
        from zimil.ops.self_proposals import status as _sp_stat55

        _r55 = _sp_act55(str(body.get("key") or ""), str(body.get("action") or "execute"))
        handler._send_json({**_r55, "status": _sp_stat55()})
        return True

    if path == "/api/hq/study":
        if not is_owner:
            handler._send_json({"ok": False, "error": "خطة المذاكرة للمالك فقط."}, 403)
            return True
        from zimil.brain.study_cycle import run_daily_cycle as _run55b
        from zimil.brain.study_cycle import set_override as _ov55b
        from zimil.brain.study_cycle import today_plan as _plan55b

        _act55 = str(body.get("action") or "")
        if _act55 == "add_topic":
            _ov55b(_plan55b()["date"], add_topics=[str(body.get("topic_ar") or "")])
        elif _act55 == "remove_topic":
            _ov55b(_plan55b()["date"], remove_topics=[str(body.get("topic_ar") or "")])
        elif _act55 == "run":
            _run55b(None)
        handler._send_json({"ok": True, "plan": _plan55b()})
        return True

    if path == "/api/hq/youtube":
        if not is_owner:
            handler._send_json({"ok": False, "error": "استوديو يوتيوب للمالك فقط."}, 403)
            return True
        from zimil.ops import youtube_studio as _yt54r

        _act54 = str(body.get("action") or "")
        if _act54 == "set_channel":
            _res54 = _yt54r.set_channel(str(body.get("name_ar") or ""),
                                        str(body.get("voice_notes_ar") or ""),
                                        body.get("sample_titles") or None)
        elif _act54 == "hooks":
            _res54 = _yt54r.hook_ideas(str(body.get("topic_ar") or ""), int(body.get("count") or 5))
        elif _act54 == "titles":
            _res54 = _yt54r.title_variants(str(body.get("topic_ar") or ""))
        elif _act54 == "weekly_plan":
            _res54 = _yt54r.weekly_plan(list(body.get("topics") or []))
        elif _act54 == "reply_draft":
            _res54 = _yt54r.reply_draft(str(body.get("comment_ar") or ""))
        elif _act54 == "retention":
            _res54 = _yt54r.retention_notes(str(body.get("analytics_ar") or ""))
        elif _act54 == "shorts":
            _res54 = _yt54r.shorts_plan(str(body.get("transcript_ar") or ""))
        else:
            _res54 = _yt54r.status()
        handler._send_json({"ok": True, "result": _res54, "status": _yt54r.status()})
        return True

    if path == "/api/command":
        # Record 62 (owner): live streaming for the Android overlay.
        # The native live ball posts {stream: true} (owner only):
        # unified intents still run first (same semantics + voice
        # gate); when no intent matches, the reply is generated with
        # TRUE token streaming and sent as SSE deltas so the overlay
        # can start speaking sentence-by-sentence while ZiMiL writes.
        # Plain JSON clients are completely unchanged.
        if bool(body.get("stream")) and is_owner:
            _cmd_text62 = str(body.get("command") or body.get("text") or "")
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-cache")
            handler.send_header("X-Accel-Buffering", "no")
            handler.end_headers()

            def _emit62(ev: str, data: dict[str, Any]) -> None:
                handler.wfile.write(_sse_packet(ev, data))
                handler.wfile.flush()

            try:
                _emit62("stage", {"state": "thinking"})
                _res62 = handle_unified_command(
                    _cmd_text62,
                    db_path=db_path,
                    channel=str(body.get("channel") or "live"),
                    user_id=uid,
                    is_owner=is_owner,
                    voice_verified=False if body.get("voice_command") else None,
                    session_key=str(body.get("open_id") or session_key),
                    surface=(str(body.get("surface") or "")
                             or ("ownerchat" if str(body.get("chat_id") or "").startswith("owner-") else "web")),
                )
                if _res62 is not None:
                    _rep62 = str(_res62.get("reply") or "")
                    if _rep62:
                        _emit62("delta", {"text": _rep62})
                    _emit62("done", {"ok": True, **_res62})
                    return True
                from tools.registry import ToolContext as _TC62

                _ctx62 = _TC62(
                    source="web-stream", allow_write=False,
                    memory_api=app_state.memory if is_owner else None,
                    chats_api=None, session_repo="", user_id=uid,
                    user_role="owner" if is_owner else "user",
                )

                def _delta62(text: str) -> None:
                    if text:
                        _emit62("delta", {"text": text})

                _gres62 = app_state.router.generate(
                    [{"role": "user", "content": _cmd_text62}], _cmd_text62, _ctx62,
                    allow_cache=True, stream_cb=_delta62,
                )
                _greply62 = enforce_public_privacy(str(_gres62.get("reply") or ""), is_owner=is_owner)
                _emit62("done", {
                    "ok": True, "command": "live-chat",
                    "channel": str(body.get("channel") or "live"),
                    "reply": _greply62,
                    "source": str(_gres62.get("source") or ""),
                })
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:
                try:
                    _emit62("error", {"error": str(exc)})
                except Exception:
                    pass
            return True
        cmd_res = handle_unified_command(
            str(body.get("command") or body.get("text") or ""),
            db_path=db_path,
            channel=str(body.get("channel") or "web"),
            user_id=uid,
            is_owner=is_owner,
            voice_verified=False if body.get("voice_command") else None,
            session_key=str(body.get("open_id") or session_key),
            surface=(str(body.get("surface") or "")
                     or ("ownerchat" if str(body.get("chat_id") or "").startswith("owner-") else "web")),
        )
        if cmd_res is None:
            handler._send_json({"ok": False, "error": "هذا ليس أمر / معروف. جرّب /help"}, 400)
            return True
        handler._send_json({"ok": True, **cmd_res})
        return True

    if path.startswith("/api/selfedit/"):
        if not is_owner:
            handler._send_json({"ok": False, "error": "كلمة سر التعديل للمالك بس."}, 403)
            return True
        from zimil.ops import selfedit_unlock as _seu

        _key57 = _seu.key_of(str(body.get("open_id") or session_key), uid)
        if path == "/api/selfedit/status":
            handler._send_json({"ok": True, **_seu.status(_key57)})
        elif path == "/api/selfedit/set":
            handler._send_json({
                "ok": False,
                "error_ar": "تغيير أو استعادة كلمة سر تعديل زميل يتم من Termux فقط: dooz rest edit chat. الويب مخصص لفتح الجلسة أو قفلها فقط.",
            }, 403)
        elif path == "/api/selfedit/unlock":
            _vr = _seu.verify_password(str(body.get("password") or ""), _key57)
            if not _vr.get("ok"):
                handler._send_json(_vr)
                return True
            _pend = _seu.pop_pending(_key57)
            _extra: dict[str, Any] = {}
            if _pend:
                _exec = handle_unified_command(
                    _pend, db_path=db_path, channel="web", user_id=uid,
                    is_owner=True, voice_verified=None, session_key=str(body.get("open_id") or session_key), surface="ownerchat")
                if _exec is not None:
                    _extra = {"pending_reply": _exec.get("reply"),
                              "pending_command": _exec.get("command")}
            handler._send_json({"ok": True,
                                "report_ar": "🔓 اتفتح تعديل النفس للجلسة دي. أي أمر تعديل بعد كده هيتنفذ على طول لحد ما تسجّل خروج أو تقفل التعديل.",
                                **_extra})
        elif path == "/api/selfedit/lock":
            handler._send_json(_seu.lock(_key57))
        elif path in ("/api/selfedit/reset-request", "/api/selfedit/reset-confirm"):
            # Owner-related password recovery is Termux-local only. Keep old
            # endpoints as explicit denials so stale clients cannot reset by email/web.
            handler._send_json({
                "ok": False,
                "error_ar": "استعادة كلمة سر تعديل زميل تتم محلياً من Termux فقط: dooz rest edit chat. لا يوجد استرجاع بالبريد أو من الويب.",
            }, 403)
        else:
            handler._send_json({"ok": False, "error": "مسار تعديل غير معروف."}, 404)
        return True

    if path == "/api/monthly-digest/build":
        if not is_owner:
            handler._send_json({"ok": False, "error": "التقرير الشهري للمالك فقط."}, 403)
            return True
        from zimil.ops.monthly_digest import build_monthly_digest as _md57r

        handler._send_json({"ok": True, **_md57r(
            year=int(body["year"]) if str(body.get("year") or "").isdigit() else None,
            month=int(body["month"]) if str(body.get("month") or "").isdigit() else None)})
        return True

    if path == "/api/lang/run":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تشغيل اللغات للمالك فقط."}, 403)
            return True
        from zimil.ops.lang_runner import available_languages as _alv57
        from zimil.ops.lang_runner import run_source as _run57

        if str(body.get("action") or "") == "list":
            handler._send_json({"ok": True, **_alv57()})
        else:
            handler._send_json(_run57(str(body.get("language") or "python"),
                                      str(body.get("source") or ""),
                                      args=list(body.get("args") or []) if isinstance(body.get("args"), list) else None))
        return True

    if path == "/api/comments/audit":
        if not is_owner:
            handler._send_json({"ok": False, "error": "فحص التعليقات للمالك فقط."}, 403)
            return True
        from zimil.ops.comment_audit import propose_cleanup as _ca57r

        handler._send_json({"ok": True, **_ca57r()})
        return True

    if path == "/api/cleanup/execute":
        if not is_owner:
            handler._send_json({"ok": False, "error": "التنظيف متاح للمالك فقط."}, 403)
            return True
        if not body.get("confirmed"):
            handler._send_json(preview_multi_cleanup(db_path))
            return True
        targets = body.get("targets") if isinstance(body.get("targets"), list) else None
        handler._send_json(execute_multi_cleanup(db_path, targets, summary_notes=str(body.get("summary_notes") or "تنظيف بموافقة المالك")))
        return True

    if path == "/api/arena/action":
        if not is_owner:
            handler._send_json({"ok": False, "error": "قرارات الميدان متاحة للمالك فقط."}, 403)
            return True
        try:
            res = record_arena_outcome(
                db_path,
                str(body.get("agent_id") or ""),
                str(body.get("action") or ""),
                str(body.get("reason") or ""),
                actor="owner",
                peer_votes=body.get("peer_votes") if isinstance(body.get("peer_votes"), dict) else None,
            )
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/tools/requests":
        if not is_owner:
            handler._send_json({"ok": False, "error": "صندوق الأدوات متاح للمالك فقط."}, 403)
            return True
        try:
            res = submit_tool_request(
                db_path,
                str(body.get("agent_id") or "trainer"),
                str(body.get("tool_name") or ""),
                str(body.get("why") or ""),
                free_alt=str(body.get("free_alt") or ""),
                install_cmd=str(body.get("install_cmd") or ""),
            )
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/tools/decide":
        if not is_owner:
            handler._send_json({"ok": False, "error": "الموافقة متاحة للمالك فقط."}, 403)
            return True
        try:
            res = decide_tool_request(db_path, int(body.get("id") or 0), bool(body.get("approve")), str(body.get("owner_note") or ""))
            handler._send_json(res)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/chat/stream":
        prompt = str(body.get("message") or body.get("prompt") or "").strip()
        if not prompt:
            handler._send_json({"ok": False, "error": "اكتب رسالتك أولاً."}, 400)
            return True
        from tools.registry import ToolContext

        route_plan = choose_provider_plan(db_path, prompt)
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("X-Accel-Buffering", "no")
        handler.end_headers()

        def emit(ev: str, data: dict[str, Any]) -> None:
            handler.wfile.write(_sse_packet(ev, data))
            handler.wfile.flush()

        try:
            emit("stage", {"state": "thinking", "route": route_plan})
            t0 = time.time()
            ctx = ToolContext(
                source="web-stream" if is_owner else "guest",
                allow_write=False,
                memory_api=app_state.memory if is_owner else None,
                chats_api=None,
                session_repo="",
                user_id=uid,
                user_role="owner" if is_owner else "user",
            )
            emit("stage", {"state": "reviewing"})
            _delta_count61 = {"n": 0}
            guarded = guard_identity_reply(prompt, uid, db_path, is_owner=is_owner)
            if guarded is not None:
                reply = guarded
                src = "privacy-shield"
                ms = 0
            else:
                # Record 61 (owner): TRUE token streaming for the
                # owner — deltas are emitted as the provider generates
                # them, and step/thinking events forward live too.
                # Guests keep the collected path: their reply is
                # privacy-enforced first, then sliced into deltas, so
                # raw model text never reaches a public surface.
                def _on_delta61(text: str) -> None:
                    if text:
                        _delta_count61["n"] += 1
                        emit("delta", {"text": text})

                def _on_event61(ev: str, data: dict[str, Any]) -> None:
                    if ev in ("step", "thinking"):
                        emit(ev, data)

                if is_owner:
                    emit("stage", {"state": "writing"})
                res = app_state.router.generate(
                    [{"role": "user", "content": prompt}], prompt, ctx,
                    allow_cache=True, event_cb=_on_event61,
                    stream_cb=_on_delta61 if is_owner else None,
                )
                ms = int((time.time() - t0) * 1000)
                src = str(res.get("source") or res.get("model") or route_plan["primary"]).split(":")[0]
                record_provider_call(db_path, src, ok=True, latency_ms=ms)
                reply = enforce_public_privacy(str(res.get("reply") or ""), is_owner=is_owner)

            if not is_owner or _delta_count61["n"] == 0:
                # Guests: privacy-enforced reply sliced into deltas.
                # Owner with ZERO live deltas (local/demo or cached
                # reply that never entered the model loop): slice the
                # final reply the same way so the bubble still fills.
                if not is_owner:
                    emit("stage", {"state": "writing"})
                words = reply.split(" ")
                step = max(1, min(6, len(words) // 16 or 1))
                for i in range(0, len(words), step):
                    chunk = " ".join(words[i:i + step]) + (" " if i + step < len(words) else "")
                    emit("delta", {"text": chunk})

            ev_res = evaluate_reply(prompt, reply)
            emit("eval", ev_res)
            emit("done", {"source": src, "latency_ms": ms, "reply": reply})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            try:
                emit("error", {"error": str(exc)})
            except Exception:
                pass
        return True

    return False
