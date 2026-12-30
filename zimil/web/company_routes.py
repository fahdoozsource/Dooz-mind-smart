"""Record 46 (owner file-split plan, step 1 — safe connected part):
all company-room routes live here instead of inside the giant
web_app.py, so each file stays focused and nothing gets lost:

  GET   /api/company/status          snapshot (owner sees evaluations)
  GET   /api/company/3d/status       Sculta 3D office build status
  GET   /api/company/requests        agent → owner pending requests
  GET   /api/company/harmony         40-agent harmony board
  POST  /api/company/record          record a real employee result
  POST  /api/company/task            set an employee's live task (+ key harmony)
  POST  /api/company/request         raise a request to the owner
  POST  /api/company/request/decide  owner approves («كمّل») or corrects («عدّل»)
  POST  /api/company/3d/build        build/rebuild the Sculta office
  POST  /api/company/3d/design       plain-words design edits → rebuild
  POST  /api/company/place           Record 51: move an agent (desk/sandbox/meeting/rest)
  GET   /api/company/3d/layout       Record 51: owner drag-move offsets
  POST  /api/company/3d/layout       Record 51: save drag-move offsets (owner)
  POST  /api/company/harmony/plan    captain's assignment plan for a task
  POST  /api/company/harmony/fix     reviewer logs a teammate fix

web_app.py delegates every /api/company/* path here (thin, one place).
"""

from __future__ import annotations

from typing import Any


def handle_company_get(handler: Any, path: str, *, is_owner: bool) -> bool:
    if path == "/api/company/status":
        from zimil.ops import company as _company

        snap = _company.snapshot()
        if not is_owner:
            for emp in snap.get("employees") or []:
                emp["score"] = None
                emp["promotions"] = []
                emp["penalties"] = []
        handler._send_json({"ok": True, "owner": bool(is_owner), "company": snap})
        return True

    if path == "/api/company/3d/status":
        from zimil.ops import company3d as _company3d

        handler._send_json({"ok": True, "owner": bool(is_owner),
                            "company3d": _company3d.status()})
        return True

    if path == "/api/company/requests":
        from zimil.ops import company as _company

        handler._send_json({"ok": True, "owner": bool(is_owner),
                            "requests": _company.list_requests(only_pending=is_owner)})
        return True

    if path == "/api/company/harmony":
        from zimil.ops import harmony as _harmony

        handler._send_json({"ok": True, "owner": bool(is_owner),
                            "harmony": _harmony.status()})
        return True

    # -- Record 47: agent ↔ agent comms log + live load board (owner) --
    if path == "/api/company/comms":
        from zimil.ops import company as _company

        handler._send_json({"ok": True, "owner": bool(is_owner),
                            "comms": _company.list_comms()})
        return True

    if path == "/api/company/3d/layout":
        from zimil.ops import company3d as _company3d

        handler._send_json({"ok": True, "moves": _company3d.load_layout()})
        return True

    if path == "/api/company/load":
        from zimil.ops import harmony as _harmony

        handler._send_json({"ok": True, "owner": bool(is_owner),
                            "load": _harmony.load_report()})
        return True

    return False


def handle_company_post(handler: Any, path: str, body: dict[str, Any], *,
                        is_owner: bool) -> bool:
    if path == "/api/company/record":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تسجيل نتائج الموظفين للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company

        res = _company.record_result(
            str(body.get("agent_id") or ""),
            success=bool(body.get("success")),
            task_title=str(body.get("task_title") or ""),
            penalty_note=str(body.get("penalty_note") or ""))
        handler._send_json({"ok": bool(res.get("ok")), "result": res,
                            "company": _company.snapshot()})
        return True

    if path == "/api/company/task":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تعيين مهام الموظفين للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company
        from zimil.ops import harmony as _harmony

        agent_id = str(body.get("agent_id") or "").strip().lower()
        task = str(body.get("task") or "")[:200]
        if not agent_id:
            handler._send_json({"ok": False, "error": "اختار الموظف الأول."}, 400)
            return True
        # Record 47: simultaneous task queue (load-balancing input)
        action = str(body.get("action") or "start")
        if action == "add" and task:
            r = _company.add_task(agent_id, task)
            handler._send_json({"ok": True, "agent_id": agent_id, **r,
                                "report_ar": f"📋 «{agent_id}» بقى عنده {r['active_count']} مهام متزامنة (آخرها: {task})."})
            return True
        if action == "clear":
            _company.clear_current(agent_id)
            handler._send_json({"ok": True, "agent_id": agent_id,
                                "report_ar": f"✅ «{agent_id}» خلّص مهامه الحالية."})
            return True
        _company.set_current(agent_id, task)
        key = _harmony.suggest_key_slot(agent_id)
        handler._send_json({"ok": True, "agent_id": agent_id, "task": task,
                            "key_slot": key["slot"],
                            "report_ar": f"تم: «{agent_id}» بيشتغل دلوقتي على: {task} (مفتاح النموذج بالتناوب: {key['slot']})."})
        return True

    # Record 47: an employee walks to another's desk and asks (visible comms)
    if path == "/api/company/ask":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تواصل الوكلاء للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company

        res = _company.ask_agent(str(body.get("from_id") or ""),
                                 str(body.get("to_id") or ""),
                                 text_ar=str(body.get("text_ar") or "محتاج مساعدة في مهمتي الحالية."))
        handler._send_json({"ok": bool(res.get("ok")), **res},
                           200 if res.get("ok") else 400)
        return True

    if path == "/api/company/rebalance":
        if not is_owner:
            handler._send_json({"ok": False, "error": "موازنة الأحمال للمالك فقط."}, 403)
            return True
        from zimil.ops import harmony as _harmony

        handler._send_json({"ok": True, "rebalance": _harmony.rebalance()})
        return True

    if path == "/api/company/request":
        if not is_owner:
            handler._send_json({"ok": False, "error": "رفع طلب رسمي للمالك من غرفة الشركة للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company

        req = _company.raise_request(
            str(body.get("agent_id") or ""),
            title_ar=str(body.get("title_ar") or "طلب مراجعة"),
            detail_ar=str(body.get("detail_ar") or ""),
            kind=str(body.get("kind") or "review"))
        handler._send_json({"ok": True, "request": req})
        return True

    if path == "/api/company/request/decide":
        if not is_owner:
            handler._send_json({"ok": False, "error": "قرارات طلبات الموظفين للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company

        res = _company.decide_request(
            str(body.get("id") or ""),
            approve=bool(body.get("approve")),
            note_ar=str(body.get("note_ar") or ""))
        handler._send_json({"ok": bool(res.get("ok")), **res},
                           200 if res.get("ok") else 404)
        return True

    if path == "/api/company/3d/build":
        if not is_owner:
            handler._send_json({"ok": False, "error": "بناء الشركة ثلاثية الأبعاد للمالك فقط."}, 403)
            return True
        from zimil.ops import company3d as _company3d

        res = _company3d.build_office()
        handler._send_json({"ok": bool(res.get("ok")), "company3d": res})
        return True

    if path == "/api/company/3d/design":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تعديل تصميم الشركة ثلاثية الأبعاد للمالك فقط."}, 403)
            return True
        from zimil.ops import company3d as _company3d

        applied = _company3d.apply_design_instruction(str(body.get("instruction_ar") or ""))
        if applied.get("changed"):
            built = _company3d.build_office()
            applied["company3d"] = built
            applied["report_ar"] = applied["report_ar"] + (
                " ✅ المكتب اتبنى بالتصميم الجديد." if built.get("available")
                else " (البناء ما كملش: " + str(built.get("error_ar") or "")[:160] + ")")
        handler._send_json({"ok": True, **applied})
        return True

    # Record 51: live places — walk an agent to the sandbox/meeting/rest
    # or back to his desk, with the reason shown above his head in 3D.
    if path == "/api/company/place":
        if not is_owner:
            handler._send_json({"ok": False, "error": "نقل الوكلاء في الشركة للمالك فقط."}, 403)
            return True
        from zimil.ops import company as _company

        res = _company.set_agent_place(
            str(body.get("agent_id") or ""),
            str(body.get("place") or "desk"),
            assistant=bool(body.get("assistant")),
            profile=str(body.get("profile") or ""),
            reason_ar=str(body.get("reason_ar") or ""))
        handler._send_json({"ok": bool(res.get("ok")), **res,
                            "company": _company.snapshot()},
                           200 if res.get("ok") else 400)
        return True

    # Record 51: drag-to-move furniture — offsets are viewer units (mm),
    # applied live by the 3D scene and persisted here (owner only).
    if path == "/api/company/3d/layout":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تحريك أثاث الشركة للمالك فقط."}, 403)
            return True
        from zimil.ops import company3d as _company3d

        moves = body.get("moves") if isinstance(body.get("moves"), dict) else {}
        saved = _company3d.save_layout(moves)
        handler._send_json({"ok": True, "moves": saved,
                            "report_ar": "✅ اتحفظت أماكن القطع الجديدة — هتفضل مكانها في المشهد على أي جهاز تفتحه منه."})
        return True

    if path == "/api/company/harmony/plan":
        from zimil.ops import harmony as _harmony

        plan = _harmony.assign_plan(str(body.get("task") or ""),
                                     primary_id=str(body.get("primary_id") or "") or None)
        handler._send_json({"ok": True, "plan": plan})
        return True

    if path == "/api/company/harmony/fix":
        if not is_owner:
            handler._send_json({"ok": False, "error": "تسجيل تصليحات التناغم للمالك فقط."}, 403)
            return True
        from zimil.ops import harmony as _harmony

        res = _harmony.record_fix(
            str(body.get("reviewer_id") or "officer"),
            str(body.get("agent_id") or ""),
            note_ar=str(body.get("note_ar") or ""),
            needs_owner=bool(body.get("needs_owner")))
        handler._send_json({"ok": bool(res.get("ok")), **res})
        return True

    return False
