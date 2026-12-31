"""Record 52 (owner): watch ZiMiL's people LIVE, inside the HQ.

The owner wants to see — live and in one easy place inside «المقرّ» —
who is using ZiMiL right now: how many, for how long, what they asked
for, what ZiMiL did, which tasks, where they are (country/network),
date and time, and their names. This module is that recorder +
summary. It is owner-only by design (the dashboard route checks
ownership); event details are kept short on purpose.

Place honesty: a private LAN address (192.168.x / 10.x / 172.16-31.x)
means "same local network" — that IS the truthful location. A public
address is reported as an external address without inventing a
country (country lookup would need an external geo service); the
owner sees the real signal, never a fabricated one.
"""

from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "usage_events.json"
_MAX_EVENTS = 3000
_DETAIL_MAX = 160


def _read_state() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"events": []}


def _write_state(state: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def place_for_ip(ip: str) -> str:
    ip = str(ip or "").strip()
    if not ip:
        return "غير معروف"
    if ip.startswith(("192.168.", "10.", "127.")):
        return "شبكة محلية (نفس الواي فاي)"
    if ip.startswith("172."):
        try:
            second = int(ip.split(".")[1])
        except Exception:
            second = -1
        if 16 <= second <= 31:
            return "شبكة محلية (نفس الواي فاي)"
    return "خارجي (عنوان عام)"


def record_event(
    user_id: str = "owner",
    user_name: str = "",
    *,
    kind: str = "chat",
    detail_ar: str = "",
    ip: str = "",
    ts: float | None = None,
) -> dict[str, Any]:
    state = _read_state()
    events = state.setdefault("events", [])
    ev = {
        "ts": float(ts if ts is not None else time.time()),
        "user_id": str(user_id or "owner")[:80],
        "user_name": str(user_name or user_id or "owner")[:80],
        "kind": str(kind or "chat")[:40],
        "detail_ar": " ".join(str(detail_ar or "").split())[:_DETAIL_MAX],
        "place_ar": place_for_ip(ip),
        "ip": str(ip or "")[:45],
    }
    events.append(ev)
    state["events"] = events[-_MAX_EVENTS:]
    _write_state(state)
    return ev


def _fmt_ts(ts: float) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def live_summary(*, now: float | None = None, active_window_sec: int = 900) -> dict[str, Any]:
    """Who is here now (last 15 min), per-user totals, latest timeline."""
    n = float(now if now is not None else time.time())
    events = _read_state().get("events", [])
    users: dict[str, dict[str, Any]] = {}
    for ev in events:
        uid = ev.get("user_id") or "owner"
        u = users.setdefault(uid, {
            "user_id": uid,
            "user_name": ev.get("user_name") or uid,
            "events": 0,
            "tasks": 0,
            "first_ts": ev["ts"],
            "last_ts": ev["ts"],
            "places_ar": [],
            "kinds": {},
        })
        u["events"] += 1
        if ev.get("kind") in ("chat", "task", "wake", "tool"):
            u["tasks"] += 1
        u["first_ts"] = min(u["first_ts"], ev["ts"])
        u["last_ts"] = max(u["last_ts"], ev["ts"])
        if ev.get("place_ar") and ev["place_ar"] not in u["places_ar"]:
            u["places_ar"].append(ev["place_ar"])
        u["kinds"][ev.get("kind", "")] = u["kinds"].get(ev.get("kind", ""), 0) + 1
        if ev.get("user_name") and ev["user_name"] != uid:
            u["user_name"] = ev["user_name"]
    out_users: list[dict[str, Any]] = []
    active_now = 0
    for u in users.values():
        minutes = max(0.0, (u["last_ts"] - u["first_ts"]) / 60.0)
        is_active = (n - u["last_ts"]) <= active_window_sec
        if is_active:
            active_now += 1
        out_users.append({
            "user_id": u["user_id"],
            "user_name": u["user_name"],
            "active_now": is_active,
            "events_total": u["events"],
            "tasks_total": u["tasks"],
            "minutes_seen": round(minutes, 1),
            "first_seen_ar": _fmt_ts(u["first_ts"]),
            "last_seen_ar": _fmt_ts(u["last_ts"]),
            "places_ar": u["places_ar"],
            "kinds": u["kinds"],
        })
    out_users.sort(key=lambda x: (x["active_now"], x["last_seen_ar"]), reverse=True)
    timeline = [
        {**ev, "at_ar": _fmt_ts(ev["ts"])}
        for ev in sorted(events, key=lambda e: e["ts"], reverse=True)[:30]
    ]
    return {
        "ok": True,
        "active_now_count": active_now,
        "users_total": len(out_users),
        "users": out_users,
        "timeline": timeline,
        "report_ar": (
            f"دلوقتي شغالين على زميل: {active_now}، ومجموع اللي وصلوا قبل كده: {len(out_users)}. "
            "التفاصيل الكاملة تحت (اسم/وقت/مدة/مهام/مكان)."
        ),
    }


_CAP_STATE = DATA_DIR / "cost_cap_state.json"


def _cap_read() -> dict[str, Any]:
    try:
        return json.loads(_CAP_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cap_write(state: dict[str, Any]) -> None:
    try:
        _CAP_STATE.parent.mkdir(parents=True, exist_ok=True)
        _CAP_STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def daily_cap_status(memory: Any = None) -> dict[str, Any]:
    """Record 59 (owner suggestion 2): the per-model USD ledger already
    lives in the memory usage_log (usage_summary). This adds the daily
    cap on top: env DOOZ_DAILY_COST_CAP_USD (unset/0 = off)."""
    cap = 0.0
    try:
        cap = float(os.environ.get("DOOZ_DAILY_COST_CAP_USD") or 0)
    except Exception:
        cap = 0.0
    today_usd: float | None = None
    if memory is not None:
        try:
            summ = memory.usage_summary(days=1)
            _t = (summ.get("today") or {}).get("cost_usd")
            today_usd = None if _t is None else float(_t)
        except Exception:
            today_usd = None
    return {"cap_usd": cap, "today_usd": today_usd,
            "exceeded": bool(cap > 0 and today_usd is not None and today_usd >= cap)}


def check_daily_cost_cap(memory: Any = None) -> dict[str, Any]:
    """Alert the owner once per day when today's spend crosses the cap.
    (Auto-switching to a cheaper model at the cap is staged with the
    true token-streaming surgery in the router.)"""
    st = daily_cap_status(memory)
    if st["exceeded"]:
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        if _cap_read().get("last_alert_day") != today:
            _cap_write({"last_alert_day": today, "cap_usd": st["cap_usd"], "today_usd": st["today_usd"]})
            try:
                record_event("owner", "", kind="cost_cap",
                             detail_ar=f"تكلفة النهاردة ${float(st['today_usd'] or 0):.2f} عدّت السقف اليومي ${st['cap_usd']:.2f}")
            except Exception:
                pass
            st["alerted_now"] = True
    return st
