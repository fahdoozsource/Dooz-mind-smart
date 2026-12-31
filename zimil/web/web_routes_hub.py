"""ZiMiL v2.4.1 Modular Route Dispatcher (`web_routes_hub.py`).
Extracted from legacy `web_app.py` to keep `web_app.py` smaller, cleaner, and easier to maintain.
Handles:
- Goals, Hub Packs, Starter & Shared Brain, Auto-Sync, Anonymous Analytics
- 3 Coaches (Partner + QR, Interview 20 fields, Calm Habits)
- «حلّلني» (Analyze-Me) sessions & style link
- Phone Permissions & Intents, Brain Pack export/import
- v2.4.1 Toolkit: Daily Brief (`/api/brief`), Local OCR (`/api/ocr`), ATS Fit (`/api/ats/check`),
  Offline Favorites (`/api/favorites`), and Local Logic & Forward-Chaining Brain (`/api/logic/*`)
"""

from __future__ import annotations

import json
import urllib.parse
from typing import Any

from zimil.knowledge.analyze_me import (
    ANALYZER_SELF_UPGRADES,
    delete_analysis_session,
    export_starter_brain_bundle,
    get_progress_timeline,
    get_user_style_profile,
    list_analysis_sessions,
    set_agent_style_link,
    start_analysis_session,
    submit_analysis_answer,
)
from zimil.knowledge.coaches_hub import (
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
from zimil.brain.goal_hub import (
    advance_goal_step,
    create_goal_plan,
    delete_goal_plan,
    install_hub_pack,
    list_goal_plans,
    list_hub_packs,
    vote_hub_pack,
)
from zimil.core.privacy_packs import export_brain_pack, import_brain_pack
from zimil.brain.logic_brain import (
    add_concept_edge,
    add_logic_fact,
    add_logic_rule,
    analyze_problem_locally,
    check_rule_contradictions,
    delete_logic_rule,
    list_concept_edges,
    list_logic_knowledge,
    predict_next_action,
    record_user_pattern,
)
from zimil.ops.phone_actions import (
    execute_phone_intent,
    list_phone_permissions,
    set_phone_permission,
)
from zimil.memory.router_memory import sanitize_output
from zimil.brain.shared_brain import (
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
from zimil.studio.v241_toolkit import (
    add_favorite,
    build_daily_brief,
    check_ats_fit,
    delete_favorite,
    list_favorites,
    run_local_ocr,
)
from zimil.web.v250_routes import handle_v250_delete, handle_v250_get, handle_v250_post


def handle_hub_get(handler: Any, app_state: Any, path: str, query: dict[str, list[str]], uid: str, is_owner: bool, session_key: str = "") -> bool:
    """Handle modular GET routes. Returns True if handled."""
    db_path = app_state.memory.db_path

    if path == "/api/goals":
        if not is_owner:
            handler._send_json({"ok": False, "error": "محرك الأهداف متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "items": list_goal_plans(db_path)})
        return True

    if path == "/api/hub/packs":
        handler._send_json({"ok": True, "items": list_hub_packs(db_path, user_id=uid)})
        return True

    if path == "/api/brain/starter":
        handler._send_json({"ok": True, **export_starter_brain_bundle(db_path)})
        return True

    if path == "/api/brain/shared":
        q_sb = (query.get("q") or [""])[0].strip()
        items_sb = (
            query_shared_brain(db_path, q_sb, limit=20)
            if q_sb
            else list_shared_entries(db_path, status="all", include_pending=is_owner, limit=50)
        )
        handler._send_json({"ok": True, "items": items_sb, "is_owner": is_owner})
        return True

    if path == "/api/coaches/partner":
        handler._send_json({"ok": True, "items": list_partner_sessions(db_path, uid)})
        return True

    if path == "/api/coaches/partner/qr":
        code_q = (query.get("code") or [""])[0].strip().upper()
        host_hdr = str(handler.headers.get("Host") or "127.0.0.1:8080")
        scheme = "https" if (handler.headers.get("X-Forwarded-Proto") == "https") else "http"
        join_url = f"{scheme}://{host_hdr}/coaches?join={urllib.parse.quote(code_q)}"
        handler._send_json(render_partner_qr_svg(join_url))
        return True

    if path == "/api/analytics/summary":
        handler._send_json({"ok": True, **get_anonymous_analytics(db_path)})
        return True

    if path == "/api/coaches/interview":
        handler._send_json({
            "ok": True,
            "fields": list_interview_fields(),
            "items": list_interview_sessions(db_path, uid),
        })
        return True

    if path == "/api/coaches/habits":
        handler._send_json({"ok": True, **get_habit_dashboard(db_path, uid)})
        return True

    if path == "/api/analyze/sessions":
        if not is_owner:
            handler._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
            return True
        handler._send_json({
            "ok": True,
            "items": list_analysis_sessions(db_path, owner_id=uid),
            "progress": get_progress_timeline(db_path, owner_id=uid),
            "style_profile": get_user_style_profile(db_path, owner_id=uid),
            "self_upgrades": ANALYZER_SELF_UPGRADES,
        })
        return True

    if path == "/api/phone/permissions":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إدارة أذونات الهاتف متاحة للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "items": list_phone_permissions(db_path, owner_id=uid)})
        return True

    if path == "/api/brain/pack/export":
        tag_q = (query.get("tag") or [""])[0]
        pack = export_brain_pack(app_state.memory, db_path, tag=tag_q)
        raw = json.dumps(pack, ensure_ascii=False, indent=2).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Disposition", 'attachment; filename="zimil-brain-pack.json"')
        handler.send_header("Content-Length", str(len(raw)))
        handler._security_headers()
        handler.end_headers()
        handler._safe_write(raw)
        return True

    # ── v2.4.1 Toolkit & Logic Brain GET ─────────────────────────────────────
    if path == "/api/brief":
        if not is_owner:
            handler._send_json({"ok": False, "error": "الملخص اليومي خاص بجهازك فقط."}, 403)
            return True
        handler._send_json({"ok": True, **build_daily_brief(db_path, uid)})
        return True

    if path == "/api/favorites":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المفضلة خاصة بجهازك فقط."}, 403)
            return True
        ftag = (query.get("tag") or [""])[0]
        fq = (query.get("q") or [""])[0]
        handler._send_json({"ok": True, "items": list_favorites(db_path, uid, tag=ftag, query=fq)})
        return True

    if path == "/api/logic/knowledge":
        handler._send_json({"ok": True, **list_logic_knowledge(db_path, uid)})
        return True

    if path == "/api/logic/graph":
        handler._send_json({"ok": True, "edges": list_concept_edges(db_path, uid)})
        return True

    if path == "/api/logic/predict":
        pkey = (query.get("key") or [""])[0].strip()
        handler._send_json({"ok": True, **predict_next_action(db_path, uid, pattern_key=pkey)})
        return True

    if handle_v250_get(handler, app_state, path, query, uid, is_owner, session_key=session_key):
        return True

    return False


def handle_hub_post(handler: Any, app_state: Any, path: str, body: dict[str, Any], uid: str, is_owner: bool, session_key: str = "") -> bool:
    """Handle modular POST routes. Returns True if handled."""
    db_path = app_state.memory.db_path

    if path == "/api/brain/pack/import":
        if not is_owner:
            handler._send_json({"ok": False, "error": "استيراد حزم المعرفة متاح للمالك فقط."}, 403)
            return True
        try:
            handler._send_json(import_brain_pack(app_state.memory, db_path, body))
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/goals":
        if not is_owner:
            handler._send_json({"ok": False, "error": "محرك الأهداف متاح للمالك فقط."}, 403)
            return True
        try:
            created = create_goal_plan(db_path, str(body.get("goal") or ""), owner_id=uid)
            handler._send_json({"ok": True, "item": created, "items": list_goal_plans(db_path)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/goals/advance":
        if not is_owner:
            handler._send_json({"ok": False, "error": "اعتماد خطوات الأهداف متاح للمالك فقط."}, 403)
            return True
        raw_gid = str(body.get("id") or "")
        if not raw_gid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف الهدف غير صالح."}, 400)
            return True
        try:
            adv = advance_goal_step(db_path, int(raw_gid), approve=bool(body.get("approve")), note=str(body.get("note") or ""))
            handler._send_json(adv)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 404)
        return True

    if path == "/api/hub/packs/vote":
        try:
            vres = vote_hub_pack(db_path, str(body.get("id") or ""), user_id=uid)
            handler._send_json({**vres, "items": list_hub_packs(db_path, user_id=uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/hub/packs/install":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تثبيت حزم المعرفة متاح للمالك فقط."}, 403)
            return True
        try:
            handler._send_json(install_hub_pack(app_state.memory, db_path, str(body.get("id") or "")))
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/phone/permissions":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تعديل أذونات الهاتف متاح للمالك فقط."}, 403)
            return True
        try:
            handler._send_json(set_phone_permission(db_path, uid, str(body.get("scope") or ""), str(body.get("status") or "")))
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/phone/intent":
        if not is_owner:
            handler._send_json({"ok": False, "error": "أوامر الهاتف متاحة للمالك فقط."}, 403)
            return True
        handler._send_json(execute_phone_intent(db_path, uid, str(body.get("text") or ""), dry_run=bool(body.get("dry_run"))))
        return True

    if path == "/api/analyze/start":
        if not is_owner:
            handler._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
            return True
        record_topic_hit(db_path, "analyze_me")
        sess = start_analysis_session(db_path, owner_id=uid, mode=str(body.get("mode") or "chat"), camera_opt_in=bool(body.get("camera_opt_in")))
        handler._send_json({"ok": True, "session": sess})
        return True

    if path == "/api/analyze/answer":
        if not is_owner:
            handler._send_json({"ok": False, "error": "جلسات حلّلني خاصة بجهازك فقط."}, 403)
            return True
        raw_sid = str(body.get("id") or "")
        if not raw_sid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف الجلسة غير صالح."}, 400)
            return True
        try:
            sess = submit_analysis_answer(
                db_path, owner_id=uid, session_id=int(raw_sid),
                answer_text=str(body.get("answer") or ""),
                speech_metrics=body.get("speech_metrics") if isinstance(body.get("speech_metrics"), dict) else None,
                interrupted=bool(body.get("interrupted")),
            )
            handler._send_json({"ok": True, "session": sess})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/analyze/link":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "style_profile": set_agent_style_link(db_path, uid, bool(body.get("linked", True)))})
        return True

    if path == "/api/brain/shared/contribute":
        try:
            res_sb = submit_shared_entry(
                db_path,
                question=str(body.get("question") or ""),
                answer=str(body.get("answer") or ""),
                topic=str(body.get("topic") or "general"),
                auto_verify=is_owner and bool(body.get("auto_verify")),
            )
            handler._send_json({"ok": True, **res_sb})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/brain/shared/review":
        if not is_owner:
            handler._send_json({"ok": False, "error": "اعتماد المعرفة المشتركة متاح للمالك فقط."}, 403)
            return True
        raw_eid = str(body.get("id") or "")
        if not raw_eid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        rev = review_shared_entry(db_path, int(raw_eid), str(body.get("decision") or "approve"))
        handler._send_json({"ok": rev is not None, "entry": rev}, status=200 if rev else 404)
        return True

    if path == "/api/brain/shared/vote":
        raw_eid = str(body.get("id") or "")
        if not raw_eid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        voted = vote_shared_entry(db_path, int(raw_eid))
        handler._send_json({"ok": voted is not None, "entry": voted}, status=200 if voted else 404)
        return True

    if path == "/api/brain/shared/sync-merge":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المزامنة متاحة للمالك فقط."}, 403)
            return True
        entries_in = body.get("entries") if isinstance(body.get("entries"), list) else []
        handler._send_json({"ok": True, **merge_remote_starter_entries(db_path, entries_in)})
        return True

    if path == "/api/brain/shared/pull-url":
        if not is_owner:
            handler._send_json({"ok": False, "error": "سحب التحديثات متاح للمالك فقط."}, 403)
            return True
        try:
            handler._send_json(pull_remote_starter_bundle(db_path, str(body.get("url") or "")))
        except Exception as exc:
            handler._send_json({"ok": False, "error": sanitize_output(str(exc))}, 400)
        return True

    if path == "/api/coaches/partner/create":
        record_topic_hit(db_path, "partner")
        ps = create_partner_session(db_path, uid, creator_name=str(body.get("name") or "أنا"), title=str(body.get("title") or "توافق شراكة"))
        handler._send_json({"ok": True, "session": ps})
        return True

    if path == "/api/coaches/partner/join":
        try:
            ps = join_partner_session(db_path, uid, invite_code=str(body.get("invite_code") or ""), partner_name=str(body.get("name") or "الشريك"))
            handler._send_json({"ok": True, "session": ps})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/coaches/partner/answer":
        try:
            ps = submit_partner_answer(db_path, uid, invite_code=str(body.get("invite_code") or ""), answer_text=str(body.get("answer") or ""))
            handler._send_json({"ok": True, "session": ps})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/coaches/partner/consent":
        try:
            ps = set_partner_raw_consent(db_path, uid, invite_code=str(body.get("invite_code") or ""), allow=bool(body.get("allow")))
            handler._send_json({"ok": True, "session": ps})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/coaches/interview/start":
        record_topic_hit(db_path, "interview")
        ivs = start_interview_session(
            db_path, uid,
            field_key=str(body.get("field_key") or "general"),
            target_role=str(body.get("target_role") or ""),
            candidate_name=str(body.get("candidate_name") or ""),
        )
        handler._send_json({"ok": True, "session": ivs})
        return True

    if path == "/api/coaches/interview/answer":
        raw_iid = str(body.get("id") or "")
        if not raw_iid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        try:
            ivs = submit_interview_answer(
                db_path, uid, int(raw_iid),
                answer_text=str(body.get("answer") or ""),
                speech_metrics=body.get("speech_metrics") if isinstance(body.get("speech_metrics"), dict) else None,
                interrupted=bool(body.get("interrupted")),
            )
            handler._send_json({"ok": True, "session": ivs})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/coaches/habits/save":
        dash = save_habit_profile(
            db_path, uid,
            chronotype=str(body.get("chronotype") or "balanced"),
            habits=body.get("habits") if isinstance(body.get("habits"), list) else [],
        )
        handler._send_json({"ok": True, **dash})
        return True

    if path == "/api/coaches/habits/toggle":
        record_topic_hit(db_path, "habits")
        dash = toggle_habit_today(db_path, uid, str(body.get("habit_id") or ""))
        handler._send_json({"ok": True, **dash})
        return True

    # ── v2.4.1 Toolkit & Logic Brain POST ────────────────────────────────────
    if path == "/api/ocr":
        if not is_owner:
            handler._send_json({"ok": False, "error": "قارئ الصور متاح للمالك فقط."}, 403)
            return True
        record_topic_hit(db_path, "ocr")
        res_ocr = run_local_ocr(str(body.get("image_b64") or ""), lang=str(body.get("lang") or "ara+eng"))
        handler._send_json(res_ocr, status=200 if res_ocr.get("ok") else 400)
        return True

    if path == "/api/ats/check":
        record_topic_hit(db_path, "ats_check")
        try:
            handler._send_json({"ok": True, **check_ats_fit(str(body.get("job_text") or ""), str(body.get("cv_text") or ""))})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/favorites":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المفضلة خاصة بجهازك فقط."}, 403)
            return True
        try:
            item = add_favorite(
                db_path, uid,
                title=str(body.get("title") or ""),
                content=str(body.get("content") or ""),
                tag=str(body.get("tag") or "مرجع"),
                source=str(body.get("source") or "manual"),
            )
            handler._send_json({"ok": True, "item": item, "items": list_favorites(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/logic/analyze":
        record_topic_hit(db_path, "logic_lab")
        try:
            handler._send_json({"ok": True, **analyze_problem_locally(db_path, uid, str(body.get("question") or ""))})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/logic/rule":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إضافة قواعد المنطق متاحة للمالك فقط."}, 403)
            return True
        try:
            r = add_logic_rule(
                db_path, uid,
                title=str(body.get("title") or ""),
                conditions=str(body.get("conditions") or ""),
                conclusion=str(body.get("conclusion") or ""),
                advice=str(body.get("advice") or ""),
                domain=str(body.get("domain") or "general"),
                force=bool(body.get("force")),
            )
            handler._send_json({"ok": True, "rule": r, **list_logic_knowledge(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/logic/check-conflicts":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        handler._send_json({
            "ok": True,
            **check_rule_contradictions(db_path, uid, str(body.get("conditions") or ""), str(body.get("conclusion") or "")),
        })
        return True

    if path == "/api/logic/edge":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إضافة علاقات السبب والنتيجة متاحة للمالك فقط."}, 403)
            return True
        try:
            ed = add_concept_edge(
                db_path, uid,
                cause=str(body.get("cause") or ""),
                effect=str(body.get("effect") or ""),
                domain=str(body.get("domain") or "general"),
                note=str(body.get("note") or ""),
            )
            handler._send_json({"ok": True, "edge": ed, "edges": list_concept_edges(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/logic/feedback":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        verdict = str(body.get("verdict") or "ok").strip()
        pkey = str(body.get("pattern_key") or "reply_style").strip()
        note = str(body.get("note") or "").strip()
        rec = record_user_pattern(
            db_path, uid,
            pattern_key=pkey,
            outcome_label=note if note else verdict,
            matched=(verdict == "approved"),
        )
        handler._send_json({"ok": True, "pattern": rec})
        return True

    if path == "/api/logic/fact":
        if not is_owner:
            handler._send_json({"ok": False, "error": "إضافة الحقائق متاحة للمالك فقط."}, 403)
            return True
        try:
            f = add_logic_fact(db_path, uid, str(body.get("fact") or ""), domain=str(body.get("domain") or "general"))
            handler._send_json({"ok": True, "fact": f, **list_logic_knowledge(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if handle_v250_post(handler, app_state, path, body, uid, is_owner, session_key=session_key):
        return True

    return False


def handle_hub_delete(handler: Any, app_state: Any, path: str, query: dict[str, list[str]], uid: str, is_owner: bool, session_key: str = "") -> bool:
    """Handle modular DELETE routes. Returns True if handled."""
    db_path = app_state.memory.db_path

    if path == "/api/goals":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = (query.get("id") or [""])[0]
        if not raw_id.isdigit():
            handler._send_json({"error": "معرّف غير صالح."}, 400)
            return True
        ok_del = delete_goal_plan(db_path, int(raw_id))
        handler._send_json({"ok": ok_del, "items": list_goal_plans(db_path)}, status=200 if ok_del else 404)
        return True

    if path == "/api/analyze/session":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = (query.get("id") or [""])[0]
        if not raw_id.isdigit():
            handler._send_json({"error": "معرّف غير صالح."}, 400)
            return True
        ok_del = delete_analysis_session(db_path, uid, int(raw_id))
        handler._send_json({"ok": ok_del}, status=200 if ok_del else 404)
        return True

    if path == "/api/coaches/partner":
        code_del = (query.get("invite_code") or [""])[0].strip()
        if not code_del:
            handler._send_json({"error": "كود الدعوة مطلوب."}, 400)
            return True
        ok_pdel = delete_partner_session(db_path, uid, code_del)
        handler._send_json({"ok": ok_pdel}, status=200 if ok_pdel else 404)
        return True

    if path == "/api/favorites":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = (query.get("id") or [""])[0]
        if not raw_id.isdigit():
            handler._send_json({"error": "معرّف غير صالح."}, 400)
            return True
        ok_f = delete_favorite(db_path, uid, int(raw_id))
        handler._send_json({"ok": ok_f, "items": list_favorites(db_path, uid)}, status=200 if ok_f else 404)
        return True

    if path == "/api/logic/rule":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = (query.get("id") or [""])[0]
        if not raw_id.isdigit():
            handler._send_json({"error": "معرّف غير صالح."}, 400)
            return True
        ok_r = delete_logic_rule(db_path, uid, int(raw_id))
        handler._send_json({"ok": ok_r, **list_logic_knowledge(db_path, uid)}, status=200 if ok_r else 404)
        return True

    if handle_v250_delete(handler, app_state, path, query, uid, is_owner, session_key=session_key):
        return True

    return False
