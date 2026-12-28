"""ZiMiL v2.4.4 Smart Study Coach (`study_coach.py`) — «علّمني خطوة بخطوة».

Automatically turns verified knowledge facts into interactive **Spaced-Repetition** flashcards
(`1 -> 3 -> 7 -> 14 -> 30` days) with plain, jargon-free Arabic explanations!
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_INTERVALS = (1, 3, 7, 14, 30)


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS study_cards ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT UNIQUE NOT NULL, answer TEXT NOT NULL, "
        "step INTEGER DEFAULT 0, due_at TEXT NOT NULL, created_at TEXT DEFAULT (datetime('now')))"
    )


def generate_cards_from_knowledge(db_path: Path, *, limit: int = 10) -> dict[str, Any]:
    """Create flashcards automatically from verified local knowledge facts (0 API)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5)
    created = 0
    try:
        _ensure_table(conn)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "verified_knowledge" not in tables:
            return {"ok": True, "created": 0, "note": "لا توجد دروس موثّقة بعد — أضف أول درس ليتم تحويله لبطاقات مراجعة تلقائياً."}
        due = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
        for topic, claim, src in conn.execute(
            "SELECT topic, claim, source_url FROM verified_knowledge WHERE status='active' ORDER BY id DESC LIMIT ?",
            (max(1, min(30, int(limit))),),
        ):
            q = f"ما أهم خلاصة موثّقة حول: «{str(topic)[:80]}»؟"
            a = f"{claim}\n(المصدر: {src})"
            cur = conn.execute(
                "INSERT OR IGNORE INTO study_cards(question, answer, step, due_at) VALUES(?,?,0,?)",
                (q, a, due),
            )
            created += int(cur.rowcount or 0)
        conn.commit()
        return {"ok": True, "created": created, "schedule_days": list(_INTERVALS)}
    finally:
        conn.close()


def review_study_card(db_path: Path, card_id: int, remembered: bool) -> dict[str, Any]:
    """Advance or reset a study card's spaced-repetition interval in plain Arabic."""
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        _ensure_table(conn)
        row = conn.execute("SELECT step FROM study_cards WHERE id=?", (int(card_id),)).fetchone()
        if not row:
            return {"ok": False, "error": "البطاقة غير موجودة."}
        next_step = min(len(_INTERVALS) - 1, int(row[0]) + 1) if remembered else 0
        days = _INTERVALS[next_step]
        due = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")
        conn.execute("UPDATE study_cards SET step=?, due_at=? WHERE id=?", (next_step, due, int(card_id)))
        conn.commit()
        return {
            "ok": True,
            "card_id": int(card_id),
            "next_review_days": days,
            "due_at": due,
            "message": f"ممتاز! هذكّرك بيها تاني بعد {days} يوم ({due})." if remembered else "ولا يهمك! هراجعها معاك بكرة عشان تثبت صح.",
        }
    finally:
        conn.close()


def list_due_study_cards(db_path: Path, *, limit: int = 20) -> list[dict[str, Any]]:
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT id, question, answer, step, due_at FROM study_cards ORDER BY due_at ASC, id DESC LIMIT ?",
            (max(1, min(50, int(limit))),),
        ).fetchall()
        return [
            {"id": r[0], "question": r[1], "answer": r[2], "step": r[3], "due_at": r[4], "next_days": _INTERVALS[min(int(r[3]), len(_INTERVALS) - 1)]}
            for r in rows
        ]
    finally:
        conn.close()
