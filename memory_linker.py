"""Zimil Ai v2.6.0 Hybrid BM25 + Cross-Tool Concept Linker (`memory_linker.py`):
Searches across ALL local Zimil tools in one shot (100% offline, zero heavy deps):
- Decision Matrices (`decision_matrices`)
- Hypotheses (`hypotheses`)
- Synced Reminders (`synced_reminders`)
- Flashcards (`flashcards`)
- Logic Rules & Concept Edges (`logic_rules`, `concept_edges` if present)
- Workspaces (`workspaces`)
Returns ranked items with BM25-like relevance score so Zimil recalls EVERYTHING linked!
"""

from __future__ import annotations

import contextlib
import math
import re
import sqlite3
from pathlib import Path
from typing import Any


def _tok(text: str) -> list[str]:
    return re.findall(r"[\u0600-\u06ffa-zA-Z0-9]{2,}", str(text or "").lower())


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    row = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return bool(row)


def _bm25_score(q_toks: list[str], doc_toks: list[str], avg_len: float) -> float:
    if not doc_toks or not q_toks:
        return 0.0
    freq: dict[str, int] = {}
    for t in doc_toks:
        freq[t] = freq.get(t, 0) + 1
    k1, b = 1.2, 0.75
    score = 0.0
    dl = len(doc_toks)
    for qt in q_toks:
        tf = freq.get(qt, 0)
        if tf == 0:
            # light Arabic prefix tolerance (4-char stem)
            if len(qt) >= 4:
                tf = sum(v for k, v in freq.items() if k.startswith(qt[:4]))
        if tf > 0:
            denom = tf + k1 * (1 - b + b * dl / max(1.0, avg_len))
            score += (tf * (k1 + 1)) / denom + math.log(1.5)
    return round(score, 3)


def search_all_knowledge(db_path: Path, user_id: str, query: str, limit: int = 12) -> dict[str, Any]:
    q = str(query or "").strip()
    q_toks = _tok(q)
    if not q_toks:
        return {"query": q, "total": 0, "items": []}

    docs: list[dict[str, Any]] = []
    with contextlib.closing(sqlite3.connect(str(db_path), timeout=5)) as con:
        con.row_factory = sqlite3.Row
        specs = [
            ("decision_matrices", "matrix", "مصفوفة قرار", "SELECT id, title AS t, winner_name AS s FROM decision_matrices WHERE user_id=?"),
            ("hypotheses", "hypothesis", "فرضية / توقع", "SELECT id, statement AS t, reason || ' ' || actual_note AS s FROM hypotheses WHERE user_id=?"),
            ("synced_reminders", "reminder", "تذكير متزامن", "SELECT uid AS id, title AS t, due_date || ' ' || amount || ' ' || notes AS s FROM synced_reminders WHERE user_id=? AND status!='deleted'"),
            ("flashcards", "flashcard", "بطاقة مراجعة", "SELECT id, front AS t, back AS s FROM flashcards WHERE user_id=?"),
            ("workspaces", "workspace", "مساحة عمل", "SELECT id, name AS t, description AS s FROM workspaces WHERE user_id=?"),
            ("logic_rules", "logic_rule", "قاعدة منطقية", "SELECT id, title AS t, conditions || ' ' || conclusion AS s FROM logic_rules WHERE user_id=?"),
            ("concept_edges", "concept_edge", "رابط سبب→نتيجة", "SELECT id, cause || ' → ' || effect AS t, note AS s FROM concept_edges"),
        ]
        for tbl, kind, label, sql in specs:
            if not _table_exists(con, tbl):
                continue
            try:
                rows = con.execute(sql, (user_id,) if "?" in sql else ()).fetchall()
            except Exception:
                continue
            for r in rows:
                title = str(r["t"] or "")
                snippet = str(r["s"] or "")
                docs.append({
                    "kind": kind,
                    "label": label,
                    "id": str(r["id"]),
                    "title": title[:140],
                    "snippet": snippet[:180],
                    "_toks": _tok(title + " " + title + " " + snippet),
                })

    if not docs:
        return {"query": q, "total": 0, "items": []}
    avg_len = sum(len(d["_toks"]) for d in docs) / len(docs)
    hits: list[dict[str, Any]] = []
    for d in docs:
        sc = _bm25_score(q_toks, d.pop("_toks"), avg_len)
        if sc > 0:
            d["score"] = sc
            hits.append(d)
    hits.sort(key=lambda x: (-x["score"], x["title"]))
    return {"query": q, "total": len(hits), "items": hits[:max(1, min(30, limit))]}
