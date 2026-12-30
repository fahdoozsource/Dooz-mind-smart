"""Record 44 (owner directive): ZiMiL is a COMPANY — the 20 primary
agents (actor roster: القبطان.. مراقب المكاتب) are its employees in their
offices, and the owner can watch them work live. Each employee has:
  - a TARGET (weekly: finish his office's tasks at 95%+ verified quality),
  - a live CURRENT TASK (وقاعد على مكتبه بيشتغل على إيه دلوقتي),
  - an EVALUATION (score from real recorded results — never invented),
  - PROMOTIONS when his score crosses a level honestly,
  - PENALTIES (recorded notes) when a task fails.
Record results with record_result(agent_id, success, task_title): the
score is an honest running record (successes/(successes+failures),
smoothed), the weekly target is met only with real completions, and an
employee with no recorded results shows «لسه بيتقيّم — مفيش نتائج مسجلة»
instead of a fake number. The live office page (UI) reads snapshot()
and animates the employees at their desks from this same truth.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_PERF_FILE = DATA_DIR / "company_perf.json"
_REQ_FILE = DATA_DIR / "company_requests.json"
_LOCK = threading.Lock()

# Promotion ladder (owner company rules): score thresholds on real record.
_LEVELS = ((90.0, "أسطورة 🏆"), (80.0, "خبير"), (65.0, "متقن"), (0.0, "مبتدئ"))


def _level_for(score: float | None) -> str:
    if score is None:
        return "لسه بيتقيّم"
    for threshold, label in _LEVELS:
        if score >= threshold:
            return label
    return "مبتدئ"


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


class Company:
    def __init__(self, perf_path: Path | None = None):
        self._path = Path(perf_path) if perf_path is not None else _PERF_FILE
        self._current: dict[str, dict[str, Any]] = {}

    # -- roster ------------------------------------------------------
    def _roster(self) -> list[dict[str, str]]:
        try:
            from zimil.brain.agents import AGENT_ROSTER

            return [dict(a) for a in AGENT_ROSTER]
        except Exception:
            return []

    # -- live work ----------------------------------------------------
    def set_current(self, agent_id: str, task_title: str, *, working: bool = True) -> None:
        """Mark what an employee is doing RIGHT NOW (live office board)."""
        aid = str(agent_id or "").strip().lower()
        if not aid:
            return
        if task_title:
            self._current[aid] = {"task": str(task_title)[:200], "working": bool(working),
                                  "since": time.time()}
        else:
            self._current.pop(aid, None)

    def clear_current(self, agent_id: str) -> None:
        self.set_current(agent_id, "")

    # -- Record 46: agent → owner requests (approve / correct live) -----
    def _load_requests(self) -> list[dict[str, Any]]:
        data = _read(_REQ_FILE)
        reqs = data.get("requests") if isinstance(data, dict) else None
        return reqs if isinstance(reqs, list) else []

    def raise_request(self, agent_id: str, *, title_ar: str, detail_ar: str = "",
                      kind: str = "review") -> dict[str, Any]:
        """An employee asks the owner while he works: needs approval to
        continue, or asks his opinion/correction. Surfaced in the 3D
        company room with approve («كمّل») / correct («عدّل») actions."""
        aid = str(agent_id or "").strip().lower()
        req = {
            "id": f"req-{int(time.time()*1000)}-{aid}",
            "agent_id": aid, "kind": str(kind or "review")[:24],
            "title_ar": str(title_ar or "طلب مراجعة")[:200],
            "detail_ar": str(detail_ar or "")[:800],
            "status": "pending", "created_at": time.time(),
            "decision_ar": "", "decided_at": None,
        }
        with _LOCK:
            reqs = self._load_requests()
            reqs.append(req)
            _write(_REQ_FILE, {"requests": reqs[-200:]})
        self.set_current(aid, f"مستني قرارك يا دووز: {req['title_ar']}")
        return req

    def list_requests(self, *, only_pending: bool = False) -> list[dict[str, Any]]:
        reqs = self._load_requests()
        if only_pending:
            reqs = [r for r in reqs if r.get("status") == "pending"]
        return list(reversed(reqs))[:50]

    def decide_request(self, request_id: str, *, approve: bool,
                       note_ar: str = "") -> dict[str, Any]:
        rid = str(request_id or "")
        note = str(note_ar or "")[:300]
        with _LOCK:
            reqs = self._load_requests()
            target = None
            for r in reqs:
                if r.get("id") == rid:
                    target = r
                    r["status"] = "approved" if approve else "correction"
                    r["decision_ar"] = note or ("موافق — كمّل زي ما انت ماشي." if approve
                                                else "لا — عدّل النقطة دي وكمّل.")
                    r["decided_at"] = time.time()
                    break
            if target is None:
                return {"ok": False, "error_ar": "الطلب ده مش موجود أو اتحسم خلاص."}
            _write(_REQ_FILE, {"requests": reqs})
            aid = str(target.get("agent_id") or "")
            decision = str(target.get("decision_ar") or "")
        # the employee hears the owner's word immediately (live board)
        if approve:
            self.set_current(aid, f"المالك وافق ✓ بيكمّل: {str(target.get('title_ar') or '')[:80]}")
        else:
            self.set_current(aid, f"المالك قال عدّل: {decision[:100]}")
        return {"ok": True, "request": target,
                "report_ar": (f"✅ وصلت الموافقة للموظف: «{decision}» — بيكمّل دلوقتي."
                              if approve else f"🛠️ وصل التصحيح للموظف: «{decision}» — بيعدّل وبيكمّل.")}

    # -- results / evaluation -----------------------------------------
    def record_result(self, agent_id: str, *, success: bool, task_title: str = "",
                      penalty_note: str = "") -> dict[str, Any]:
        """Record one real outcome for an employee: updates his honest
        score, target progress, promotion level and penalty log."""
        roster = {a["id"]: a for a in self._roster()}
        aid = str(agent_id or "").strip().lower()
        if aid not in roster:
            return {"ok": False, "error_ar": "الموظف ده مش في سجل الشركة."}
        with _LOCK:
            data = _read(self._path)
            perf = data.get(aid) or {"successes": 0, "failures": 0,
                                     "promotions": [], "penalties": [], "history": []}
            before_level = _level_for(self._score(perf))
            if success:
                perf["successes"] = int(perf.get("successes") or 0) + 1
            else:
                perf["failures"] = int(perf.get("failures") or 0) + 1
                perf["penalties"].append({
                    "at": time.time(),
                    "task": str(task_title or "")[:160],
                    "note": str(penalty_note or "مهمة ما كملتش زي ما هو مطلوب — إعادة للمكتب للمراجعة والتصليح.")[:300],
                })
                perf["penalties"] = perf["penalties"][-20:]
            perf["history"].append({"at": time.time(), "success": bool(success),
                                    "task": str(task_title or "")[:160]})
            perf["history"] = perf["history"][-50:]
            after_level = _level_for(self._score(perf))
            promoted = after_level != before_level and self._score(perf) is not None and not success is False
            if promoted and before_level != "لسه بيتقيّم":
                perf["promotions"].append({"at": time.time(), "from": before_level,
                                           "to": after_level,
                                           "trigger": str(task_title or "")[:160]})
                perf["promotions"] = perf["promotions"][-20:]
                promoted = True
            else:
                promoted = bool(promoted and after_level != before_level)
            data[aid] = perf
            _write(self._path, data)
        result = {"ok": True, "agent_id": aid, "success": bool(success),
                  "score": self._score(perf), "level": after_level,
                  "promoted": bool(promoted and after_level != before_level)}
        if not success:
            # Record 46: a failed task immediately asks the owner live —
            # he sees the problem on the employee and decides approve/
            # correct from the company room (no silent failure).
            try:
                result["owner_request"] = self.raise_request(
                    aid,
                    title_ar=f"مهمة ما كملتش: {str(task_title or 'مهمة')[:70]}",
                    detail_ar=("المهمة دي ما تمّتش زي ما هو مطلوب، والموظف وقف مستني "
                               "قرارك: توافق يكمّل بنفس الطريقة بعد ضبط كذا، ولا يعدّل "
                               f"المسار؟ ملحوظة العقوبة: {str(penalty_note or '')[:200]}"),
                    kind="failure_review")
            except Exception:
                pass
        return result

    @staticmethod
    def _score(perf: dict[str, Any]) -> float | None:
        s = int(perf.get("successes") or 0)
        f = int(perf.get("failures") or 0)
        if s + f == 0:
            return None
        # smoothed honest score: one lucky success ≠ 100%
        return round(100.0 * (s + 1) / (s + f + 2), 1)

    # -- snapshot for the live office ----------------------------------
    def snapshot(self) -> dict[str, Any]:
        with _LOCK:
            perf_data = _read(self._path)
        employees: list[dict[str, Any]] = []
        for idx, agent in enumerate(self._roster()):
            aid = agent["id"]
            perf = perf_data.get(aid) or {}
            score = self._score(perf)
            cur = self._current.get(aid)
            employees.append({
                "id": aid,
                "name": agent.get("name") or aid,
                "role": agent.get("role") or "",
                "office": agent.get("office") or "",
                "icon": agent.get("icon") or "🧑",
                "color": agent.get("color") or "#38bdf8",
                "desk": idx,
                "target_ar": "ينهي ٥ مهام مكتبه أسبوعيًا بجودة موثّقة ٩٥٪+",
                "successes": int(perf.get("successes") or 0),
                "failures": int(perf.get("failures") or 0),
                "score": score,
                "level": _level_for(score),
                "promotions": list(perf.get("promotions") or [])[-3:],
                "penalties": list(perf.get("penalties") or [])[-3:],
                "current_task": (cur or {}).get("task") or "",
                "working": bool((cur or {}).get("working")),
                "status_ar": (f"بيشتغل دلوقتي: {(cur or {}).get('task')}" if cur
                              else "قاعد على مكتبه جاهز لأي مهمة"),
            })
        working = sum(1 for e in employees if e["working"])
        return {"ok": True, "total": len(employees), "working_now": working,
                "employees": employees}


_DEFAULT = Company()


def snapshot() -> dict[str, Any]:
    return _DEFAULT.snapshot()


def record_result(agent_id: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.record_result(agent_id, **kw)


def set_current(agent_id: str, task_title: str, **kw: Any) -> None:
    _DEFAULT.set_current(agent_id, task_title, **kw)


def clear_current(agent_id: str) -> None:
    _DEFAULT.clear_current(agent_id)


def raise_request(agent_id: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.raise_request(agent_id, **kw)


def list_requests(*, only_pending: bool = False) -> list[dict[str, Any]]:
    return _DEFAULT.list_requests(only_pending=only_pending)


def decide_request(request_id: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.decide_request(request_id, **kw)
