"""Ask-first task intake and fail-closed delivery gate.

The pipeline records outcomes in the SQLite/WAL task ledger. It never
executes a command in the live project tree. A task can pass verification
only when a caller injects an isolated runner that returns a successful
sandbox result and a verification identifier.

Important current limitation: this module is not itself a background
worker and does not yet resume tasks automatically after process restart.
The ledger supports queued claims and stale-task recovery, but a production
worker still has to be connected to the agent/tool execution layer.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from zimil.brain.task_intake import intake_card
from zimil.core.config import DATA_DIR
from zimil.ops.task_ledger import TaskLedger

_STATE_FILE = DATA_DIR / "task_pipeline.json"


def _ledger() -> TaskLedger:
    return TaskLedger(legacy_json_path=_STATE_FILE)



def _pick_agent(task_ar: str) -> tuple[str, str]:
    """(agent_id, name_ar): the named colleague if the task names one."""
    try:
        from zimil.ops import company as _company

        snap = _company.snapshot()
        for emp in snap.get("employees") or []:
            name = str(emp.get("name_ar") or "")
            first = name.split()[0] if name.split() else ""
            if first and first in str(task_ar or ""):
                return str(emp.get("id") or ""), name
        prim = next((e for e in snap.get("employees") or [] if e.get("id") == "seeker"), None)
        if prim:
            return str(prim.get("id")), str(prim.get("name_ar") or "")
        emps = snap.get("employees") or []
        if emps:
            return str(emps[0].get("id") or ""), str(emps[0].get("name_ar") or "")
    except Exception:
        pass
    return "", ""


def _default_runner(cmd: Any) -> dict[str, Any]:
    """Fail closed: never execute a supplied command in the live project tree.

    Production callers must inject a runner backed by the isolated sandbox
    service and return a sandboxed result with a verification identifier.
    """
    if cmd:
        reason = "تم رفض تشغيل أمر مباشرة داخل مجلد المشروع؛ يلزم مشغّل الساند بوكس المعزول."
    else:
        reason = "لا يوجد أمر تحقق أو مشغّل ساند بوكس موصول."
    return {
        "ok": False,
        "ran": False,
        "sandboxed": False,
        "output_ar": reason,
        "blocked": True,
    }

RunnerFn = Callable[[Any], dict[str, Any]]


def run_pipeline(
    task_ar: str,
    *,
    requester_ar: str = "المالك",
    agent_id: str = "",
    verify_cmd: Any = None,
    output_text: str = "",
    runner: RunnerFn | None = None,
) -> dict[str, Any]:
    task = " ".join(str(task_ar or "").split())
    intake = intake_card(task)
    aid, aname = (str(agent_id), "") if agent_id else _pick_agent(task)

    record: dict[str, Any] = {
        "ts": int(time.time()),
        "task_ar": task[:300],
        "requester_ar": str(requester_ar)[:80],
        "agent_id": aid,
        "agent_name_ar": aname,
        "task_kind_ar": intake["task_kind_ar"],
    }

    if not intake["ready_to_execute"]:
        record["verdict"] = "needs_answers"
        record["questions"] = intake["questions"]
        _append(record)
        return {
            "ok": True,
            "ready_to_deliver": False,
            "verdict": "needs_answers",
            "agent_id": aid,
            "intake": intake,
            "report_ar": (f"قبل ما أبدأ: محتاج أفهم المطلوب ١٠٠٪. دي أسئلتي الموجهة عن «{intake['task_kind_ar']}» — "
                          "جاوبني وأكّدلي النقط، وبعدين أنفّذ في الساند بوكس وأراجع بعين بشرية قبل التسليم:\n"
                          + "\n".join(f"• {q['q_ar']}" for q in intake["questions"])),
        }

    placed = False
    try:
        from zimil.ops import company as _company

        if aid:
            r = _company.set_agent_place(aid, "sandbox", profile="work",
                                         reason_ar=f"بيجرّب المهمة في الساند بوكس قبل التسليم: {task[:80]}")
            placed = bool(r.get("ok"))
        record["sandbox_placed"] = placed
    except Exception:
        record["sandbox_placed"] = False

    try:
        verify = (runner or _default_runner)(verify_cmd)
    except Exception as exc:
        verify = {
            "ok": False, "ran": False, "sandboxed": False,
            "output_ar": f"مشغّل التحقق تعطل: {type(exc).__name__}",
            "error_type": type(exc).__name__,
        }
    if not isinstance(verify, dict):
        verify = {
            "ok": False, "ran": False, "sandboxed": False,
            "output_ar": "مشغّل التحقق رجّع نتيجة غير صالحة.",
        }
    sandbox_verified = (
        verify.get("ran") is True
        and verify.get("ok") is True
        and verify.get("sandboxed") is True
        and bool(str(verify.get("verification_id") or "").strip())
    )
    record["verify"] = verify

    human: dict[str, Any] | None = None
    if output_text.strip():
        from zimil.brain.humanlike import analyze_humanlike

        human = analyze_humanlike(output_text)
        record["human_score"] = human["human_score"]
        record["human_tells"] = [t["tell_ar"] for t in human["tells"]]

    design_card: dict[str, Any] | None = None
    if intake["task_kind"] in ("site", "app", "design", "game", "video", "image"):
        from zimil.ops.design_reference import reference_card

        design_card = reference_card(task)
        record["design_reference_title_ar"] = design_card["title_ar"]

    fixes: list[str] = []
    if not sandbox_verified:
        fixes.append("التحقق المعزول غير مكتمل أو بلا معرّف إثبات — ممنوع التسليم قبل تجربة ساند بوكس ناجحة موثّقة.")
    if human is not None and human["human_score"] < 85:
        fixes.append(f"النص لسه شكله آلي (نقاط بشرية {human['human_score']}/100) — عدّل العلامات: "
                     + "؛ ".join(t["tell_ar"] for t in human["tells"][:4]))
    if intake["task_kind"] in ("site", "app", "design", "game", "video", "image") and not design_card:
        fixes.append("الشغل البصري محتاج مراجعة تصميم بلقطات قبل التسليم.")

    ready = bool(sandbox_verified and not fixes)
    record["verdict"] = "ready" if ready else "fix_needed"
    record["fixes_ar"] = fixes
    _append(record)

    try:
        from zimil.ops import company as _company2

        if aid and placed:
            _company2.set_agent_place(aid, "desk", reason_ar="خلّص تجربة الساند بوكس وراجع شغله")
    except Exception:
        pass

    return {
        "ok": True,
        "ready_to_deliver": ready,
        "verdict": record["verdict"],
        "agent_id": aid,
        "tab_name_ar": aname,
        "intake": intake,
        "verify": verify,
        "human": human,
        "design_reference": design_card,
        "fixes_ar": fixes,
        "report_ar": (
            (f"المهمة اتجرّبت في الساند بوكس ({aname or 'الوكيل المسؤول'}). "
             if verify.get("ran") is True else "المهمة لم تجتز تحققًا فعليًا في الساند بوكس. ")
            + ("جاهزة للتسليم: التحقق المسجل ناجح." if ready
               else "لسه مش جاهزة — اللي لازم يتصلّح: " + " ".join(fixes))
        ),
    }


def _append(record: dict[str, Any]) -> None:
    task_id = _ledger().append(record)
    record["task_id"] = task_id


def status() -> dict[str, Any]:
    result = _ledger().status(limit=5)
    counts = result.get("status_counts") or {}
    result["report_ar"] = (
        f"سجل المهام الدائم: {result['runs_total']} مهمة؛ "
        f"حالات التنفيذ: {counts or 'لا توجد مهام مسجلة'}. "
        "وجود سجل دائم لا يعني أن مشغّل التنفيذ الخلفي أصبح موصولًا."
    )
    result["worker_connected"] = False
    result["recovery_available"] = True
    result["auto_resume_enabled"] = False
    return result
