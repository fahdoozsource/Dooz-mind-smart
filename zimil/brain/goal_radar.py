"""ZiMiL v2.4.5 Smart Daily Goals & Priorities (`goal_radar.py`) — 0 API!

Reads local SQLite tasks, reminders, and study cards to propose **3 crisp, realistic
daily priorities** every morning (ready for Web, Hub & Telegram digest!).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def build_daily_priorities(db_path: Path, *, limit: int = 3) -> dict[str, Any]:
    """Generate top 3 actionable priorities strictly from real local data (no hallucinated tasks!)."""
    priorities: list[dict[str, str]] = []
    if db_path.is_file():
        conn = sqlite3.connect(str(db_path), timeout=5)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "sync_reminders" in tables:
                for title, due in conn.execute(
                    "SELECT title, due_date FROM sync_reminders WHERE status='open' ORDER BY due_date ASC LIMIT 2"
                ):
                    priorities.append({"kind": "تذكير مستحق", "title": str(title)[:90], "detail": f"الموعد: {due}"})
            if "study_cards" in tables and len(priorities) < limit:
                today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                cnt = int(conn.execute("SELECT COUNT(*) FROM study_cards WHERE due_at <= ?", (today,)).fetchone()[0] or 0)
                if cnt > 0:
                    priorities.append({"kind": "مراجعة ذكية", "title": f"عندك {cnt} بطاقة مراجعة مستحقة النهاردة", "detail": "افتح /study لمراجعتها في دقيقتين."})
            if "verified_knowledge" in tables and len(priorities) < limit:
                pending = int(conn.execute("SELECT COUNT(*) FROM verified_knowledge WHERE status!='active'").fetchone()[0] or 0)
                if pending > 0:
                    priorities.append({"kind": "اعتماد معرفة", "title": f"راجع {pending} معلومة منتظرة موافقتك", "detail": "لتحديث ذاكرة ZiMiL الموثّقة."})
        except Exception:
            pass
        finally:
            conn.close()

    if not priorities:
        priorities = [
            {"kind": "بداية يوم", "title": "حدّد أهم هدف واحد عايز تنجزه النهاردة", "detail": "اكتب «ذكّرني بـ ...» أو استخدم /think لتقسيمه لخطوات."},
        ]

    return {
        "ok": True,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "priorities": priorities[: max(1, min(5, int(limit)))],
        "api_saved": True,
    }
