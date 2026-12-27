"""Record 32: owner's standing rules store + user reports store.

Rules: Fahd dictates rules in his own words (teach-back in the private
owner chat), confirms, and they are saved here grouped by category so
every rule sits with its kind. The الظابط (rules officer agent) reviews
all agents against them; the active block is injected into ZiMiL's
system prompt (internal — never quoted to users).

Reports: any logged-in user can flag a problem on any ZiMiL reply
(text / photo / video <= 5 min / voice note); the owner reviews them in
the control panel.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()

RULE_CATEGORIES: list[str] = [
    "القواعد والانضباط",
    "الردود والأخطاء",
    "الأمان والخصوصية",
    "الذاكرة والتعلم",
    "الأدوات والتثبيت",
    "الصوت والبصمة",
    "الواجهة والتصميم",
    "عام",
]

_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("الردود والأخطاء", ("رد", "غلط", "خطأ", "أخطاء", "نص مشوه", "إملاء", "ترجمة", "أسلوب الرد")),
    ("الأمان والخصوصية", ("أمان", "امان", "خصوصية", "مفتاح", "توكن", "باسورد", "كلمة مرور", "سرّي", "سري")),
    ("الذاكرة والتعلم", ("ذاكرة", "درس", "تعلم", "اتعلم", "افتكر", "تذكر", "حفظ", "بوابة")),
    ("الأدوات والتثبيت", ("أداة", "ادوات", "تثبيت", "install", "github", "termux", "ترمكس", "بايثون", "حزمة")),
    ("الصوت والبصمة", ("صوت", "بصمة", "فويس", "مايك", "نبرة", "تكلم", "اتكلم", "اسمع")),
    ("الواجهة والتصميم", ("واجهة", "تصميم", "زر", "زرار", "شكل", "مكان", "صفحة", "لون", "أفاتار", "مجسم")),
    ("القواعد والانضباط", ("قاعدة", "قواعد", "وكيل", "وكلاء", "مراجعة", "انضباط", "ظابط", "التزام", "ممنوع")),
]


def suggest_category(text: str) -> str:
    low = str(text or "")
    for cat, words in _CATEGORY_HINTS:
        if any(w in low for w in words):
            return cat
    return "عام"


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


class RulesStore:
    """Owner standing rules, grouped by category (Record 32)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._ensure()

    def _ensure(self) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS owner_rules (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'عام',
                        applies_to TEXT NOT NULL DEFAULT 'all',
                        status TEXT NOT NULL DEFAULT 'active',
                        source TEXT NOT NULL DEFAULT 'owner',
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()

    def create(
        self,
        body: str,
        *,
        title: str = "",
        category: str = "",
        applies_to: str = "all",
        source: str = "owner",
    ) -> dict[str, Any]:
        text = (body or "").strip()
        if len(text) < 3:
            raise ValueError("نص القاعدة قصير جداً.")
        cat = category if category in RULE_CATEGORIES else suggest_category(text)
        ttl = (title or "").strip() or text.split("\n")[0][:60]
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO owner_rules (title, body, category, applies_to, status, source, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
                    (ttl, text, cat, applies_to or "all", source, now, now),
                )
                conn.commit()
                rid = int(cur.lastrowid or 0)
        return self.get(rid) or {}

    def get(self, rule_id: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM owner_rules WHERE id = ?", (rule_id,)).fetchone()
        return dict(row) if row else None

    def list_rules(self, *, include_deleted: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM owner_rules"
        if not include_deleted:
            sql += " WHERE status != 'deleted'"
        sql += " ORDER BY category, id"
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]

    def list_grouped(self) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {c: [] for c in RULE_CATEGORIES}
        for r in self.list_rules():
            grouped.setdefault(str(r.get("category") or "عام"), []).append(r)
        return {k: v for k, v in grouped.items() if v}

    def update(self, rule_id: int, **fields: Any) -> dict[str, Any] | None:
        allowed = {"title", "body", "category", "applies_to", "status"}
        patch = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not patch:
            return self.get(rule_id)
        if "category" in patch and patch["category"] not in RULE_CATEGORIES:
            patch["category"] = suggest_category(str(patch.get("body") or ""))
        patch["updated_at"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in patch)
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(f"UPDATE owner_rules SET {sets} WHERE id = ?", (*patch.values(), rule_id))
                conn.commit()
        return self.get(rule_id)

    def delete(self, rule_id: int) -> dict[str, Any] | None:
        return self.update(rule_id, status="deleted")

    def active_prompt_block(self, *, max_chars: int = 4000) -> str:
        grouped = self.list_grouped()
        if not grouped:
            return ""
        parts: list[str] = []
        for cat, rules in grouped.items():
            lines = [f"[{cat}]"]
            for r in rules:
                who = str(r.get("applies_to") or "all")
                scope = "" if who in ("all", "") else f" (تخص: {who})"
                lines.append(f"- {str(r.get('body') or '').strip()}{scope}")
            parts.append("\n".join(lines))
        block = "\n\n".join(parts)
        return block[:max_chars]


class ReportsStore:
    """User problem reports attached to ZiMiL replies (Record 32)."""

    def __init__(self, db_path: Path, reports_dir: Path) -> None:
        self.db_path = Path(db_path)
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._ensure()

    def _ensure(self) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_reports (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL DEFAULT '',
                        username TEXT NOT NULL DEFAULT '',
                        chat_id TEXT NOT NULL DEFAULT '',
                        reply_excerpt TEXT NOT NULL DEFAULT '',
                        note TEXT NOT NULL DEFAULT '',
                        media_json TEXT NOT NULL DEFAULT '[]',
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()

    def create(
        self,
        *,
        user_id: str,
        username: str = "",
        chat_id: str = "",
        reply_excerpt: str = "",
        note: str = "",
        media: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "INSERT INTO user_reports (user_id, username, chat_id, reply_excerpt, note, media_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        user_id,
                        username,
                        str(chat_id or "")[:80],
                        str(reply_excerpt or "")[:600],
                        str(note or "")[:2000],
                        json.dumps(media or [], ensure_ascii=False),
                        now,
                    ),
                )
                conn.commit()
                rid = int(cur.lastrowid or 0)
        return self.get(rid) or {"id": rid}

    def get(self, report_id: int) -> dict[str, Any] | None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM user_reports WHERE id = ?", (report_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        try:
            out["media"] = json.loads(str(out.pop("media_json") or "[]"))
        except Exception:
            out["media"] = []
        return out

    def list_reports(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT * FROM user_reports ORDER BY id DESC LIMIT ?", (int(limit),)
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            try:
                d["media"] = json.loads(str(d.pop("media_json") or "[]"))
            except Exception:
                d["media"] = []
            out.append(d)
        return out

    def set_media(self, report_id: int, media: list[dict[str, Any]]) -> None:
        with _LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "UPDATE user_reports SET media_json = ? WHERE id = ?",
                    (json.dumps(media or [], ensure_ascii=False), int(report_id)),
                )
                conn.commit()

    def report_dir(self, report_id: int) -> Path:
        d = self.reports_dir / str(int(report_id))
        d.mkdir(parents=True, exist_ok=True)
        return d
