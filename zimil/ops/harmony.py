"""Record 46 (owner CRITICAL strict rule): the 40 agents (20 primaries +
20 assistants) work between each other in HARMONY and organization —
no chaos, no problems: captain assigns, primary leads, his assistant
helps under him, reviewers check, and agents FIX EACH OTHER's mistakes
in a closed loop. Model keys are also used in harmony: organized
rotation over the least-used key slot, never a rush on one key.

This module is the coordination brain of the company:
  - pairs()      — the 20 primary+assistant pairs (real roster partners)
  - assign_plan  — captain's plan for a task: primary → assistant →
                   reviewer(s) → fix loop, plus a suggested key slot
  - key leases   — least-used slot selection with usage counters
                   (persisted; values of keys are NEVER stored here)
  - record_fix   — a reviewer found & fixed a teammate's mistake:
                   logged by name, and raised to the owner as a request
                   when it needs his decision (company.raise_request)
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "harmony_state.json"
_LOCK = threading.Lock()

REVIEWERS = ("captain", "officer")  # القبطان يراجع، الظابط يراقب القواعد


def _read() -> dict[str, Any]:
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


# Record 48 (owner): the captain had 39 agents under him — leadership is
# now SPLIT between two captains who confirm with each other in harmony.
CAPTAINS = ["captain", "maestro"]  # القبطان الأساسي + المايسترو (القبطان التاني)
ZONES_AR = ["المجموعة أ", "المجموعة ب", "المجموعة ج", "المجموعة د"]
ZONE_OFFICES = 6  # offices per zone block (each office = primary+assistant)


def zone_for_index(idx: int) -> str:
    """Offices are grouped in zones of 6 so the floor reads as organized
    clusters instead of one overwhelming grid (owner Record 48)."""
    zi = min(len(ZONES_AR) - 1, max(0, int(idx) // ZONE_OFFICES))
    return ZONES_AR[zi]


def captain_for_zone(zone_ar: str) -> str:
    """Zones أ+ب under the main captain; ج+د under المايسترو — who ALWAYS
    confirms big moves back with the main captain (mutual harmony)."""
    return "maestro" if str(zone_ar or "") in ("المجموعة ج", "المجموعة د") else "captain"


def maestro_confirm(note_ar: str) -> dict[str, Any]:
    """المايسترو يرجع للقبطان الأساسي للتأكيد — recorded by name in the
    fix ledger so the owner can see the two captains in harmony."""
    return record_fix("maestro", "captain",
                      note_ar=f"تأكيد متبادل بين القيادتين: {str(note_ar or '')[:200]}")


def pairs() -> list[dict[str, Any]]:
    """The primary+assistant pairs from the real roster mapping (21 pairs
    = 42 agents since Record 48 added the second captain pair)."""
    from zimil.brain.agents import AGENT_PARTNERS, AGENT_ROSTER, get_agent

    out: list[dict[str, Any]] = []
    for _idx, agent in enumerate(AGENT_ROSTER):
        pid = str(agent.get("id") or "")
        partner_id = AGENT_PARTNERS.get(pid)
        assistant = None
        if partner_id:
            try:
                assistant = get_agent(partner_id)
            except Exception:
                assistant = None
        out.append({
            "primary_id": pid,
            "primary_name": agent.get("name") or pid,
            "office": agent.get("office") or "",
            "assistant_id": partner_id or "",
            "assistant_name": (assistant or {}).get("name") or f"مساعد {agent.get('name') or pid}",
            "harmony_ar": "الأساسي يقود والمساعد يشتغل تحته في تناغم — مفيش قرار من المساعد لوحده.",
            "zone_ar": zone_for_index(_idx),
            "captain_id": captain_for_zone(zone_for_index(_idx)),
        })
    return out


def total_agents() -> int:
    """primaries + assistants actually present (partner-mapped)."""
    ps = pairs()
    return len(ps) + sum(1 for p in ps if p["assistant_id"])


def _primary_for_task(task_text: str) -> str:
    """Route a task to its office by simple keyword harmony (deterministic)."""
    from zimil.brain.agents import AGENT_ROSTER

    text = str(task_text or "").lower()
    best_id, best_score = "captain", -1
    for agent in AGENT_ROSTER:
        hay = " ".join(str(agent.get(k) or "") for k in
                       ("name", "role", "office", "description", "boundaries")).lower()
        words = [w for w in hay.split() if len(w) > 3]
        score = sum(1 for w in words if w in text)
        if score > best_score:
            best_id, best_score = str(agent.get("id") or "captain"), score
    return best_id


def _provider_slots() -> list[str]:
    """Configured provider key SLOTS (labels only — never key values)."""
    try:
        from zimil.core.config import detect_configured_providers

        found = detect_configured_providers() or {}
    except Exception:
        found = {}
    slots: list[str] = []
    for prov, info in found.items():
        if isinstance(info, dict) and info.get("configured"):
            slots.append(str(prov))
    return slots or ["(بدون مفتاح مُعدّ بعد)"]


def suggest_key_slot(agent_id: str = "") -> dict[str, Any]:
    """Harmony for model keys: pick the LEAST-USED configured slot so no
    single key gets rushed by everyone at once; record the usage."""
    with _LOCK:
        state = _read()
        usage: dict[str, int] = dict(state.get("key_usage") or {})
    slots = _provider_slots()
    slot = min(slots, key=lambda s: int(usage.get(s) or 0))
    with _LOCK:
        state = _read()
        usage = dict(state.get("key_usage") or {})
        usage[slot] = int(usage.get(slot) or 0) + 1
        state["key_usage"] = usage
        agents_usage = dict(state.get("agent_key_usage") or {})
        aid = str(agent_id or "")
        if aid:
            agents_usage[aid] = int(agents_usage.get(aid) or 0) + 1
            state["agent_key_usage"] = agents_usage
        state["last_slot"] = slot
        state["last_at"] = time.time()
        _write(state)
    return {"slot": slot, "slot_uses": int(usage[slot]),
            "note_ar": "تناوب منظم: اخترنا أقل مفتاح مستخدم دلوقتي عشان محدش يزحم على مفتاح واحد."}


def assign_plan(task_text: str, *, primary_id: str | None = None) -> dict[str, Any]:
    """The captain's harmony plan for one task (deterministic):
    primary leads → his assistant helps → captain+officer review →
    mistakes go back to the SAME pair to fix (closed loop) → owner
    only sees the verified result (or a request when he must decide)."""
    primary_id = str(primary_id or "").strip().lower() or _primary_for_task(task_text)
    pair = next((p for p in pairs() if p["primary_id"] == primary_id), None)
    key = suggest_key_slot(primary_id)
    # Record 48: the ZONE captain leads (captain for أ+ب / maestro for ج+د);
    # maestro moves always confirm back with the main captain.
    _zone_captain = (pair or {}).get("captain_id") or "captain"
    _zone_name = "المايسترو" if _zone_captain == "maestro" else "القبطان"
    steps = [
        f"{_zone_name} بيوزّع المهمة على «{(pair or {}).get('primary_name') or primary_id}» (المكتب المختص) في {(pair or {}).get('zone_ar') or ''}.",
        f"المساعد «{(pair or {}).get('assistant_name') or ''}» بيشتغل تحت قيادته في كل خطوة (تناغم كامل).",
        f"{_zone_name} والظابط بيراجعوا النتيجة: مراجعة خمسية + مراجعة قواعد.",
    ]
    if _zone_captain == "maestro":
        steps.append("المايسترو بيرجع النتيجة للقبطان الأساسي للتأكيد المتبادل قبل التسليم (تناغم القيادتين).")
    steps += [
        "لو فيه غلطة: بترجع لنفس الثنائي يصلّحها ويعيد التسليم (حلقة إصلاح مغلقة) — ولو محتاجة قرارك بتوصلك كطلب واضح.",
        "النتيجة النهائية بس هي اللي بتوصلك — موثّقة وجاهزة.",
    ]
    return {
        "ok": True,
        "primary_id": primary_id,
        "primary_name": (pair or {}).get("primary_name") or primary_id,
        "assistant_id": (pair or {}).get("assistant_id") or "",
        "assistant_name": (pair or {}).get("assistant_name") or "",
        "reviewers": [_zone_captain, "officer"] if _zone_captain == "maestro" else list(REVIEWERS),
        "zone_captain_id": _zone_captain,
        "zone_ar": (pair or {}).get("zone_ar") or "",
        "key_slot": key["slot"],
        "key_note_ar": key["note_ar"],
        "steps_ar": steps,
        "harmony_rule_ar": ("قاعدة التناغم الصارمة: ٤٢ وكيلًا (٢١ أساسي + ٢١ مساعد) بقيادة قبطانين متناغمين — "
                            "القبطان الأساسي للمجموعتين أ+ب والمايسترو لچ+د ويرجع له للتأكيد، "
                            "وكل أساسي قائد لمساعده، والمراجعة متبادلة، والأخطاء بيرجعها "
                            "المراجع لنفس الثنائي يصلّحها، والمفاتيح بتتوزع بالتناوب الأقل استخدامًا."),
    }


def record_fix(reviewer_id: str, agent_id: str, *, note_ar: str = "",
               needs_owner: bool = False) -> dict[str, Any]:
    """A reviewer fixed a teammate's mistake — logged by name in the
    harmony ledger. When the fix needs the owner's decision it also
    becomes a pending request in his company room."""
    entry = {
        "at": time.time(), "reviewer_id": str(reviewer_id or ""),
        "agent_id": str(agent_id or ""), "note_ar": str(note_ar or "")[:300],
        "needs_owner": bool(needs_owner),
    }
    with _LOCK:
        state = _read()
        fixes = list(state.get("fixes") or [])
        fixes.append(entry)
        state["fixes"] = fixes[-100:]
        _write(state)
    result: dict[str, Any] = {"ok": True, "fix": entry}
    if needs_owner:
        try:
            from zimil.ops.company import raise_request

            result["request"] = raise_request(
                agent_id,
                title_ar=f"تصليح محتاج قرارك: {str(note_ar or '')[:60]}",
                detail_ar=f"المراجع «{reviewer_id}» لقى ملاحظة على شغل «{agent_id}» وبيطلب قرارك:\n{note_ar}",
                kind="fix_review")
        except Exception:
            pass
    return result


OVERLOAD_ACTIVE = 3  # more than 3 simultaneous tasks = overloaded (owner)


def load_report() -> dict[str, Any]:
    """Record 47 (owner load-balancing rule): every agent carries only
    his own specialty load — if a primary is overloaded (too many
    simultaneous tasks), half his queue moves to his assistant so the
    work is distributed in harmony, each with his specific skill."""
    from zimil.ops import company as _company

    loads = _company.active_loads()
    snap = _company.snapshot()
    by_id = {e["id"]: e for e in snap.get("employees") or []}
    rows: list[dict[str, Any]] = []
    for p in pairs():
        pid = p["primary_id"]
        active = int(loads.get(pid) or 0)
        rows.append({
            "agent_id": pid, "name": p["primary_name"],
            "assistant_id": p["assistant_id"], "assistant_name": p["assistant_name"],
            "active_tasks": active,
            "assistant_active_tasks": int(loads.get(p["assistant_id"]) or 0),
            "overloaded": active > OVERLOAD_ACTIVE,
            "current_task": (by_id.get(pid) or {}).get("current_task") or "",
        })
    rows.sort(key=lambda r: -r["active_tasks"])
    return {"ok": True, "threshold": OVERLOAD_ACTIVE, "loads": rows,
            "overloaded": [r for r in rows if r["overloaded"]],
            "report_ar": (f"⚖️ موازنة الحمل: {sum(1 for r in rows if r['overloaded'])} وكيل مثقل بأكتر من {OVERLOAD_ACTIVE} مهام متزامنة — دوس «وزّع الأحمال» لنقل نص مهامهم لمساعديهم بالتناغم."
                          if any(r["overloaded"] for r in rows) else
                          "✅ الأحمال متوازنة: مفيش وكيل مثقل دلوقتي — كل واحد شايل مهمته المتخصصة بس.")}


def rebalance() -> dict[str, Any]:
    """Move the oldest half of each overloaded primary's active queue to
    his assistant (recorded by name + logged as a harmony fix)."""
    from zimil.ops import company as _company

    report = load_report()
    moved: list[dict[str, Any]] = []
    for row in report["overloaded"]:
        pid, aid = row["agent_id"], row["assistant_id"]
        if not aid:
            continue
        tasks = _company.active_tasks(pid)
        take = tasks[: max(1, len(tasks) // 2)]
        for task in take:
            _company.remove_task(pid, task)
            _company.add_task(aid, task)
            moved.append({"from_id": pid, "to_id": aid, "task": task})
    if moved:
        record_fix("captain", moved[0]["from_id"],
                   note_ar=f"موازنة حمل: اتنقلت {len(moved)} مهمة من المثقلين لمساعديهم بالتناغم.")
    return {"ok": True, "moved": moved, "moved_count": len(moved),
            "report_ar": (f"⚖️ اتوزع الحمل: {len(moved)} مهمة اتنقلت من الوكلاء المثقلين لمساعديهم — كل وكيل بقى شايل تخصصه وحمله الخفيف بس، بتناغم وتنظيم."
                          if moved else "✅ مفيش أحمال زيادة دلوقتي — كل شيء متوازن أصلًا.")}


def status() -> dict[str, Any]:
    """Harmony board for the company room: pairs, key balance, last fixes."""
    with _LOCK:
        state = _read()
    ps = pairs()
    usage = {str(k): int(v or 0) for k, v in (state.get("key_usage") or {}).items()}
    return {
        "ok": True,
        "total_agents": total_agents(),
        "primaries": len(ps),
        "assistants": sum(1 for p in ps if p["assistant_id"]),
        "pairs": ps,
        "reviewers": list(REVIEWERS),
        "key_slots": _provider_slots(),
        "key_usage": usage,
        "last_slot": state.get("last_slot") or "",
        "recent_fixes": list(state.get("fixes") or [])[-10:],
        "captains": CAPTAINS,
        "zones_ar": ZONES_AR,
        "rule_ar": ("التناغم الصارم: قبطانان متناغمان (القبطان الأساسي أ+ب، المايسترو چ+د ويرجع للتأكيد)، "
                    "الأساسي يقود، المساعد يساعد تحت قيادته، وقائد المنطقة والظابط يراجعوا، "
                    "والغلطات بيرجعها المراجع لنفس الثنائي يصلّحها — والمفاتيح بتتوزع بالتناوب الأقل استخدامًا من غير ازدحام."),
    }
