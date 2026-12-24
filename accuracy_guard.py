"""ZiMiL v2.4.6 Accuracy, Hallucination-Risk & Mistake-to-Rule Engine (`accuracy_guard.py`).

Two high-impact upgrades for intelligence, learning & precision (0 API!):
1) `check_claim_calibration(reply, has_sources=False)`: flags unsupported absolute guarantees
   («100% مضمون», «أكيد بدون شك», unsourced percentages) and gives an honest calibration badge.
2) `record_correction(...)` + `list_correction_rules(...)`: saves owner corrections locally
   as permanent reusable rules so ZiMiL stops repeating the same mistake!
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

_OVERCONFIDENT_CUES = (
    "100%", "١٠٠%", "مضمون 100", "بلا أدنى شك", "مستحيل يفشل", "أكيد مليون",
    "guaranteed", "100% certain", "always works", "never fails",
)
_PERCENT_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")
_URL_RE = re.compile(r"https?://\S+")


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS correction_rules ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, wrong_pattern TEXT NOT NULL, "
        "right_rule TEXT NOT NULL, hit_count INTEGER DEFAULT 0, ts TEXT DEFAULT (datetime('now')))"
    )


def check_claim_calibration(reply: str, *, has_sources: bool | None = None) -> dict[str, Any]:
    """Audit an answer for overconfidence or unsourced exact stats (0 API)."""
    txt = str(reply or "").strip()
    if not txt:
        return {"ok": True, "status": "empty", "risk_score": 0.0, "flags": []}

    found_urls = bool(_URL_RE.search(txt)) if has_sources is None else bool(has_sources)
    low = txt.lower()
    flags: list[str] = []
    risk = 0.08

    if any(c in low for c in _OVERCONFIDENT_CUES):
        flags.append("يحتوي على تعميم أو ضمان مطلق بدون شرط (يفضّل لغة دقيقة بمخاطر واضحة).")
        risk += 0.38

    pcts = _PERCENT_RE.findall(txt)
    if pcts and not found_urls:
        flags.append(f"يذكر نسباً رقمية ({', '.join(pcts[:3])}%) بدون رابط مصدر موثّق — راجعها قبل الاعتماد.")
        risk += 0.25

    risk = round(min(0.95, risk), 2)
    status = "overconfident" if risk >= 0.45 else ("needs_source" if flags else "grounded")
    label = (
        "🚨 ثقة مبالغ فيها — تحقّق!" if status == "overconfident"
        else ("⚠️ يحتاج مصدراً موثّقاً" if status == "needs_source" else "✅ صياغة متزنة وموثوقة")
    )
    return {
        "ok": True,
        "status": status,
        "label": label,
        "risk_score": risk,
        "has_sources": found_urls,
        "flags": flags,
    }


def record_correction(db_path: Path, topic: str, wrong_pattern: str, right_rule: str) -> dict[str, Any]:
    """Store an owner correction as a permanent reusable local rule (0 API)."""
    t = str(topic or "عام").strip()[:80]
    w = str(wrong_pattern or "").strip()[:240]
    r = str(right_rule or "").strip()[:300]
    if not r:
        raise ValueError("اكتب القاعدة الصحيحة التي يجب أن يتذكّرها ZiMiL.")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        _ensure_table(conn)
        cur = conn.execute(
            "INSERT INTO correction_rules(topic, wrong_pattern, right_rule) VALUES(?,?,?)",
            (t, w, r),
        )
        conn.commit()
        return {"ok": True, "id": int(cur.lastrowid or 0), "topic": t, "right_rule": r}
    finally:
        conn.close()


def list_correction_rules(db_path: Path, *, limit: int = 30) -> list[dict[str, Any]]:
    if not db_path.is_file():
        return []
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT id, topic, wrong_pattern, right_rule, hit_count, ts FROM correction_rules ORDER BY id DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
        return [
            {"id": x[0], "topic": x[1], "wrong_pattern": x[2], "right_rule": x[3], "hit_count": x[4], "ts": x[5]}
            for x in rows
        ]
    finally:
        conn.close()
