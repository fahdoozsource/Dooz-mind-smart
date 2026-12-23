"""Zimil Ai v2.5.0 Unified Cross-Channel Synced Reminders (`sync_reminders.py`):
Single SQLite source of truth for bills, renewals, warranties, appointments, and tasks.
Create/edit/snooze/complete from ANY channel (Web UI, PWA Service Worker, Telegram Bot,
or external Calendar via live `.ics` subscription) — every change bumps `version` &
`updated_at` so ALL connected channels stay instantly synchronized with zero duplicates.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

_VALID_STATUS = ("open", "snoozed", "done", "deleted")
_DATE_RE = re.compile(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b")
_ALT_DATE_RE = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b")
_AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:جنيه|ج\.?م|egp|usd|\$|ريال|sar)", re.I)


def _conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=8)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    return con


def _ensure_tables(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS synced_reminders (
          uid TEXT PRIMARY KEY,
          user_id TEXT NOT NULL,
          title TEXT NOT NULL,
          due_date TEXT NOT NULL,
          due_time TEXT NOT NULL DEFAULT '09:00',
          amount TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'general',
          notes TEXT NOT NULL DEFAULT '',
          channels TEXT NOT NULL DEFAULT 'web,pwa,telegram,calendar',
          status TEXT NOT NULL DEFAULT 'open',
          source_channel TEXT NOT NULL DEFAULT 'web',
          version INTEGER NOT NULL DEFAULT 1,
          notified_stages TEXT NOT NULL DEFAULT '',
          updated_at REAL NOT NULL,
          created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rem_user_ver ON synced_reminders(user_id, version);
        CREATE INDEX IF NOT EXISTS idx_rem_due ON synced_reminders(user_id, due_date, status);
        """
    )


def _normalize_date(raw: str) -> str:
    s = str(raw or "").strip()
    m = _DATE_RE.search(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return dt.date(y, mo, d).isoformat()
    m2 = _ALT_DATE_RE.search(s)
    if m2:
        d, mo, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        return dt.date(y, mo, d).isoformat()
    raise ValueError("اكتب تاريخ صحيح بصيغة YYYY-MM-DD (مثال: 2027-01-15).")


def parse_invoice_due_date(text: str) -> dict[str, str]:
    """Extract likely due date & amount from OCR receipt or free Arabic/English text."""
    txt = str(text or "")
    due = ""
    try:
        due = _normalize_date(txt)
    except ValueError:
        due = ""
    m_amt = _AMOUNT_RE.search(txt)
    amount = m_amt.group(0).strip() if m_amt else ""
    return {"due_date": due, "amount": amount}


def _next_version(con: sqlite3.Connection, user_id: str) -> int:
    row = con.execute("SELECT COALESCE(MAX(version), 0) AS v FROM synced_reminders WHERE user_id=?", (user_id,)).fetchone()
    return int(row["v"]) + 1


def create_reminder(
    db_path: Path,
    user_id: str,
    title: str,
    due_date: str,
    due_time: str = "09:00",
    amount: str = "",
    category: str = "general",
    notes: str = "",
    channels: str = "web,pwa,telegram,calendar",
    source_channel: str = "web",
) -> dict[str, Any]:
    t = str(title or "").strip()[:160]
    if len(t) < 2:
        raise ValueError("عنوان التذكير مطلوب.")
    iso_d = _normalize_date(due_date)
    tm = re.sub(r"[^0-9:]", "", str(due_time or "09:00"))[:5] or "09:00"
    uid = "rem-" + uuid.uuid4().hex[:12]
    now = time.time()
    clean_ch = ",".join(sorted({c.strip().lower() for c in str(channels or "").split(",") if c.strip() in ("web", "pwa", "telegram", "calendar")})) or "web,pwa,telegram,calendar"
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        ver = _next_version(con, user_id)
        con.execute(
            """INSERT INTO synced_reminders
               (uid, user_id, title, due_date, due_time, amount, category, notes, channels,
                status, source_channel, version, notified_stages, updated_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, '', ?, ?)""",
            (uid, user_id, t, iso_d, tm, str(amount or "")[:40], str(category or "general")[:40],
             str(notes or "")[:400], clean_ch, str(source_channel or "web")[:24], ver, now, now),
        )
        con.commit()
        row = con.execute("SELECT * FROM synced_reminders WHERE uid=?", (uid,)).fetchone()
    return dict(row)


def update_reminder(
    db_path: Path,
    user_id: str,
    rem_uid: str,
    updates: dict[str, Any],
    source_channel: str = "web",
    expected_version: int | None = None,
) -> dict[str, Any]:
    """Update reminder atomically with optimistic version guard so channels never overwrite newer edits."""
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        row = con.execute("SELECT * FROM synced_reminders WHERE uid=? AND user_id=?", (rem_uid, user_id)).fetchone()
        if not row:
            raise KeyError("التذكير غير موجود.")
        cur_ver = int(row["version"])
        if expected_version is not None and int(expected_version) < cur_ver:
            return {"conflict": True, "latest": dict(row)}

        title = str(updates.get("title", row["title"])).strip()[:160] or row["title"]
        due_date = _normalize_date(updates["due_date"]) if "due_date" in updates and updates["due_date"] else row["due_date"]
        due_time = re.sub(r"[^0-9:]", "", str(updates.get("due_time", row["due_time"])))[:5] or row["due_time"]
        amount = str(updates.get("amount", row["amount"]))[:40]
        notes = str(updates.get("notes", row["notes"]))[:400]
        status = str(updates.get("status", row["status"])).strip().lower()
        if status not in _VALID_STATUS:
            status = row["status"]
        # Reset alert stages whenever due date changes so all channels re-alert cleanly on the new date!
        notified = "" if (due_date != row["due_date"] or status == "open") else row["notified_stages"]
        ver = _next_version(con, user_id)
        con.execute(
            """UPDATE synced_reminders
               SET title=?, due_date=?, due_time=?, amount=?, notes=?, status=?,
                   source_channel=?, version=?, notified_stages=?, updated_at=?
               WHERE uid=? AND user_id=?""",
            (title, due_date, due_time, amount, notes, status,
             str(source_channel or "web")[:24], ver, notified, time.time(), rem_uid, user_id),
        )
        con.commit()
        new_row = con.execute("SELECT * FROM synced_reminders WHERE uid=?", (rem_uid,)).fetchone()
    return {"conflict": False, "item": dict(new_row)}


def sync_reminders_since(db_path: Path, user_id: str, since_version: int = 0, include_deleted: bool = False) -> dict[str, Any]:
    """Delta sync payload consumed by Web UI, PWA Service Worker, Telegram, or future Android APK."""
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        if include_deleted or since_version > 0:
            rows = con.execute(
                "SELECT * FROM synced_reminders WHERE user_id=? AND version>? ORDER BY due_date ASC, due_time ASC",
                (user_id, max(0, int(since_version))),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM synced_reminders WHERE user_id=? AND status!='deleted' ORDER BY (status='done') ASC, due_date ASC, due_time ASC",
                (user_id,),
            ).fetchall()
        mx = con.execute("SELECT COALESCE(MAX(version), 0) AS v FROM synced_reminders WHERE user_id=?", (user_id,)).fetchone()
    return {"sync_version": int(mx["v"]), "items": [dict(r) for r in rows], "server_ts": round(time.time(), 2)}


def build_due_alerts(db_path: Path, user_id: str, today: dt.date | None = None, mark_sent: bool = False) -> list[dict[str, Any]]:
    """Return due-in-3-days and due-today alerts once per (uid, stage)."""
    ref = today or dt.date.today()
    alerts: list[dict[str, Any]] = []
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        rows = con.execute(
            "SELECT * FROM synced_reminders WHERE user_id=? AND status='open'",
            (user_id,),
        ).fetchall()
        for r in rows:
            try:
                due = dt.date.fromisoformat(r["due_date"])
            except ValueError:
                continue
            diff = (due - ref).days
            stage = "0d" if diff <= 0 else ("3d" if diff <= 3 else "")
            if not stage:
                continue
            seen = {s for s in str(r["notified_stages"] or "").split(",") if s}
            if stage in seen:
                continue
            label = "مستحق اليوم/متأخر" if stage == "0d" else f"باقي {diff} يوم"
            alerts.append({
                "uid": r["uid"],
                "title": r["title"],
                "due_date": r["due_date"],
                "amount": r["amount"],
                "stage": stage,
                "channels": r["channels"],
                "message": f"🔔 تذكير ({label}): {r['title']}" + (f" — {r['amount']}" if r["amount"] else "") + f" [{r['due_date']}]",
            })
            if mark_sent:
                seen.add(stage)
                con.execute("UPDATE synced_reminders SET notified_stages=? WHERE uid=?", (",".join(sorted(seen)), r["uid"]))
        if mark_sent and alerts:
            con.commit()
    return alerts


def export_ics_feed(db_path: Path, user_id: str) -> str:
    """Export live RFC 5545 iCalendar (.ics) feed so Google/Apple/Outlook Calendar stays synced."""
    data = sync_reminders_since(db_path, user_id, since_version=0, include_deleted=False)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Zimil Ai//Synced Reminders v2.5.0//AR",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Zimil Ai تذكيرات متزامنة",
    ]
    for it in data["items"]:
        if it["status"] in ("done", "deleted"):
            continue
        d = it["due_date"].replace("-", "")
        t = (it.get("due_time") or "09:00").replace(":", "").ljust(4, "0") + "00"
        desc = (it.get("notes") or "") + (f" | المبلغ: {it['amount']}" if it.get("amount") else "")
        esc_t = str(it["title"]).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", " ")
        esc_d = desc.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", " ")
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{it['uid']}@zimil.ai",
            f"SEQUENCE:{int(it['version'])}",
            f"DTSTART:{d}T{t}",
            f"SUMMARY:{esc_t}",
            f"DESCRIPTION:{esc_d}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
