"""ZiMiL v2.4.3 Isolated Per-Chat Short-Term Memory & Action Confirmation (`conversation_memory.py`).

Fixes the real Telegram bug reported on v2.4.2:
- Previously Telegram sent only `[latest_message]` with zero memory, so:
    User: «افتح كاميرا»  ->  Bot: «هل أبدأ التنفيذ؟»
    User: «ابدا»          ->  Bot forgot the previous turn and printed a generic greeting!
- Now each `chat_id` keeps its own strictly isolated rolling window (last 8 turns) in SQLite,
  detects yes/start confirmations cleanly against `pending_action`, clears cleanly on `/reset`,
  and NEVER leaks context between users or between public guests and the owner.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

_CONFIRM_WORDS = (
    "ابدا", "ابدأ", "ايوه", "أيوه", "اه", "آه", "نعم", "موافق", "تمام", "ماشي", "يلا", "نفذ", "نفّذ",
    "شغل", "شغّل", "yes", "ok", "okay", "go", "start", "confirm", "do it",
)
_CANCEL_WORDS = ("لا", "لأ", "الغي", "ألغي", "إلغاء", "الغاء", "وقف", "بلاش", "مش عايز", "no", "cancel", "stop")

_SENSITIVE_PHONE_MAP: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("كاميرا", "الكاميرا", "camera", "صورني"),
        "camera",
        "تمام يا سيدي — وصلني تأكيدك لفتح الكاميرا! ملاحظة صادقة: من بوت تيليجرام وحده مقدرش أفتح كاميرا جهازك مباشرة لأمان Android؛ الميزة دي بتشتغل من تطبيق ZiMiL APK على الموبايل (مع إذن الكاميرا الصريح منك) أو من اختصار Termux:API.",
    ),
    (
        ("مايك", "المايك", "ميكروفون", "mic", "microphone", "سجل صوت"),
        "microphone",
        "تمام — وصلني تأكيدك للمايك! التسجيل المباشر يعمل من واجهة الويب أو تطبيق ZiMiL APK فقط بإذنك الصريح (تيليججرام بيستلم الرسائل الصوتية اللي بتبعتها بنفسك).",
    ),
    (
        ("واتساب", "whatsapp", "يوتيوب", "youtube", "جوجل", "google", "تطبيق"),
        "open_app",
        "تمام — وصلني تأكيدك لفتح التطبيق! فتح التطبيقات مباشرة متاح عبر تطبيق ZiMiL APK (Android Intents) أو أمر Termux `termux-open-url` بعد تفعيل إذن التطبيقات.",
    ),
)


def _norm(text: str) -> str:
    s = str(text or "").strip().lower()
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"[^\w\s\u0600-\u06FF]+", " ", s).strip()


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS chat_turns ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, role TEXT NOT NULL, "
        "content TEXT NOT NULL, ts TEXT DEFAULT (datetime('now')))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pending_actions ("
        "chat_id TEXT PRIMARY KEY, action_kind TEXT NOT NULL, original_text TEXT NOT NULL, "
        "reply_on_confirm TEXT NOT NULL, ts TEXT DEFAULT (datetime('now')))"
    )


def save_turn(db_path: Path, chat_id: str, role: str, content: str, *, keep_last: int = 8) -> None:
    cid = str(chat_id or "").strip()
    if not cid or not str(content or "").strip():
        return
    conn = None
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        conn.execute(
            "INSERT INTO chat_turns(chat_id, role, content) VALUES(?,?,?)",
            (cid, "assistant" if role == "assistant" else "user", str(content)[:1200]),
        )
        # Keep only the latest N rows per chat_id so SQLite stays tiny
        conn.execute(
            "DELETE FROM chat_turns WHERE chat_id = ? AND id NOT IN ("
            "SELECT id FROM chat_turns WHERE chat_id = ? ORDER BY id DESC LIMIT ?)",
            (cid, cid, max(2, int(keep_last))),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


def get_history(db_path: Path, chat_id: str, limit: int = 8) -> list[dict[str, str]]:
    cid = str(chat_id or "").strip()
    if not cid:
        return []
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        rows = conn.execute(
            "SELECT role, content FROM chat_turns WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (cid, max(1, min(16, int(limit)))),
        ).fetchall()
        rows.reverse()
        return [{"role": r[0], "content": r[1]} for r in rows]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def clear_chat_memory(db_path: Path, chat_id: str) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        conn.execute("DELETE FROM chat_turns WHERE chat_id = ?", (cid,))
        conn.execute("DELETE FROM pending_actions WHERE chat_id = ?", (cid,))
        conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


def maybe_set_pending_action(db_path: Path, chat_id: str, user_text: str, bot_reply: str) -> None:
    """Detect when a sensitive action confirmation question was asked and remember it!"""
    cid = str(chat_id or "").strip()
    if not cid:
        return
    u_low = _norm(user_text)
    r_low = str(bot_reply or "").lower()
    asks_confirm = any(w in r_low for w in ("هل أبدأ", "هل ابدا", "تأكيد", "موافقتك", "متأكد", "confirm"))
    if not asks_confirm:
        return

    matched_kind = "general_confirm"
    matched_reply = "تمام، وصلني تأكيدك بخصوص طلبك السابق! بس للتوضيح: من بوت تيليجرام التنفيذ الحساس على الموبايل نفسه يحتاج تطبيق ZiMiL APK أو موافقتك عبر Termux."
    for cues, kind, reply_txt in _SENSITIVE_PHONE_MAP:
        if any(c in u_low for c in cues):
            matched_kind, matched_reply = kind, reply_txt
            break

    conn = None
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        conn.execute(
            "INSERT INTO pending_actions(chat_id, action_kind, original_text, reply_on_confirm, ts) "
            "VALUES(?,?,?,?,datetime('now')) ON CONFLICT(chat_id) DO UPDATE SET "
            "action_kind=excluded.action_kind, original_text=excluded.original_text, "
            "reply_on_confirm=excluded.reply_on_confirm, ts=excluded.ts",
            (cid, matched_kind, str(user_text)[:200], matched_reply),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


def consume_pending_confirmation(db_path: Path, chat_id: str, user_text: str) -> dict[str, Any] | None:
    """If user replies 'ابدا / ايوه / موافق / لا' right after a confirmation prompt, handle it accurately!"""
    cid = str(chat_id or "").strip()
    norm = _norm(user_text)
    if not cid or not norm or len(norm.split()) > 4:
        return None
    is_yes = any(norm == w or norm.startswith(w + " ") for w in _CONFIRM_WORDS)
    is_no = any(norm == w or norm.startswith(w + " ") for w in _CANCEL_WORDS)
    if not (is_yes or is_no):
        return None

    conn = None
    row = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        row = conn.execute(
            "SELECT action_kind, original_text, reply_on_confirm FROM pending_actions "
            "WHERE chat_id = ? AND ts >= datetime('now','-15 minutes')",
            (cid,),
        ).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM pending_actions WHERE chat_id = ?", (cid,))
        conn.commit()
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()

    kind, orig, rep = str(row[0]), str(row[1]), str(row[2])
    if is_no:
        return {"handled": True, "confirmed": False, "action_kind": kind, "reply": f"تمام، لغيت تنفيذ «{orig}» ومش هعمل أي حاجة."}
    return {"handled": True, "confirmed": True, "action_kind": kind, "reply": rep}
