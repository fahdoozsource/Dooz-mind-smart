"""ZiMiL v2.4.2 Provider Quota & Health Meter (`provider_health.py`):
Tracks real latency, call counts, and rate-limit/error signals locally in SQLite
with ZERO extra API calls burned and ZERO secrets stored.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

_PROVIDER_ENV = {
    "gemini": ("GEMINI_API_KEY", "مجاني يومياً — أساسي للنص والصوت"),
    "groq": ("GROQ_API_KEY", "سريع جداً + Whisper لتفريغ الصوت مجاناً"),
    "openrouter": ("OPENROUTER_API_KEY", "موديلات مجانية متعددة للاحتياطي"),
    "mistral": ("MISTRAL_API_KEY", "احتياطي ذكي وسريع"),
    "cohere": ("COHERE_API_KEY", "قوي في البحث وإعادة الترتيب"),
    "cloudflare": ("CLOUDFLARE_API_TOKEN", "نفق + Workers AI + Edge"),
    "nvidia": ("NVIDIA_API_KEY", "Nemotron وLlama وQwen عبر Nvidia NIM — قوية وسريعة"),
}


def _conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=3000")
    return con


def _ensure_table(con: sqlite3.Connection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS provider_telemetry (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          day TEXT NOT NULL,
          provider TEXT NOT NULL,
          ok INTEGER NOT NULL,
          rate_limited INTEGER NOT NULL DEFAULT 0,
          latency_ms INTEGER NOT NULL DEFAULT 0,
          created_at REAL NOT NULL
        )
        """
    )


def record_provider_call(
    db_path: Path,
    provider: str,
    ok: bool,
    latency_ms: int = 0,
    rate_limited: bool = False,
) -> None:
    """Safe best-effort telemetry recorder (never raises into chat requests)."""
    try:
        day = dt.date.today().isoformat()
        with contextlib.closing(_conn(db_path)) as con:
            _ensure_table(con)
            con.execute(
                "INSERT INTO provider_telemetry (day, provider, ok, rate_limited, latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (day, str(provider or "local").lower()[:32], 1 if ok else 0, 1 if rate_limited else 0, max(0, int(latency_ms)), time.time()),
            )
            con.commit()
    except Exception:
        pass


def get_provider_health_report(db_path: Path) -> dict[str, Any]:
    """Return live dashboard of configured providers, latency, today calls & rate-limit alerts."""
    day = dt.date.today().isoformat()
    stats: dict[str, dict[str, Any]] = {}
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_table(con)
        rows = con.execute(
            """SELECT provider,
                      COUNT(*) AS calls,
                      SUM(ok) AS ok_cnt,
                      SUM(rate_limited) AS rl_cnt,
                      AVG(latency_ms) AS avg_ms
               FROM provider_telemetry WHERE day=? GROUP BY provider""",
            (day,),
        ).fetchall()
    for r in rows:
        stats[r["provider"]] = {
            "calls": int(r["calls"] or 0),
            "ok": int(r["ok_cnt"] or 0),
            "errors": int(r["calls"] or 0) - int(r["ok_cnt"] or 0),
            "rate_limited": int(r["rl_cnt"] or 0),
            "avg_ms": int(round(r["avg_ms"] or 0)),
        }

    items: list[dict[str, Any]] = []
    for name, (env_key, note) in _PROVIDER_ENV.items():
        configured = bool((os.environ.get(env_key) or "").strip())
        st = stats.get(name, {"calls": 0, "ok": 0, "errors": 0, "rate_limited": 0, "avg_ms": 0})
        if not configured:
            health = "unconfigured"
        elif st["rate_limited"] > 0:
            health = "rate_limited"
        elif st["errors"] > 0 and st["ok"] == 0:
            health = "error"
        elif st["avg_ms"] > 5000:
            health = "slow"
        else:
            health = "healthy"
        items.append({"provider": name, "configured": configured, "health": health, "note": note, **st})

    # Telegram link metadata (never returns raw token!)
    tg_link = ""
    link_file = db_path.parent.parent / "data" / "telegram_link.txt"
    if not link_file.is_file():
        link_file = Path("data/telegram_link.txt")
    if link_file.is_file():
        tg_link = link_file.read_text(encoding="utf-8", errors="ignore").strip()
    tunnel_mode = "named_tunnel" if (os.environ.get("PUBLIC_BASE_URL") or "").strip() else "quick_tunnel"
    return {
        "day": day,
        "providers": items,
        "telegram_configured": bool((os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()),
        "telegram_secret_set": bool((os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()),
        "telegram_link": tg_link,
        "tunnel_mode": tunnel_mode,
        "public_base_url": (os.environ.get("PUBLIC_BASE_URL") or "").strip(),
    }
