"""ZiMiL v2.4.2 Auto-Verified Knowledge Vault & Contradiction Resolver (`knowledge_autopilot.py`).

Implements Fahd's core self-learning rule:
- Whenever agents research or learn something new from trusted sources (on request or during updates),
  it runs through a transparent **5-round verification gate** before entering ZiMiL's local vault:
    1) Source Credibility (trusted official domains scored honestly; never claims 100%)
    2) Recency & Specificity (dated, concrete claims score higher than vague text)
    3) Contradiction Scan against existing stored memory on the same topic
    4) Coherence & Hype Filter (rejects unsubstantiated absolutes like «مضمون 100%»)
    5) Final Admission & Conflict Resolution (newer higher-trust info supersedes & archives old entry!)
- Local recall (`lookup_local_knowledge`) serves verified answers with ZERO external API cost!
"""

from __future__ import annotations

import re
import sqlite3
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_TRUSTED_DOMAINS: tuple[str, ...] = (
    "github.com", "docs.python.org", "developer.android.com", "arxiv.org",
    "who.int", "stackoverflow.com", "wikipedia.org", "support.google.com",
    "trends.google.com", "news.ycombinator.com", "ietf.org", "w3.org",
    "quran.com", "sunnah.com", "developer.mozilla.org", "pypi.org",
    "termux.dev", "f-droid.org", "cloudflare.com", "huggingface.co",
)

_HYPE_WORDS = ("مضمون 100%", "100% مؤكد", "أكيد مليون", "مستحيل يتغير", "guaranteed 100%")
_NEG_WORDS = ("لا ", "ليس", "مش ", "غير ", "ممنوع", "stopped", "deprecated", "removed", "never", "no longer")
_VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")
_WORD_RE = re.compile(r"[\w\u0600-\u06FF]{3,}")


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS verified_knowledge ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, claim TEXT NOT NULL, "
        "source_url TEXT, source_domain TEXT, trust_score REAL, agent_id TEXT, "
        "status TEXT NOT NULL DEFAULT 'active', rounds_passed INTEGER NOT NULL, "
        "recorded_date TEXT, created_at TEXT DEFAULT (datetime('now')))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS knowledge_conflicts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, old_id INTEGER, new_id INTEGER, "
        "old_claim TEXT, new_claim TEXT, resolution TEXT, ts TEXT DEFAULT (datetime('now')))"
    )


def _domain_of(url: str) -> str:
    try:
        host = (urllib.parse.urlparse(str(url or "")).netloc or "").lower().lstrip("www.")
        return host
    except Exception:
        return ""


def _source_score(url: str) -> tuple[float, str, str]:
    dom = _domain_of(url)
    if not dom:
        return 0.35, "", "لا يوجد رابط مصدر موثّق — يحتاج مراجعة يدوية."
    if any(dom == td or dom.endswith("." + td) for td in _TRUSTED_DOMAINS) or dom.endswith((".gov", ".gov.eg", ".edu", ".org")):
        return 0.88, dom, f"مصدر موثوق ومعروف ({dom})."
    return 0.55, dom, f"نطاق خارجي غير مدرج في القائمة البيضاء ({dom}) — مراجعة إضافية."


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _WORD_RE.findall(str(text or ""))}


def _is_contradiction(old_claim: str, new_claim: str) -> bool:
    o_low, n_low = old_claim.lower(), new_claim.lower()
    if o_low.strip() == n_low.strip():
        return False
    # Version/number change on same topic
    o_vers, n_vers = set(_VERSION_RE.findall(o_low)), set(_VERSION_RE.findall(n_low))
    if o_vers and n_vers and o_vers != n_vers:
        return True
    # Polarity flip (positive <-> negated)
    o_neg = any(w in o_low for w in _NEG_WORDS)
    n_neg = any(w in n_low for w in _NEG_WORDS)
    return o_neg != n_neg


def verify_and_store_finding(
    db_path: Path,
    *,
    topic: str,
    claim: str,
    source_url: str = "",
    agent_id: str = "bahthangy",
    recorded_date: str = "",
) -> dict[str, Any]:
    """Run 5-round strict verification before admitting any finding into local zero-API memory."""
    tp = str(topic or "").strip()
    cl = str(claim or "").strip()
    if not tp or not cl:
        raise ValueError("الموضوع والمعلومة مطلوبان.")
    rec_date = recorded_date.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    rounds: list[dict[str, Any]] = []
    # Round 1: Source credibility
    s_score, dom, s_note = _source_score(source_url)
    r1_ok = s_score >= 0.70
    rounds.append({"round": 1, "name": "موثوقية المصدر", "ok": r1_ok, "note": s_note})

    # Round 2: Recency & specificity
    r2_ok = len(cl) >= 15 and bool(re.match(r"^\d{4}-\d{2}-\d{2}$", rec_date))
    rounds.append({"round": 2, "name": "الحداثة والتحديد", "ok": r2_ok, "note": f"تاريخ: {rec_date} | الطول: {len(cl)}"})

    # Round 4 pre-check: Hype / unverified absolute claims
    has_hype = any(h in cl.lower() for h in _HYPE_WORDS)
    r4_ok = not has_hype
    rounds.append({"round": 4, "name": "المنطق وعدم المبالغة", "ok": r4_ok, "note": "خالية من ادعاءات 100% الوهمية." if r4_ok else "تحوي عبارة مبالغ فيها غير علمية."})

    conn = None
    conflicts_found: list[dict[str, Any]] = []
    decision = "pending_review"
    stored_id = 0
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)

        # Round 3: Contradiction scan against active stored memory on the same topic
        tp_tokens = _tokens(tp)
        active_rows = conn.execute(
            "SELECT id, topic, claim, trust_score, recorded_date FROM verified_knowledge WHERE status = 'active'"
        ).fetchall()
        superseded_ids: list[int] = []
        for oid, otopic, oclaim, otrust, odate in active_rows:
            same_topic = otopic.lower() == tp.lower() or (len(tp_tokens & _tokens(otopic)) >= max(1, len(tp_tokens) - 1))
            if not same_topic:
                continue
            if _is_contradiction(oclaim, cl):
                can_supersede = (r1_ok and r4_ok) and (rec_date >= (odate or "") and s_score >= float(otrust or 0))
                res_txt = "تم استبدال القديمة بالأحدث الموثّقة (مع حفظ الأرشيف)" if can_supersede else "تعارض مسجّل للمراجعة البشرية"
                conflicts_found.append({"old_id": oid, "old_claim": oclaim, "resolution": res_txt})
                if can_supersede:
                    superseded_ids.append(int(oid))

        r3_ok = not any("للمراجعة البشرية" in c["resolution"] for c in conflicts_found)
        rounds.insert(2, {
            "round": 3,
            "name": "كشف التعارض مع الذاكرة القديمة",
            "ok": r3_ok,
            "note": f"تم رصد {len(conflicts_found)} تعارض/تحديث." if conflicts_found else "لا يوجد تعارض مع الذاكرة الحالية.",
        })

        # Round 5: Final admission decision (max confidence honest <= 0.95)
        passed = sum(1 for r in rounds if r["ok"])
        if r1_ok and r2_ok and r4_ok and r3_ok:
            decision = "verified_store"
            status = "active"
        elif not r4_ok:
            decision = "rejected_low_trust"
            status = "rejected"
        else:
            decision = "pending_review"
            status = "pending"
        rounds.append({"round": 5, "name": "القرار النهائي والحفظ", "ok": decision == "verified_store", "note": decision})

        final_conf = round(min(0.95, s_score * (0.95 if r2_ok else 0.75)), 2)
        cur = conn.execute(
            "INSERT INTO verified_knowledge(topic, claim, source_url, source_domain, trust_score, agent_id, status, rounds_passed, recorded_date) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (tp, cl, source_url, dom, final_conf, agent_id, status, passed, rec_date),
        )
        stored_id = int(cur.lastrowid)

        for oid in superseded_ids:
            conn.execute("UPDATE verified_knowledge SET status = 'superseded' WHERE id = ?", (oid,))
        for c in conflicts_found:
            conn.execute(
                "INSERT INTO knowledge_conflicts(topic, old_id, new_id, old_claim, new_claim, resolution) VALUES(?,?,?,?,?,?)",
                (tp, c["old_id"], stored_id, c["old_claim"], cl, c["resolution"]),
            )
        conn.commit()
    finally:
        if conn is not None:
            conn.close()

    return {
        "ok": True,
        "id": stored_id,
        "decision": decision,
        "topic": tp,
        "confidence": final_conf,
        "reviewer": "المِستر + مرصاد (5 جولات)",
        "rounds": rounds,
        "conflicts": conflicts_found,
    }


def lookup_local_knowledge(db_path: Path, query: str, limit: int = 5) -> dict[str, Any]:
    """Answer from verified local vault FIRST — saves external API quota & works offline!"""
    q_toks = _tokens(query)
    if not q_toks:
        return {"ok": True, "hits": [], "api_saved": False}
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        rows = conn.execute(
            "SELECT id, topic, claim, source_domain, trust_score, recorded_date "
            "FROM verified_knowledge WHERE status = 'active' ORDER BY id DESC LIMIT 200"
        ).fetchall()
    except Exception:
        return {"ok": True, "hits": [], "api_saved": False}
    finally:
        if conn is not None:
            conn.close()

    scored: list[tuple[int, dict[str, Any]]] = []
    for rid, topic, claim, dom, trust, rdate in rows:
        ov = len(q_toks & _tokens(f"{topic} {claim}"))
        if ov > 0:
            scored.append((ov, {"id": rid, "topic": topic, "claim": claim, "source": dom, "confidence": trust, "date": rdate}))
    scored.sort(key=lambda x: (x[0], x[1]["confidence"]), reverse=True)
    hits = [item for _, item in scored[:max(1, min(10, int(limit)))]]
    return {"ok": True, "hits": hits, "api_saved": len(hits) > 0}


def list_conflicts(db_path: Path, limit: int = 15) -> list[dict[str, Any]]:
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        rows = conn.execute(
            "SELECT id, topic, old_claim, new_claim, resolution, ts FROM knowledge_conflicts ORDER BY id DESC LIMIT ?",
            (max(1, min(50, int(limit))),),
        ).fetchall()
        return [{"id": r[0], "topic": r[1], "old_claim": r[2], "new_claim": r[3], "resolution": r[4], "ts": r[5]} for r in rows]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()
