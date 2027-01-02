"""Record 52 (owner): SANDBOX-FIRST, human-reviewed delivery pipeline.

Every task — owner's or any user's — follows the same road:

1. ASK FIRST: understand the task 100% (task_intake questions) and
   confirm the gathered points; no silent guessing, no 90% versions.
2. SANDBOX: the responsible agent visibly walks into the test-box in
   the live HQ («المقرّ») and works there — the owner watches live.
3. VERIFY: real trial (command/test run in the sealed sandbox path;
   the existing sandbox_verify tool does the code-lab runs).
4. HUMAN REVIEW: the output is judged like a human would — humanlike
   tells in the writing, design reference fit, design audit for
   visual work. The agent rates honestly: only a deliverable that
   would please the requester (100% checks green) is sent; otherwise
   the fixes needed are listed and the loop repeats.
5. DELIVER + RETURN: agent walks back to his desk; the reason was
   above his head the whole time (company place system).

Records persist in data/task_pipeline.json (runtime only). This
pipeline orchestrates and judges; the actual creative work still
happens by the agents/tools — it never pretends a check it didn't run.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from zimil.brain.task_intake import intake_card
from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "task_pipeline.json"
_ROOT = Path(__file__).resolve().parents[2]


def _read_state() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"runs": []}


def _write_state(state: dict[str, Any]) -> None:
    """Persist task state atomically; persistence failure must fail closed."""
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_STATE_FILE)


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
    argv = cmd if isinstance(cmd, list) else shlex.split(str(cmd or ""))
    if not argv:
        return {"ok": False, "output_ar": "مفيش أمر تجربة — التحقق الحقيقي بيتم بأداة الساند بوكس (sandbox_verify) للكود.", "ran": False}
    env = {k: v for k, v in os.environ.items()
           if not any(s in k.upper() for s in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "_KEY"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run([str(a) for a in argv], cwd=str(_ROOT),
                              capture_output=True, text=True, timeout=60, env=env)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()[-2000:]
        return {"ok": proc.returncode == 0, "output_ar": out or "(من غير مخرجات)", "ran": True,
                "returncode": proc.returncode}
    except Exception as exc:
        return {"ok": False, "output_ar": f"التجربة وقفت: {type(exc).__name__}", "ran": True}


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

    verify = (runner or _default_runner)(verify_cmd) if verify_cmd else {
        "ok": None, "ran": False,
        "output_ar": "مفيش أمر تجربة في الطلب ده — الكود بيتجرب بأداة sandbox_verify.", }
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
    if verify.get("ran") is not True or verify.get("ok") is not True:
        fixes.append("التحقق الفعلي غير مكتمل أو فشل — ممنوع التسليم قبل تشغيل اختبار ناجح موثّق.")
    if human is not None and human["human_score"] < 85:
        fixes.append(f"النص لسه شكله آلي (نقاط بشرية {human['human_score']}/100) — عدّل العلامات: "
                     + "؛ ".join(t["tell_ar"] for t in human["tells"][:4]))
    if intake["task_kind"] in ("site", "app", "design", "game", "video", "image") and not design_card:
        fixes.append("الشغل البصري محتاج مراجعة تصميم بلقطات قبل التسليم.")

    ready = bool(verify.get("ran") is True and verify.get("ok") is True and not fixes)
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
    state = _read_state()
    runs = state.setdefault("runs", [])
    runs.append(record)
    state["runs"] = runs[-60:]
    _write_state(state)


def status() -> dict[str, Any]:
    runs = _read_state().get("runs", [])
    return {
        "ok": True,
        "runs_total": len(runs),
        "last_runs": runs[-5:],
        "report_ar": (f"خط الساند بوكس الأول: {len(runs)} مهمة متسجلة (أسئلة أولًا ← ساند بوكس ← مراجعة بشرية ← تسليم)."
                      if runs else "لسه مفيش مهام معدية على خط الساند بوكس الأول."),
    }
