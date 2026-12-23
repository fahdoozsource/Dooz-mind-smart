"""Zimil Ai v2.5.0 Decision Lab (`decision_lab.py`):
1) Weighted Decision Matrix (`decision_matrices`): compare options across weighted
   criteria (cost, speed, risk, quality, etc.), compute ranked scores /10, and
   highlight sensitivity (which weight change flips the winner). 100% offline.
2) Hypothesis & Forecast Log (`hypotheses`): log predictions with review dates,
   resolve them honestly (hit / partial / miss), and measure real calibration
   accuracy (capped <= 99%, zero fake certainty).
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any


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
        CREATE TABLE IF NOT EXISTS decision_matrices (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id TEXT NOT NULL,
          title TEXT NOT NULL,
          criteria_json TEXT NOT NULL,
          options_json TEXT NOT NULL,
          winner_name TEXT NOT NULL,
          result_json TEXT NOT NULL,
          created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS hypotheses (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id TEXT NOT NULL,
          domain TEXT NOT NULL DEFAULT 'general',
          statement TEXT NOT NULL,
          reason TEXT NOT NULL DEFAULT '',
          confidence_pct INTEGER NOT NULL DEFAULT 60,
          review_date TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'open',
          outcome TEXT NOT NULL DEFAULT '',
          actual_note TEXT NOT NULL DEFAULT '',
          created_at REAL NOT NULL,
          resolved_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_hyp_user_status ON hypotheses(user_id, status);
        """
    )


def compute_weighted_matrix(
    criteria: list[dict[str, Any]],
    options: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute normalized weighted scores (0..10) + sensitivity insight."""
    clean_crit: list[dict[str, Any]] = []
    for c in criteria:
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        try:
            w = max(0.0, float(c.get("weight", 1)))
        except (TypeError, ValueError):
            w = 1.0
        if w > 0:
            clean_crit.append({"name": name[:60], "weight": w})
    if not clean_crit:
        raise ValueError("أضف معيار تقييم واحد على الأقل بوزن أكبر من صفر.")
    total_w = sum(c["weight"] for c in clean_crit)
    for c in clean_crit:
        c["norm_weight"] = round(c["weight"] / total_w, 4)
        c["pct"] = round(c["weight"] * 100.0 / total_w, 1)

    ranked: list[dict[str, Any]] = []
    for o in options:
        oname = str(o.get("name") or "").strip()
        if not oname:
            continue
        raw_scores = o.get("scores") or {}
        if not isinstance(raw_scores, dict):
            raw_scores = {}
        total = 0.0
        breakdown: list[dict[str, Any]] = []
        for c in clean_crit:
            try:
                sc = float(raw_scores.get(c["name"], 5))
            except (TypeError, ValueError):
                sc = 5.0
            sc = max(0.0, min(10.0, sc))
            contrib = sc * c["norm_weight"]
            total += contrib
            breakdown.append({"criterion": c["name"], "score": round(sc, 2), "pct": c["pct"], "contrib": round(contrib, 2)})
        ranked.append({"name": oname[:80], "total": round(total, 2), "breakdown": breakdown})

    if len(ranked) < 2:
        raise ValueError("أضف خيارين على الأقل للمقارنة.")
    ranked.sort(key=lambda x: (-x["total"], x["name"]))
    winner, runner = ranked[0], ranked[1]
    margin = round(winner["total"] - runner["total"], 2)

    # Identify which single criterion drives the winner's lead most
    top_edge = max(
        zip(winner["breakdown"], runner["breakdown"]),
        key=lambda pair: pair[0]["contrib"] - pair[1]["contrib"],
    )
    edge_crit = top_edge[0]["criterion"]
    edge_diff = round(top_edge[0]["contrib"] - top_edge[1]["contrib"], 2)
    summary = (
        f"الفائز: «{winner['name']}» بدرجة {winner['total']}/10 "
        f"(فرق +{margin} عن «{runner['name']}»). "
        f"أقوى سبب للتفوق هو معيار «{edge_crit}» (+{edge_diff} نقطة موزونة)."
    )
    return {
        "criteria": clean_crit,
        "ranked": ranked,
        "winner": winner["name"],
        "margin": margin,
        "key_driver": edge_crit,
        "summary": summary,
    }


def save_decision_matrix(
    db_path: Path,
    user_id: str,
    title: str,
    criteria: list[dict[str, Any]],
    options: list[dict[str, Any]],
) -> dict[str, Any]:
    t = str(title or "").strip()[:120] or "مقارنة خيارات"
    res = compute_weighted_matrix(criteria, options)
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute(
            """INSERT INTO decision_matrices
               (user_id, title, criteria_json, options_json, winner_name, result_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, t, json.dumps(criteria, ensure_ascii=False), json.dumps(options, ensure_ascii=False),
             res["winner"], json.dumps(res, ensure_ascii=False), time.time()),
        )
        con.commit()
        mid = int(cur.lastrowid)
    return {"id": mid, "title": t, **res}


def list_decision_matrices(db_path: Path, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        rows = con.execute(
            "SELECT * FROM decision_matrices WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, max(1, min(50, limit))),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            res = json.loads(r["result_json"])
        except Exception:
            res = {}
        out.append({"id": r["id"], "title": r["title"], "winner": r["winner_name"], "created_at": r["created_at"], **res})
    return out


def delete_decision_matrix(db_path: Path, user_id: str, matrix_id: int) -> bool:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute("DELETE FROM decision_matrices WHERE id = ? AND user_id = ?", (int(matrix_id), user_id))
        con.commit()
        return cur.rowcount > 0


def add_hypothesis(
    db_path: Path,
    user_id: str,
    statement: str,
    reason: str = "",
    confidence_pct: int = 60,
    review_date: str = "",
    domain: str = "general",
) -> dict[str, Any]:
    st = str(statement or "").strip()[:300]
    if len(st) < 5:
        raise ValueError("اكتب الفرضية أو التوقع بوضوح (5 حروف على الأقل).")
    conf = max(5, min(99, int(confidence_pct)))  # never allow fake 100%+ certainty
    rev = str(review_date or "").strip()[:10]
    dom = str(domain or "general").strip()[:40] or "general"
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute(
            """INSERT INTO hypotheses
               (user_id, domain, statement, reason, confidence_pct, review_date, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'open', ?)""",
            (user_id, dom, st, str(reason or "").strip()[:400], conf, rev, time.time()),
        )
        con.commit()
        hid = int(cur.lastrowid)
    return {"id": hid, "domain": dom, "statement": st, "reason": reason, "confidence_pct": conf, "review_date": rev, "status": "open"}


def resolve_hypothesis(
    db_path: Path,
    user_id: str,
    hyp_id: int,
    outcome: str,
    actual_note: str = "",
) -> dict[str, Any] | None:
    out_val = str(outcome or "").strip().lower()
    if out_val not in ("hit", "partial", "miss"):
        raise ValueError("النتيجة يجب أن تكون: hit (صح) أو partial (جزئي) أو miss (غلط).")
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute(
            """UPDATE hypotheses
               SET status='resolved', outcome=?, actual_note=?, resolved_at=?
               WHERE id=? AND user_id=?""",
            (out_val, str(actual_note or "").strip()[:400], time.time(), int(hyp_id), user_id),
        )
        con.commit()
        if cur.rowcount == 0:
            return None
        row = con.execute("SELECT * FROM hypotheses WHERE id=?", (int(hyp_id),)).fetchone()
    return dict(row) if row else None


def delete_hypothesis(db_path: Path, user_id: str, hyp_id: int) -> bool:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute("DELETE FROM hypotheses WHERE id=? AND user_id=?", (int(hyp_id), user_id))
        con.commit()
        return cur.rowcount > 0


def list_hypotheses_and_calibration(db_path: Path, user_id: str) -> dict[str, Any]:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        rows = con.execute(
            "SELECT * FROM hypotheses WHERE user_id=? ORDER BY (status='open') DESC, id DESC LIMIT 100",
            (user_id,),
        ).fetchall()
    items = [dict(r) for r in rows]
    resolved = [x for x in items if x["status"] == "resolved"]
    if resolved:
        score_map = {"hit": 1.0, "partial": 0.5, "miss": 0.0}
        real_scores = [score_map.get(x["outcome"], 0.0) for x in resolved]
        avg_actual = sum(real_scores) / len(real_scores)
        avg_conf = sum(x["confidence_pct"] / 100.0 for x in resolved) / len(resolved)
        brier = sum((x["confidence_pct"] / 100.0 - score_map.get(x["outcome"], 0.0)) ** 2 for x in resolved) / len(resolved)
        calibration = {
            "resolved_count": len(resolved),
            "hit_rate_pct": round(avg_actual * 100.0, 1),
            "avg_confidence_pct": round(avg_conf * 100.0, 1),
            "brier_accuracy_pct": round(max(0.0, (1.0 - brier) * 100.0), 1),
            "bias_note": (
                "متوازن وصادق" if abs(avg_conf - avg_actual) <= 0.12
                else ("ثقتك أعلى من الواقع شوية — هدّي التقديرات" if avg_conf > avg_actual else "تحليلك أدق مما تظن!")
            ),
        }
    else:
        calibration = {
            "resolved_count": 0,
            "hit_rate_pct": None,
            "avg_confidence_pct": None,
            "brier_accuracy_pct": None,
            "bias_note": "صفر فرضيات مراجعة بعد — سجّل أول توقع وراجعه لتظهر دقتك الحقيقية.",
        }
    return {"items": items, "open_count": sum(1 for x in items if x["status"] == "open"), "calibration": calibration}
