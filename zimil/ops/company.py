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
_HIDDEN_FILE = DATA_DIR / "company_hidden.json"  # Record 50: runtime seat hide/show
_COMMS_FILE = DATA_DIR / "company_comms.json"
_PLACES_FILE = DATA_DIR / "company_places.json"  # Record 51: live agent places (desk/sandbox/meeting/rest)
PENALTY_DURATION_SEC = 48 * 3600  # Record 48: a penalty lives 48h by default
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
        """Mark what an employee is doing RIGHT NOW (live office board).
        Record 47: replacing the current task keeps the active queue —
        the newest task leads, older ones stay counted as his load."""
        aid = str(agent_id or "").strip().lower()
        if not aid:
            return
        if task_title:
            prev = self._current.get(aid) or {}
            tasks = [t for t in (prev.get("tasks") or []) if t != str(task_title)[:200]]
            self._current[aid] = {"task": str(task_title)[:200], "working": bool(working),
                                  "since": time.time(),
                                  "tasks": (tasks + [str(task_title)[:200]])[-12:]}
        else:
            self._current.pop(aid, None)

    def add_task(self, agent_id: str, task_title: str) -> dict[str, Any]:
        """Record 47: give an employee ANOTHER simultaneous task (load
        balancing input) — his active queue grows instead of replacing."""
        self.set_current(agent_id, task_title)
        cur = self._current.get(str(agent_id or "").strip().lower()) or {}
        return {"agent_id": agent_id, "active_count": len(cur.get("tasks") or []),
                "tasks": list(cur.get("tasks") or [])}

    def remove_task(self, agent_id: str, task_title: str = "") -> dict[str, Any]:
        aid = str(agent_id or "").strip().lower()
        cur = self._current.get(aid)
        if not cur:
            return {"agent_id": aid, "active_count": 0, "tasks": []}
        tasks = [t for t in (cur.get("tasks") or []) if t != str(task_title or "")[:200]] \
            if task_title else []
        if tasks:
            cur["tasks"] = tasks
            cur["task"] = tasks[-1]
        else:
            self._current.pop(aid, None)
            return {"agent_id": aid, "active_count": 0, "tasks": []}
        return {"agent_id": aid, "active_count": len(tasks), "tasks": tasks}

    def clear_current(self, agent_id: str) -> None:
        self.set_current(agent_id, "")

    def active_tasks(self, agent_id: str) -> list[str]:
        cur = self._current.get(str(agent_id or "").strip().lower()) or {}
        return list(cur.get("tasks") or [])

    def active_loads(self) -> dict[str, int]:
        """Record 47: live task counts for every agent with work now —
        the load balancer's input (primaries AND assistants)."""
        return {str(aid): len(cur.get("tasks") or [])
                for aid, cur in self._current.items() if cur.get("tasks")}

    # -- Record 47: agent ↔ agent communication (visible to the owner) --
    def ask_agent(self, from_id: str, to_id: str, *, text_ar: str) -> dict[str, Any]:
        """One employee goes to another's desk and asks for something —
        the exchange is logged by name (who asked whom, what, when) and
        both live boards update, so the owner can watch all inter-agent
        talk in the company room («لو الوكيل الأساسي عاوز حاجة من أي
        وكيل تاني يروح لحد مكتبه ويطلبها»)."""
        frm = str(from_id or "").strip().lower()
        to = str(to_id or "").strip().lower()
        roster = {a["id"]: a for a in self._roster()}
        if frm not in roster or to not in roster or frm == to:
            return {"ok": False, "error_ar": "اختار وكيلين مختلفين من سجل الشركة."}
        msg = {
            "id": f"com-{int(time.time()*1000)}",
            "from_id": frm, "from_name": roster[frm].get("name") or frm,
            "to_id": to, "to_name": roster[to].get("name") or to,
            "text_ar": str(text_ar or "")[:300], "at": time.time(),
        }
        with _LOCK:
            data = _read(_COMMS_FILE)
            comms = data.get("comms") if isinstance(data, dict) else []
            if not isinstance(comms, list):
                comms = []
            comms.append(msg)
            _write(_COMMS_FILE, {"comms": comms[-200:]})
        self.set_current(frm, f"عند مكتب {msg['to_name']} بيطلب: {msg['text_ar'][:80]}")
        self.set_current(to, f"طلب من {msg['from_name']}: {msg['text_ar'][:80]}")
        return {"ok": True, "message": msg,
                "report_ar": f"🚪 «{msg['from_name']}» راح لمكتب «{msg['to_name']}» وطلب منه: {msg['text_ar']}"}

    def list_comms(self, *, limit: int = 30) -> list[dict[str, Any]]:
        data = _read(_COMMS_FILE)
        comms = data.get("comms") if isinstance(data, dict) else []
        return list(reversed(comms if isinstance(comms, list) else []))[:max(1, int(limit))]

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
            _now = time.time()
            _reduction_note = ""
            if success:
                perf["successes"] = int(perf.get("successes") or 0) + 1
                # Record 48 (owner): an achievement while penalized SHORTENS
                # the remaining penalty time (25% of what's left) — good
                # work visibly earns time back.
                for _pen in reversed(perf.get("penalties") or []):
                    _exp = float(_pen.get("expires_at") or 0)
                    if _exp > _now:
                        _left = _exp - _now
                        _pen["expires_at"] = _now + _left * 0.75
                        _pen.setdefault("reductions", []).append(
                            {"at": _now, "by_sec": round(_left * 0.25), "task": str(task_title or "")[:120]})
                        _reduction_note = (f"إنجازه قصّر مدة العقوبة الحالية بـ{int(_left * 0.25 // 3600)} ساعة تقريبًا.")
                        break
            else:
                perf["failures"] = int(perf.get("failures") or 0) + 1
                perf["penalties"].append({
                    "at": _now,
                    "expires_at": _now + PENALTY_DURATION_SEC,
                    "duration_sec": PENALTY_DURATION_SEC,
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
                  "promoted": bool(promoted and after_level != before_level),
                  "penalty_state": self._penalty_state(perf),
                  "reduction_note_ar": _reduction_note}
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
    def _penalty_state(perf: dict[str, Any]) -> dict[str, Any]:
        """Record 48: which penalties are still ACTIVE (not expired) and
        how long is left — the owner watches the countdown; expiry lifts
        the warning panel automatically (legacy penalties without an
        expiry count as active)."""
        now = time.time()
        active: list[dict[str, Any]] = []
        for pen in perf.get("penalties") or []:
            exp = float(pen.get("expires_at") or 0)
            if exp and exp <= now:
                continue
            row = dict(pen)
            row["active"] = True
            row["remaining_sec"] = int(exp - now) if exp else None
            active.append(row)
        return {"penalized": bool(active), "active_count": len(active),
                "penalties": active[-3:],
                "next_expiry_at": min((float(p.get("expires_at") or 0) for p in active
                                        if float(p.get("expires_at") or 0) > now), default=None),
                "remaining_sec": max((int(p.get("remaining_sec") or 0) for p in active), default=0)}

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
        _hidden = _hidden_offices()  # Record 50: owner-hidden seats (runtime)
        _pl = _places()  # Record 51: live places (desk/sandbox/meeting/rest)
        employees: list[dict[str, Any]] = []
        for idx, agent in enumerate(self._roster()):
            if agent["id"] in _hidden:
                continue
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
                "zone_ar": __import__("zimil.ops.harmony", fromlist=["zone_for_index"]).zone_for_index(idx),
                "target_ar": "ينهي ٥ مهام مكتبه أسبوعيًا بجودة موثّقة ٩٥٪+",
                "successes": int(perf.get("successes") or 0),
                "failures": int(perf.get("failures") or 0),
                "score": score,
                "level": _level_for(score),
                "promotions": list(perf.get("promotions") or [])[-3:],
                "penalties": list(perf.get("penalties") or [])[-3:],
                "penalty_state": self._penalty_state(perf),
                "current_task": (cur or {}).get("task") or "",
                "active_tasks": list((cur or {}).get("tasks") or []),
                "active_count": len((cur or {}).get("tasks") or []),
                "working": bool((cur or {}).get("working")),
                **{f"assistant_{k}": v for k, v in _place_fields(_pl, aid, True).items()},
                **_place_fields(_pl, aid, False),
                "status_ar": (f"بيشتغل دلوقتي: {(cur or {}).get('task')}" if cur
                              else "قاعد على مكتبه جاهز لأي مهمة"),
            })
        working = sum(1 for e in employees if e["working"])
        in_sandbox = [e["id"] for e in employees if e.get("place") == "sandbox"]
        assistants_in_sandbox = [e["id"] for e in employees
                                 if e.get("assistant_place") == "sandbox"]
        return {"ok": True, "total": len(employees), "working_now": working,
                # Record 52 (owner chose the name): the live company is
                # «المقرّ» — ZiMiL's own HQ/brain/control center.
                "hq_name_ar": "المقرّ",
                "hidden_offices": sorted(_hidden),
                "sandbox_agents": in_sandbox,
                "sandbox_assistants": assistants_in_sandbox,
                "employees": employees}


_DEFAULT = Company()


def _hidden_offices() -> set[str]:
    """Record 50: seats the owner hid at runtime (agent + memory intact)."""
    try:
        data = _read(_HIDDEN_FILE)
        return {str(x) for x in (data.get("hidden") or [])}
    except Exception:
        return set()


# -- Record 51: live places — who is WHERE right now (owner's live company)
# An agent is either at his desk, inside the SANDBOX (the sealed test-box
# env, 4 profiles), the meeting room, or the rest corner. The 3D viewer
# walks him there and shows WHY above his head. Places never touch the
# roster/memory — they are pure live state, like current tasks.
PLACES = ("desk", "sandbox", "meeting", "rest")
PLACE_LABELS_AR = {"desk": "على مكتبه", "sandbox": "في الساند بوكس 🧪",
                   "meeting": "في قاعة الاجتماع", "rest": "في الاستراحة"}


def _places() -> dict[str, dict[str, Any]]:
    try:
        data = _read(_PLACES_FILE)
        raw = data.get("places") or {}
        return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        return {}


def set_agent_place(agent_id: str, place: str, *, assistant: bool = False,
                    profile: str = "", reason_ar: str = "") -> dict[str, Any]:
    """Move an agent (primary or his assistant) to a live place. Owner
    directive Record 51: the 3D company shows him walk there, work there,
    and come back — with the reason written above his head."""
    aid = str(agent_id or "").strip()
    place = str(place or "desk").strip().lower()
    if place not in PLACES:
        return {"ok": False, "error_ar": "المكان ده مش معروف — اختار: مكتب، ساند بوكس، اجتماع، استراحة."}
    if assistant and aid.endswith("__assistant"):
        aid = aid[: -len("__assistant")]
    try:
        roster_ids = {a["id"] for a in _DEFAULT._roster()}
    except Exception:
        roster_ids = set()
    if aid not in roster_ids:
        return {"ok": False, "error_ar": "الوكيل ده مش موجود في الشركة."}
    key = aid + "__assistant" if assistant else aid
    places = _places()
    if place == "desk":
        places.pop(key, None)
        label = PLACE_LABELS_AR["desk"]
    else:
        places[key] = {"place": place, "profile": str(profile or "")[:40],
                       "reason_ar": str(reason_ar or "")[:160],
                       "updated_at": time.time()}
        label = PLACE_LABELS_AR[place]
    _write(_PLACES_FILE, {"places": places})
    who = ("مساعد " if assistant else "") + aid
    return {"ok": True, "agent_id": aid, "assistant": bool(assistant),
            "place": place, "profile": str(profile or ""),
            "report_ar": (f"✅ «{who}» بقى {label}."
                          + (f" السبب: {reason_ar}" if reason_ar else ""))}


def _place_fields(places: dict[str, dict[str, Any]], aid: str, assistant: bool) -> dict[str, Any]:
    rec = places.get(aid + "__assistant" if assistant else aid) or {}
    return {"place": rec.get("place") or "desk",
            "place_profile": rec.get("profile") or "",
            "place_reason_ar": rec.get("reason_ar") or ""}


def set_agent_hidden(agent_id: str, hidden: bool) -> dict[str, Any]:
    """Record 50 (owner): hide/show an agent's seat in the live company
    at runtime — add/remove from the floor without touching roster,
    memory or knowledge. Full roster add/remove stays a code+deploy
    step (honest boundary, said in the reply)."""
    aid = str(agent_id or "").strip()
    try:
        roster_ids = {a["id"] for a in _DEFAULT._roster()}
    except Exception:
        roster_ids = set()
    if aid not in roster_ids:
        return {"ok": False, "error_ar": "الوكيل ده مش موجود في مكاتب الشركة."}
    hid = _hidden_offices()
    if hidden:
        hid.add(aid)
    else:
        hid.discard(aid)
    _write(_HIDDEN_FILE, {"hidden": sorted(hid)})
    return {"ok": True, "agent_id": aid, "hidden": bool(hidden)}


def snapshot() -> dict[str, Any]:
    return _DEFAULT.snapshot()


def record_result(agent_id: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.record_result(agent_id, **kw)


def set_place(agent_id: str, place: str, **kw: Any) -> dict[str, Any]:
    return set_agent_place(agent_id, place, **kw)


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


def add_task(agent_id: str, task_title: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.add_task(agent_id, task_title, **kw)


def remove_task(agent_id: str, task_title: str = "") -> dict[str, Any]:
    return _DEFAULT.remove_task(agent_id, task_title)


def ask_agent(from_id: str, to_id: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.ask_agent(from_id, to_id, **kw)


def list_comms(*, limit: int = 30) -> list[dict[str, Any]]:
    return _DEFAULT.list_comms(limit=limit)


def active_loads() -> dict[str, int]:
    return _DEFAULT.active_loads()


def active_tasks(agent_id: str) -> list[str]:
    return _DEFAULT.active_tasks(agent_id)
