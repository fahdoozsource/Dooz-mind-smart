"""ZiMiL v2.4.4 Hybrid Local Semantic Memory (`memory_fts.py`) — 0 API!

Indexes lessons, offline vault entries, reminders, and chat turns inside SQLite FTS5
(automatically falls back to normalized substring/token scoring when a SQLite build lacks FTS5).
Also generates `weekly_digest(db_path)` summarizing your week across projects locally!
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _has_fts5(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts_probe USING fts5(x)")
        conn.execute("DROP TABLE IF EXISTS _fts_probe")
        return True
    except sqlite3.OperationalError:
        return False


def _ensure_index(conn: sqlite3.Connection) -> bool:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS memory_docs ("
        "doc_id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, "
        "body TEXT NOT NULL, ts TEXT DEFAULT (datetime('now')))"
    )
    use_fts = _has_fts5(conn)
    if use_fts:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS memory_docs_fts USING fts5("
            "doc_id UNINDEXED, kind UNINDEXED, title, body)"
        )
    return use_fts


def sync_memory_index(db_path: Path, vault_path: Path | None = None) -> dict[str, Any]:
    """Rebuild/sync local FTS5 index from verified knowledge, reminders, chat turns & vault."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5)
    indexed = 0
    try:
        use_fts = _ensure_index(conn)
        conn.execute("DELETE FROM memory_docs")
        if use_fts:
            conn.execute("DELETE FROM memory_docs_fts")

        rows_to_add: list[tuple[str, str, str, str]] = []
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        if "verified_knowledge" in existing:
            for fid, topic, claim, src in conn.execute(
                "SELECT id, topic, claim, source_url FROM verified_knowledge WHERE status='active' LIMIT 500"
            ):
                rows_to_add.append((f"fact:{fid}", "معرفة موثّقة", str(topic), f"{claim} — {src}"))

        if "chat_turns" in existing:
            for tid, cid, role, content in conn.execute(
                "SELECT id, chat_id, role, content FROM chat_turns ORDER BY id DESC LIMIT 300"
            ):
                rows_to_add.append((f"chat:{tid}", f"محادثة ({cid[:10]})", role, str(content)[:500]))

        if "flashcards" in existing:
            for fid, front, back in conn.execute("SELECT id, front, back FROM flashcards LIMIT 200"):
                rows_to_add.append((f"card:{fid}", "بطاقة مراجعة", str(front)[:120], str(back)[:400]))

        if vault_path and vault_path.is_file():
            for i, line in enumerate(vault_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    rows_to_add.append((
                        f"vault:{i}",
                        "سجل التعلّم الأوفلاين",
                        str(obj.get("kind") or "note"),
                        f"{obj.get('prompt', '')} -> {obj.get('reply', '')}"[:600],
                    ))
                except Exception:
                    continue

        for doc_id, kind, title, body in rows_to_add:
            conn.execute(
                "INSERT OR REPLACE INTO memory_docs(doc_id, kind, title, body) VALUES(?,?,?,?)",
                (doc_id, kind, title, body),
            )
            if use_fts:
                conn.execute(
                    "INSERT INTO memory_docs_fts(doc_id, kind, title, body) VALUES(?,?,?,?)",
                    (doc_id, kind, title, body),
                )
            indexed += 1
        conn.commit()
        return {"ok": True, "engine": "fts5" if use_fts else "token-fallback", "indexed": indexed}
    finally:
        conn.close()


def search_memory_fts(db_path: Path, query: str, *, limit: int = 8, vault_path: Path | None = None) -> dict[str, Any]:
    """Fast local hybrid search across all synced ZiMiL memories (0 API)."""
    q = str(query or "").strip()
    if not q:
        return {"ok": True, "engine": "none", "hits": [], "api_saved": True}

    sync_memory_index(db_path, vault_path=vault_path)
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        use_fts = _has_fts5(conn)
        hits: list[dict[str, Any]] = []
        if use_fts:
            tokens = [re.sub(r"[^\w\u0600-\u06FF]+", "", t) for t in q.split() if len(t.strip()) >= 2]
            fts_q = " OR ".join(f'"{t}"*' for t in tokens[:6])
            if fts_q:
                try:
                    for doc_id, kind, title, body, score in conn.execute(
                        "SELECT doc_id, kind, title, body, bm25(memory_docs_fts) "
                        "FROM memory_docs_fts WHERE memory_docs_fts MATCH ? ORDER BY bm25(memory_docs_fts) LIMIT ?",
                        (fts_q, max(1, min(20, int(limit)))),
                    ):
                        hits.append({
                            "id": doc_id, "kind": kind, "title": title,
                            "snippet": str(body)[:220], "rank": round(float(score or 0.0), 3),
                        })
                except sqlite3.OperationalError:
                    hits = []

        if not hits:
            q_tokens = [t.lower() for t in re.split(r"\s+", q) if len(t.strip()) >= 2]
            all_rows = conn.execute("SELECT doc_id, kind, title, body FROM memory_docs LIMIT 600").fetchall()
            scored: list[tuple[int, dict[str, Any]]] = []
            for doc_id, kind, title, body in all_rows:
                blob = f"{title} {body}".lower()
                s = sum(2 if t in title.lower() else 1 for t in q_tokens if t in blob)
                if s > 0:
                    scored.append((s, {"id": doc_id, "kind": kind, "title": title, "snippet": str(body)[:220], "rank": -s}))
            scored.sort(key=lambda x: x[0], reverse=True)
            hits = [h for _, h in scored[: max(1, min(20, int(limit)))]]

        return {"ok": True, "engine": "fts5" if use_fts else "token-fallback", "query": q, "hits": hits, "api_saved": True}
    finally:
        conn.close()


def weekly_digest(db_path: Path, vault_path: Path | None = None) -> dict[str, Any]:
    """Produce a concise plain-Arabic weekly summary of what ZiMiL learned & remembered (0 API)."""
    sync = sync_memory_index(db_path, vault_path=vault_path)
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    counts: dict[str, int] = {}
    highlights: list[str] = []
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        for kind, cnt in conn.execute("SELECT kind, COUNT(*) FROM memory_docs GROUP BY kind"):
            counts[str(kind)] = int(cnt)
        for title, body in conn.execute(
            "SELECT title, body FROM memory_docs WHERE kind='معرفة موثّقة' AND ts >= ? LIMIT 5",
            (since,),
        ):
            highlights.append(f"• {title}: {str(body)[:90]}")
    finally:
        conn.close()

    total = int(sync["indexed"])
    return {
        "ok": True,
        "engine": sync["engine"],
        "total_indexed": total,
        "counts": counts,
        "highlights": highlights,
        "summary_ar": (
            f"ملخّص أسبوعك في ZiMiL: محفوظ حالياً {total} عنصر موثّق ومفهرس للبحث الفوري بدون إنترنت!"
            + ("\nأبرز ما تعلّمه:\n" + "\n".join(highlights) if highlights else "")
        ),
        "api_saved": True,
    }
