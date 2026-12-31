"""ZiMiL v2.4.2 Termux Error Explainer & Live Owner Error Inbox (`termux_helper.py`).

1) Turns confusing Termux / Python / Git / Telegram errors into crisp, beginner-friendly
   Egyptian Arabic guidance: (1) الغلط فين؟ (2) السبب ببساطة (3) الحل + كود إصلاح جاهز للنسخ!
2) Persistent OWNER-ONLY Error Inbox (`termux_error_inbox` SQLite table):
   - Any failed Termux command shows up immediately inside ZiMiL with exact cause,
     copy-paste `fix_cmd`, and honest importance rating (`critical_must` / `normal_should` / `low_optional`).
   - Once resolved or dismissed, it disappears from the active inbox!
   - Auto-records verified lessons into `knowledge_autopilot.py` so ZiMiL keeps getting smarter.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

# (match keywords, where, why, steps, copy_paste_fix_cmd, importance_level, importance_score)
_PATTERNS: list[tuple[tuple[str, ...], str, str, list[str], str, str, int]] = [
    (
        (
            "tg-poll is not running",
            "tg_poll is not running",
            "bot not responding",
            "bot is not responding",
            "البوت لا يرد",
            "البوت مش بيرد",
            "بوت مش بيرد",
            "صمت البوت",
            "البوت صامت",
        ),
        "صمت بوت تيليجرام: عملية tg_poll (الاستلام) واقفة",
        "الخادم والويب لوحدهما مش كفاية — الاستلام من تيليجرام عملية tg_poll منفصلة (scripts/tg_poll.py) وrestart.sh يقتل web_app فقط ولا يعيد تشغيلها، فأي موت للعملية = صمت تام بدون أي رسالة خطأ.",
        [
            "أعد تشغيل الاستلام: dooz tg-poll stop ثم dooz tg-poll start",
            "تأكد بالحالة: dooz tg-poll status — لازم يقولك شغّالة في الخلفية",
            "اختبر في تيليجرام: ابعت «بقولك يا زميل» وتأكد إن البوت رد فوراً",
        ],
        "dooz tg-poll stop && dooz tg-poll start && dooz tg-poll status",
        "critical_must",
        99,
    ),
    (
        ("does not resolve", "temporary failure in name resolution", "resolve host"),
        "DNS شبكة الموبايل لسه مش شايف رابط النفق المؤقت",
        "روابط trycloudflare.com الجديدة بتاخد 5–15 ثانية عشان تسمّع في DNS، أو بعض شبكات الموبايل بتعطّلها.",
        ["شغّل: zimil tg-poll (أو dooz tg-poll) في الخلفية بدون نفق نهائياً", "أو استنى 15 ثانية وجرّب: zimil tg-hook"],
        "zimil tg-poll",
        "normal_should",
        70,
    ),
    (
        ("modulenotfounderror", "no module named"),
        "ملف بايثون أو مكتبة ناقصة",
        "مجلد التشغيل مش مظبوط أو آخر تحديث لسه ما اتسحبش.",
        ["ادخل ~/zimil واسحب آخر تحديث ثم أعد التشغيل"],
        "cd ~/zimil && git pull origin main && zimil update",
        "critical_must",
        95,
    ),
    (
        ("address already in use", "errno 98"),
        "السيرفر شغّال بالفعل على نفس البورت (8080)",
        "في نسخة قديمة من ZiMiL لسه مفتوحة في الخلفية.",
        ["اقفل النسخة القديمة وشغّل التحديث"],
        "zimil stop && zimil restart",
        "normal_should",
        75,
    ),
    (
        ("permission denied", "eacces"),
        "مفيش صلاحية تشغيل للملف",
        "السكربت محتاج علامة executable (+x) أو بتحاول تكتب برّه ~/zimil.",
        ["أضف صلاحية التشغيل للسكربتات"],
        "chmod +x ~/zimil/scripts/*.sh ~/zimil/scripts/*.py",
        "critical_must",
        90,
    ),
    (
        ("telegram_bot_token", "unauthorized", "401"),
        "توكن بوت تيليجرام ناقص أو اتغيّر",
        "ملف .env مفهوش TELEGRAM_BOT_TOKEN أو التوكن اتمسح من BotFather.",
        ["حدّث التوكن بأمان وأعد تشغيل السيرفر"],
        "zimil key set TELEGRAM_BOT_TOKEN && zimil restart",
        "critical_must",
        96,
    ),
    (
        ("unable to locate package sqlite3", "package sqlite3"),
        "في Termux اسم الحزمة sqlite مش sqlite3!",
        "مستودعات Termux بتسمي أداة SQLite باسم sqlite فقط (وبالأساس بايثون فيه sqlite3 مدمج بدون تثبيت).",
        ["شغّل: pkg install -y sqlite", "وللتأكد: sqlite3 --version"],
        "pkg install -y sqlite && sqlite3 --version",
        "low_optional",
        35,
    ),
    (
        ("no command zimil found", "zimil: command not found"),
        "اختصار zimil لسه ما اتثبتش في Termux",
        "التحديث الجديد ما اتسحبش لسه أو ما شغّلتش سكربت التثبيت عشان يعمل رابط zimil بجانب dooz.",
        ["اسحب التحديث وشغّل install_termux.sh مرة واحدة"],
        "cd ~/zimil && git pull origin main && bash scripts/install_termux.sh && zimil logo",
        "normal_should",
        80,
    ),
    (
        ("merge conflict", "your local changes would be overwritten"),
        "في تعديل محلي متعارض مع تحديث GitHub",
        "في ملف اتعدّل محلياً قبل git pull.",
        ["احفظ التعديل مؤقتاً واسحب النسخة الرسمية"],
        "cd ~/zimil && git stash && git pull origin main && zimil update",
        "critical_must",
        92,
    ),
]

_IMP_LABELS = {
    "critical_must": "🔴 مهم جداً — لازم يتصلّح عشان يشتغل صح",
    "normal_should": "🟡 عادي / مُستحسن — يحسّن الأداء والاستقرار",
    "low_optional": "🟢 بسيط / اختياري — مش معطّل المشروع",
}


def explain_termux_error(raw_error: str) -> dict[str, Any]:
    """Return simple Arabic explanation + copy-paste fix cmd + importance rating."""
    low = str(raw_error or "").lower()
    for keys, where, why, steps, fix_cmd, imp, score in _PATTERNS:
        if any(k in low for k in keys):
            return {
                "ok": True,
                "matched": True,
                "where": where,
                "why": why,
                "steps": steps,
                "fix_cmd": fix_cmd,
                "importance": imp,
                "importance_label": _IMP_LABELS[imp],
                "importance_score": score,
            }
    return {
        "ok": True,
        "matched": False,
        "where": "خطأ غير معروف تلقائياً",
        "why": "محتاج نشوف السطر اللي فيه كلمة Error أو Traceback بالكامل.",
        "steps": ["انسخ آخر 10 سطور من شاشة Termux وابعتها لـ ZiMiL وهيقولك الغلط فين والحل فوراً."],
        "fix_cmd": "zimil status",
        "importance": "normal_should",
        "importance_label": _IMP_LABELS["normal_should"],
        "importance_score": 55,
    }


def _ensure_inbox(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS termux_error_inbox ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, command TEXT, raw_error TEXT, "
        "where_txt TEXT, why_txt TEXT, fix_cmd TEXT, importance TEXT, "
        "importance_score INTEGER, status TEXT NOT NULL DEFAULT 'open', "
        "created_at TEXT DEFAULT (datetime('now')), resolved_at TEXT)"
    )


def log_termux_error(db_path: Path, command: str, raw_error: str) -> dict[str, Any]:
    """Save a failed Termux command into the owner-only live inbox + learn from it!"""
    ex = explain_termux_error(raw_error)
    conn = None
    eid = 0
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_inbox(conn)
        cur = conn.execute(
            "INSERT INTO termux_error_inbox(command, raw_error, where_txt, why_txt, fix_cmd, importance, importance_score) "
            "VALUES(?,?,?,?,?,?,?)",
            (
                str(command or "")[:200],
                str(raw_error or "")[:800],
                ex["where"],
                ex["why"],
                ex["fix_cmd"],
                ex["importance"],
                int(ex["importance_score"]),
            ),
        )
        conn.commit()
        eid = int(cur.lastrowid)
    finally:
        if conn is not None:
            conn.close()

    # Best-effort self-learning record (never blocks error logging)
    if ex["matched"]:
        try:
            from zimil.memory.knowledge_autopilot import verify_and_store_finding
            verify_and_store_finding(
                db_path,
                topic=f"termux_fix_{ex['importance']}",
                claim=f"{ex['where']} — الحل: {ex['fix_cmd']}",
                source_url="https://termux.dev/en/docs/",
                agent_id="engineer",
            )
        except Exception:
            pass

    return {"ok": True, "id": eid, **ex}


def list_active_termux_errors(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    """Return ONLY unresolved Termux errors, sorted by importance descending."""
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_inbox(conn)
        rows = conn.execute(
            "SELECT id, command, raw_error, where_txt, why_txt, fix_cmd, importance, importance_score, created_at "
            "FROM termux_error_inbox WHERE status = 'open' ORDER BY importance_score DESC, id DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
        return [
            {
                "id": r[0], "command": r[1], "raw_error": r[2], "where": r[3], "why": r[4],
                "fix_cmd": r[5], "importance": r[6], "importance_label": _IMP_LABELS.get(r[6], r[6]),
                "importance_score": r[7], "created_at": r[8],
            }
            for r in rows
        ]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def resolve_termux_error(db_path: Path, error_id: int, status: str = "resolved") -> dict[str, Any]:
    """Mark an error resolved or dismissed so it vanishes cleanly from the active inbox."""
    st = "dismissed" if status == "dismissed" else "resolved"
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_inbox(conn)
        conn.execute(
            "UPDATE termux_error_inbox SET status = ?, resolved_at = datetime('now') WHERE id = ?",
            (st, int(error_id)),
        )
        conn.commit()
        return {"ok": True, "id": int(error_id), "status": st}
    finally:
        if conn is not None:
            conn.close()
