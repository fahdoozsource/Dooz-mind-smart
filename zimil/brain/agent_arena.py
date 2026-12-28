"""ZiMiL v2.4.2 Agent Arena (`agent_arena.py`):
Fair, transparent Rank / Reward / Penalty / Peer-Vote / 3-Strike Probation & Tool Approval system.

Design principle (zero overlap!):
- Uses existing `مرصاد` (evidence/error reviewer) and `HR أفندي` (trainer & fairness board)
  instead of adding a duplicate "police" agent.
- Anti-injustice rule: 1 mistake = gentle note only; 3 consecutive mistakes = automatic probation
  (mandatory `مرصاد` review + 3 training drills from `HR أفندي` before returning to full rank).
- Every promotion, penalty, pardon, and peer vote writes a human-readable audit log explaining WHY.
- Confirmed mistakes also feed `offline_vault.py` so ALL 14 agents learn together.
- Tool Discovery & Approval Queue: agents propose new/updated free tools — owner approves/rejects.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

RANKS: list[tuple[int, str, str]] = [
    (280, "بطل الفريق", "👑"),
    (180, "خبير", "💎"),
    (100, "متميّز", "⭐"),
    (50, "متعاون", "🔹"),
    (0, "مبتدئ", "🌱"),
]

STRIKE_LIMIT = 3


def rank_for_points(points: int) -> dict[str, Any]:
    pts = max(0, int(points))
    for threshold, label, icon in RANKS:
        if pts >= threshold:
            return {"label": label, "icon": icon, "threshold": threshold}
    return {"label": "مبتدئ", "icon": "🌱", "threshold": 0}


def _conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=5)
    con.row_factory = sqlite3.Row
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS arena_agents (
            agent_id TEXT PRIMARY KEY,
            points INTEGER NOT NULL DEFAULT 60,
            consecutive_errors INTEGER NOT NULL DEFAULT 0,
            total_rewards INTEGER NOT NULL DEFAULT 0,
            total_penalties INTEGER NOT NULL DEFAULT 0,
            saver_badges INTEGER NOT NULL DEFAULT 0,
            probation INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS arena_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            action TEXT NOT NULL,
            delta INTEGER NOT NULL DEFAULT 0,
            reason TEXT NOT NULL,
            actor TEXT NOT NULL,
            peer_votes TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tool_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            why TEXT NOT NULL,
            free_alt TEXT NOT NULL DEFAULT '',
            install_cmd TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            owner_note TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        """
    )
    return con


def _ensure_all_agents(con: sqlite3.Connection) -> None:
    from zimil.brain.agents import AGENT_ROSTER
    now = time.time()
    for ag in AGENT_ROSTER:
        con.execute(
            "INSERT OR IGNORE INTO arena_agents (agent_id, points, updated_at) VALUES (?, 60, ?)",
            (ag["id"], now),
        )


def get_arena_board(db_path: Path) -> dict[str, Any]:
    """Return full ranked scoreboard, transparent event history, and pending tool requests."""
    from zimil.brain.agents import AGENT_ROSTER
    meta = {a["id"]: a for a in AGENT_ROSTER}
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_all_agents(con)
        con.commit()
        rows = con.execute("SELECT * FROM arena_agents ORDER BY points DESC, agent_id ASC").fetchall()
        events = con.execute("SELECT * FROM arena_events ORDER BY id DESC LIMIT 25").fetchall()
        reqs = con.execute("SELECT * FROM tool_requests ORDER BY id DESC LIMIT 20").fetchall()

    board = []
    for r in rows:
        info = meta.get(r["agent_id"], {"name": r["agent_id"], "role": "", "icon": "🤖"})
        rk = rank_for_points(r["points"])
        board.append({
            "agent_id": r["agent_id"],
            "name": info["name"],
            "icon": info.get("icon", "🤖"),
            "role": info.get("role", ""),
            "points": r["points"],
            "rank": rk["label"],
            "rank_icon": rk["icon"],
            "consecutive_errors": r["consecutive_errors"],
            "total_rewards": r["total_rewards"],
            "total_penalties": r["total_penalties"],
            "saver_badges": r["saver_badges"],
            "probation": bool(r["probation"]),
        })
    return {
        "ok": True,
        "board": board,
        "events": [
            {
                "id": e["id"],
                "agent_id": e["agent_id"],
                "name": meta.get(e["agent_id"], {}).get("name", e["agent_id"]),
                "action": e["action"],
                "delta": e["delta"],
                "reason": e["reason"],
                "actor": e["actor"],
                "peer_votes": json.loads(e["peer_votes"] or "{}"),
                "created_at": e["created_at"],
            }
            for e in events
        ],
        "tool_requests": [dict(q) for q in reqs],
    }


def record_arena_outcome(
    db_path: Path,
    agent_id: str,
    action: str,
    reason: str,
    *,
    actor: str = "trainer",
    delta: int | None = None,
    peer_votes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Apply fair reward/mistake/pardon/saver_badge with 3-strike protection & audit log."""
    act = str(action or "").strip().lower()
    if act not in ("reward", "mistake", "penalize", "pardon", "saver_badge"):
        raise ValueError("نوع الإجراء غير صالح.")
    why = str(reason or "").strip()[:320] or "تقييم دوري"
    now = time.time()

    with contextlib.closing(_conn(db_path)) as con:
        _ensure_all_agents(con)
        row = con.execute("SELECT * FROM arena_agents WHERE agent_id=?", (agent_id,)).fetchone()
        if not row:
            raise ValueError(f"الوكيل غير موجود: {agent_id}")

        pts = int(row["points"])
        errs = int(row["consecutive_errors"])
        rew = int(row["total_rewards"])
        pen = int(row["total_penalties"])
        badges = int(row["saver_badges"])
        prob = int(row["probation"])
        actual_delta = 0

        if act == "reward":
            actual_delta = delta if delta is not None else 15
            pts += actual_delta
            errs = 0
            rew += 1
            if prob and pts >= 60:
                prob = 0
        elif act == "saver_badge":
            actual_delta = 10
            pts += 10
            badges += 1
            errs = 0
        elif act == "mistake":
            errs += 1
            if errs >= STRIKE_LIMIT:
                actual_delta = -20
                pts = max(0, pts - 20)
                pen += 1
                prob = 1
                why = f"[3 أخطاء متتالية — وضع مراقبة تلقائي] {why}"
            else:
                actual_delta = 0
                why = f"[تنبيه لطيف {errs}/{STRIKE_LIMIT} — بدون ظلم أو عقاب فوري] {why}"
        elif act == "penalize":
            actual_delta = -(abs(delta) if delta else 15)
            pts = max(0, pts + actual_delta)
            pen += 1
            prob = 1
        elif act == "pardon":
            actual_delta = 10 if pts < 60 else 0
            pts += actual_delta
            errs = 0
            prob = 0

        con.execute(
            """UPDATE arena_agents
               SET points=?, consecutive_errors=?, total_rewards=?, total_penalties=?,
                   saver_badges=?, probation=?, updated_at=?
               WHERE agent_id=?""",
            (pts, errs, rew, pen, badges, prob, now, agent_id),
        )
        con.execute(
            """INSERT INTO arena_events (agent_id, action, delta, reason, actor, peer_votes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (agent_id, act, actual_delta, why, actor, json.dumps(peer_votes or {}, ensure_ascii=False), now),
        )
        con.commit()

    # Cross-agent mutual learning: confirmed errors enter the shared offline vault
    if act in ("penalize", "mistake") and prob:
        try:
            from zimil.memory.offline_vault import record_vault_entry
            record_vault_entry(
                "arena_lesson",
                f"درس من مراجعة {agent_id}",
                why,
                domain="agent_quality",
                source=actor,
                vault_path=db_path.parent / "learning_vault.jsonl",
            )
        except Exception:
            pass

    return {
        "ok": True,
        "agent_id": agent_id,
        "action": act,
        "delta": actual_delta,
        "points": pts,
        "rank": rank_for_points(pts)["label"],
        "consecutive_errors": errs,
        "probation": bool(prob),
        "reason": why,
    }


def submit_tool_request(
    db_path: Path,
    agent_id: str,
    tool_name: str,
    why: str,
    *,
    free_alt: str = "",
    install_cmd: str = "",
) -> dict[str, Any]:
    """Queue a new/updated tool proposal for explicit OWNER approval."""
    name = str(tool_name or "").strip()[:80]
    reason = str(why or "").strip()[:400]
    if not name or not reason:
        raise ValueError("اسم الأداة والسبب مطلوبان.")
    with contextlib.closing(_conn(db_path)) as con:
        cur = con.execute(
            """INSERT INTO tool_requests (agent_id, tool_name, why, free_alt, install_cmd, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (agent_id, name, reason, str(free_alt)[:200], str(install_cmd)[:240], time.time()),
        )
        rid = cur.lastrowid
        con.commit()
    return {"ok": True, "id": rid, "tool_name": name, "status": "pending"}


def decide_tool_request(db_path: Path, req_id: int, approve: bool, owner_note: str = "") -> dict[str, Any]:
    status = "approved" if approve else "rejected"
    with contextlib.closing(_conn(db_path)) as con:
        row = con.execute("SELECT * FROM tool_requests WHERE id=?", (int(req_id),)).fetchone()
        if not row:
            raise ValueError("الطلب غير موجود.")
        con.execute("UPDATE tool_requests SET status=?, owner_note=? WHERE id=?", (status, str(owner_note)[:240], int(req_id)))
        con.commit()
    return {"ok": True, "id": int(req_id), "status": status, "install_cmd": row["install_cmd"] if approve else ""}
