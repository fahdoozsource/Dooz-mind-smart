"""ZiMiL v2.4.2 Modular Route Dispatcher (`v250_routes.py`):
Cleanly decoupled from `web_app.py` and `web_routes_hub.py` so editing one feature
never breaks any unrelated module.
Routes:
- `/api/decision/matrix` (GET/POST/DELETE) — Weighted Decision Matrix
- `/api/hypotheses` (GET/POST/DELETE) & `/api/hypotheses/resolve` — Hypothesis & Calibration Log
- `/api/reminders/sync` (GET), `/api/reminders` (POST/PATCH), `/api/reminders/alerts` (GET),
  `/api/reminders/feed.ics` (GET RFC 5545 live calendar), `/api/reminders/parse` (POST OCR helper)
- `/api/workspaces` (GET/POST), `/api/workspaces/activate` (POST)
- `/api/flashcards` (GET/POST/DELETE), `/api/flashcards/review` (POST)
- `/api/action-plan` (POST) — Voice transcript → prioritized action plan
- `/api/digest` (POST) — Safe link / text 5-bullet digest
- `/api/providers/health` (GET) — Live local quota/latency meter + Telegram link + tunnel mode
"""

from __future__ import annotations

from typing import Any

from zimil.brain.decision_lab import (
    add_hypothesis,
    compute_weighted_matrix,
    delete_decision_matrix,
    delete_hypothesis,
    list_decision_matrices,
    list_hypotheses_and_calibration,
    resolve_hypothesis,
    save_decision_matrix,
)
from zimil.memory.knowledge_tools import (
    activate_workspace,
    add_flashcard,
    create_workspace,
    delete_flashcard,
    digest_text_or_url,
    list_flashcards,
    list_workspaces,
    review_flashcard,
    voice_to_action_plan,
)
from zimil.providers.provider_health import get_provider_health_report
from zimil.memory.sync_reminders import (
    build_due_alerts,
    create_reminder,
    export_ics_feed,
    parse_invoice_due_date,
    sync_reminders_since,
    update_reminder,
)
from zimil.web.v260_routes import handle_v260_get, handle_v260_post


def handle_v250_get(handler: Any, app_state: Any, path: str, query: dict[str, list[str]], uid: str, is_owner: bool, session_key: str = "") -> bool:
    db_path = app_state.memory.db_path

    if path == "/api/decision/matrix":
        if not is_owner:
            handler._send_json({"ok": False, "error": "مصفوفة القرارات متاحة للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "items": list_decision_matrices(db_path, uid)})
        return True

    if path == "/api/hypotheses":
        if not is_owner:
            handler._send_json({"ok": False, "error": "سجل الفرضيات متاح للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, **list_hypotheses_and_calibration(db_path, uid)})
        return True

    if path == "/api/reminders/sync":
        if not is_owner:
            handler._send_json({"ok": False, "error": "التذكيرات متاحة للمالك فقط."}, 403)
            return True
        raw_v = (query.get("since_ver") or ["0"])[0]
        since_v = int(raw_v) if str(raw_v).isdigit() else 0
        inc_del = (query.get("include_deleted") or ["0"])[0] == "1"
        handler._send_json({"ok": True, **sync_reminders_since(db_path, uid, since_version=since_v, include_deleted=inc_del)})
        return True

    if path == "/api/reminders/alerts":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        mark = (query.get("mark_sent") or ["0"])[0] == "1"
        handler._send_json({"ok": True, "alerts": build_due_alerts(db_path, uid, mark_sent=mark)})
        return True

    if path == "/api/reminders/feed.ics":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        ics = export_ics_feed(db_path, uid).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/calendar; charset=utf-8")
        handler.send_header("Content-Disposition", 'inline; filename="zimil-reminders.ics"')
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", str(len(ics)))
        handler.end_headers()
        handler.wfile.write(ics)
        return True

    if path == "/api/workspaces":
        if not is_owner:
            handler._send_json({"ok": False, "error": "المساحات متاحة للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, "items": list_workspaces(db_path, uid)})
        return True

    if path == "/api/flashcards":
        if not is_owner:
            handler._send_json({"ok": False, "error": "بطاقات المراجعة متاحة للمالك فقط."}, 403)
            return True
        due_only = (query.get("due") or ["0"])[0] == "1"
        handler._send_json({"ok": True, **list_flashcards(db_path, uid, only_due=due_only)})
        return True

    if path == "/api/providers/health":
        if not is_owner:
            handler._send_json({"ok": False, "error": "لوحة الصحة متاحة للمالك فقط."}, 403)
            return True
        handler._send_json({"ok": True, **get_provider_health_report(db_path)})
        return True

    if handle_v260_get(handler, app_state, path, query, uid, is_owner, session_key=session_key):
        return True

    return False


def handle_v250_post(handler: Any, app_state: Any, path: str, body: dict[str, Any], uid: str, is_owner: bool, session_key: str = "") -> bool:
    db_path = app_state.memory.db_path

    if path == "/api/decision/matrix":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            criteria = body.get("criteria") or []
            options = body.get("options") or []
            if bool(body.get("preview_only")):
                res = compute_weighted_matrix(criteria, options)
            else:
                res = save_decision_matrix(db_path, uid, str(body.get("title") or ""), criteria, options)
            handler._send_json({"ok": True, **res})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/hypotheses":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            it = add_hypothesis(
                db_path, uid,
                statement=str(body.get("statement") or ""),
                reason=str(body.get("reason") or ""),
                confidence_pct=int(body.get("confidence_pct") or 60),
                review_date=str(body.get("review_date") or ""),
                domain=str(body.get("domain") or "general"),
            )
            handler._send_json({"ok": True, "item": it, **list_hypotheses_and_calibration(db_path, uid)})
        except (ValueError, TypeError) as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/hypotheses/resolve":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            raw_id = body.get("id")
            if not str(raw_id).isdigit():
                raise ValueError("معرّف الفرضية غير صالح.")
            it = resolve_hypothesis(db_path, uid, int(raw_id), str(body.get("outcome") or ""), str(body.get("actual_note") or ""))
            if not it:
                handler._send_json({"ok": False, "error": "الفرضية غير موجودة."}, 404)
                return True
            handler._send_json({"ok": True, "item": it, **list_hypotheses_and_calibration(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/reminders":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            rem_uid = str(body.get("uid") or "").strip()
            if rem_uid:
                ev = body.get("expected_version")
                exp_v = int(ev) if ev is not None and str(ev).isdigit() else None
                res = update_reminder(db_path, uid, rem_uid, body, source_channel=str(body.get("source_channel") or "web"), expected_version=exp_v)
                status_code = 409 if res.get("conflict") else 200
                handler._send_json({"ok": not res.get("conflict"), **res, **sync_reminders_since(db_path, uid)}, status_code)
            else:
                it = create_reminder(
                    db_path, uid,
                    title=str(body.get("title") or ""),
                    due_date=str(body.get("due_date") or ""),
                    due_time=str(body.get("due_time") or "09:00"),
                    amount=str(body.get("amount") or ""),
                    category=str(body.get("category") or "general"),
                    notes=str(body.get("notes") or ""),
                    channels=str(body.get("channels") or "web,pwa,telegram,calendar"),
                    source_channel=str(body.get("source_channel") or "web"),
                )
                handler._send_json({"ok": True, "item": it, **sync_reminders_since(db_path, uid)})
        except KeyError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 404)
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/reminders/parse":
        handler._send_json({"ok": True, **parse_invoice_due_date(str(body.get("text") or ""))})
        return True

    if path == "/api/workspaces":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            it = create_workspace(db_path, uid, str(body.get("name") or ""), str(body.get("color") or "#4f9cff"), str(body.get("description") or ""))
            handler._send_json({"ok": True, "item": it, "items": list_workspaces(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/workspaces/activate":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = str(body.get("id") or "")
        if not raw_id.isdigit():
            handler._send_json({"ok": False, "error": "معرّف المساحة غير صالح."}, 400)
            return True
        it = activate_workspace(db_path, uid, int(raw_id))
        handler._send_json({"ok": bool(it), "active": it, "items": list_workspaces(db_path, uid)}, 200 if it else 404)
        return True

    if path == "/api/flashcards":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        try:
            it = add_flashcard(db_path, uid, str(body.get("front") or ""), str(body.get("back") or ""), str(body.get("domain") or "general"))
            handler._send_json({"ok": True, "item": it, **list_flashcards(db_path, uid)})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/flashcards/review":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        raw_id = str(body.get("id") or "")
        if not raw_id.isdigit():
            handler._send_json({"ok": False, "error": "معرّف البطاقة غير صالح."}, 400)
            return True
        it = review_flashcard(db_path, uid, int(raw_id), str(body.get("quality") or "good"))
        handler._send_json({"ok": bool(it), "item": it, **list_flashcards(db_path, uid)}, 200 if it else 404)
        return True

    if path == "/api/action-plan":
        try:
            handler._send_json({"ok": True, **voice_to_action_plan(str(body.get("text") or ""))})
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/digest":
        try:
            handler._send_json({"ok": True, **digest_text_or_url(str(body.get("text") or ""), str(body.get("url") or ""))})
        except Exception as exc:
            handler._send_json({"ok": False, "error": f"تعذر التلخيص: {exc}"}, 400)
        return True

    if handle_v260_post(handler, app_state, path, body, uid, is_owner, session_key=session_key):
        return True

    return False


def handle_v250_delete(handler: Any, app_state: Any, path: str, query: dict[str, list[str]], uid: str, is_owner: bool, session_key: str = "") -> bool:
    db_path = app_state.memory.db_path
    if path == "/api/decision/matrix":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        rid = (query.get("id") or [""])[0]
        if not rid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        ok = delete_decision_matrix(db_path, uid, int(rid))
        handler._send_json({"ok": ok, "items": list_decision_matrices(db_path, uid)}, 200 if ok else 404)
        return True

    if path == "/api/hypotheses":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        rid = (query.get("id") or [""])[0]
        if not rid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        ok = delete_hypothesis(db_path, uid, int(rid))
        handler._send_json({"ok": ok, **list_hypotheses_and_calibration(db_path, uid)}, 200 if ok else 404)
        return True

    if path == "/api/reminders":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        rem_uid = (query.get("uid") or [""])[0].strip()
        if not rem_uid:
            handler._send_json({"ok": False, "error": "معرّف التذكير مطلوب."}, 400)
            return True
        try:
            res = update_reminder(db_path, uid, rem_uid, {"status": "deleted"}, source_channel="web")
            handler._send_json({"ok": True, **res, **sync_reminders_since(db_path, uid)})
        except KeyError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 404)
        return True

    if path == "/api/flashcards":
        if not is_owner:
            handler._send_json({"ok": False, "error": "متاح للمالك فقط."}, 403)
            return True
        rid = (query.get("id") or [""])[0]
        if not rid.isdigit():
            handler._send_json({"ok": False, "error": "معرّف غير صالح."}, 400)
            return True
        ok = delete_flashcard(db_path, uid, int(rid))
        handler._send_json({"ok": ok, **list_flashcards(db_path, uid)}, 200 if ok else 404)
        return True

    return False
