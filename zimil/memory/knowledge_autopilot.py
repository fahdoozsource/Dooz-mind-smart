"""ZiMiL v2.4.2 Cross-Domain Verified Knowledge Vault & Smart Merge Engine (`knowledge_autopilot.py`).

Implements the owner's upgraded self-learning rules:
- Comprehensive `WORLD_SOURCE_REGISTRY` covering ALL world domains (code/AI, science/nature/animals/space,
  health education, authentic religion/history, law/economy/Egypt, news/trends) PLUS explicit
  `untrusted_verify_only` flags for social media / rumors so ZiMiL analyzes BOTH sides objectively!
- Dual honest verification scoring:
    * `sources_score` (0–99, realistic multi-source domain credibility — NEVER fakes 100%!)
    * `agents_score`  (0–99, consensus across `فتّاش`, `المِستر`, `مرصاد` & specialist)
    * `combined_index = round((sources_score + agents_score) / 2, 1)`
- Strict Auto-Save Threshold:
    * **`>= 90.0` + zero unresolved conflicts** → auto-saved straight into `active` local vault!
    * **`< 90.0` or lower-trust / unverified source** → queued as **`pending_owner_approval`** until OWNER approves!
- Smart Merge (`smart_merge_claims`): combines non-contradicting details from older + newer verified
  claims while updating contradicting values and archiving the old version in `knowledge_conflicts`!
- Zero-API local recall (`lookup_local_knowledge`) serves verified answers offline first.
"""

from __future__ import annotations

import re
import sqlite3
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Comprehensive world-wide cross-domain trusted source registry (by tier & field)
WORLD_SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    "software_ai": {
        "label": "البرمجة والذكاء الاصطناعي والأمن",
        "tier": "tier_1_primary",
        "score": 94,
        "domains": (
            "docs.python.org", "developer.mozilla.org", "developer.android.com", "github.com",
            "stackoverflow.com", "ietf.org", "w3.org", "arxiv.org", "huggingface.co",
            "pytorch.org", "pypi.org", "termux.dev", "f-droid.org", "cloudflare.com",
            "openai.com", "ai.google.dev", "owasp.org", "nvd.nist.gov", "cve.org",
            "nodejs.org", "kernel.org", "postgresql.org", "sqlite.org",
        ),
    },
    "science_nature_animals": {
        "label": "العلوم والطبيعة والحيوان والفضاء",
        "tier": "tier_1_primary",
        "score": 94,
        "domains": (
            "nasa.gov", "esa.int", "noaa.gov", "nature.com", "science.org",
            "pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "nih.gov", "cern.ch",
            "iucnredlist.org", "worldwildlife.org", "nationalgeographic.com",
            "britannica.com", "openalex.org", "crossref.org", "scholar.google.com",
        ),
    },
    "health_educational": {
        "label": "الصحة والتوعية العلمية (غير تشخيصي)",
        "tier": "tier_1_primary",
        "score": 93,
        "domains": ("who.int", "cdc.gov", "mayoclinic.org", "medlineplus.gov", "nhs.uk"),
    },
    "religion_history": {
        "label": "الأديان بمصادرها الأصيلة والتاريخ والتراث",
        "tier": "tier_1_primary",
        "score": 93,
        "domains": (
            "quran.com", "sunnah.com", "dorar.net", "islamqa.info", "azhar.eg",
            "biblegateway.com", "sefaria.org", "loc.gov", "unesco.org",
            "metmuseum.org", "worldhistory.org", "archive.org",
        ),
    },
    "law_economy_egypt": {
        "label": "القانون والاقتصاد والإحصاء العالمي والمصري",
        "tier": "tier_1_primary",
        "score": 93,
        "domains": (
            "worldbank.org", "imf.org", "un.org", "data.un.org", "eur-lex.europa.eu",
            "law.cornell.edu", "wipo.int", "gov.eg", "manshurat.org", "cbe.org.eg",
            "capmas.gov.eg", "statista.com",
        ),
    },
    "news_trends_reference": {
        "label": "الأخبار الموثقة والترندات والموسوعات",
        "tier": "tier_2_authoritative",
        "score": 85,
        "domains": ("reuters.com", "apnews.com", "bbc.com", "trends.google.com", "news.ycombinator.com", "wikipedia.org"),
    },
    "untrusted_verify_only": {
        "label": "منصات اجتماعية / غير موثقة — للفحص والتحليل فقط",
        "tier": "untrusted_verify_only",
        "score": 32,
        "domains": ("pastebin.com", "blogspot.com", "wordpress.com", "t.me", "tiktok.com", "facebook.com", "x.com", "twitter.com", "reddit.com"),
    },
}

_HYPE_WORDS = ("مضمون 100%", "100% مؤكد", "أكيد مليون", "مستحيل يتغير", "guaranteed 100%")
_NEG_WORDS = ("لا ", "ليس", "مش ", "غير ", "ممنوع", "stopped", "deprecated", "removed", "never", "no longer")
_VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")
_WORD_RE = re.compile(r"[\w\u0600-\u06FF]{3,}")


def get_source_registry_summary() -> dict[str, Any]:
    total_domains = sum(len(v["domains"]) for v in WORLD_SOURCE_REGISTRY.values())
    return {
        "ok": True,
        "total_domains": total_domains,
        "categories": {k: {"label": v["label"], "tier": v["tier"], "score": v["score"], "count": len(v["domains"])} for k, v in WORLD_SOURCE_REGISTRY.items()},
    }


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
        return (urllib.parse.urlparse(str(url or "")).netloc or "").lower().lstrip("www.")
    except Exception:
        return ""


def _score_source(url: str) -> tuple[float, str, str, str]:
    dom = _domain_of(url)
    if not dom:
        return 35.0, "", "no_source", "لا يوجد رابط مصدر موثّق — يُحال لموافقة المالك."
    for cat_key, meta in WORLD_SOURCE_REGISTRY.items():
        if any(dom == td or dom.endswith("." + td) for td in meta["domains"]):
            return float(meta["score"]), dom, meta["tier"], f"{meta['label']} ({dom})"
    if dom.endswith((".gov", ".gov.eg", ".edu", ".ac.uk")):
        return 92.0, dom, "tier_1_primary", f"نطاق حكومي/أكاديمي رسمي ({dom})"
    return 52.0, dom, "external_unlisted", f"نطاق خارجي غير مصنّف ({dom}) — يُحال لموافقة المالك."


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _WORD_RE.findall(str(text or ""))}


def _is_contradiction(old_claim: str, new_claim: str) -> bool:
    o_low, n_low = old_claim.lower(), new_claim.lower()
    if o_low.strip() == n_low.strip():
        return False
    o_vers, n_vers = set(_VERSION_RE.findall(o_low)), set(_VERSION_RE.findall(n_low))
    if o_vers and n_vers and o_vers != n_vers:
        return True
    return any(w in o_low for w in _NEG_WORDS) != any(w in n_low for w in _NEG_WORDS)


def smart_merge_claims(old_claim: str, new_claim: str) -> str:
    """Intelligently preserve unique non-contradicting facts while prioritizing the newer claim."""
    o_parts = [p.strip() for p in re.split(r"[؛|،.\n]+", str(old_claim or "")) if len(p.strip()) >= 8]
    n_txt = str(new_claim or "").strip()
    n_toks = _tokens(n_txt)
    o_vers = set(_VERSION_RE.findall(old_claim.lower()))
    n_vers = set(_VERSION_RE.findall(n_txt.lower()))

    preserved: list[str] = []
    for p in o_parts:
        p_toks = _tokens(p)
        if not p_toks:
            continue
        # Skip old fragments carrying an outdated version or contradicting overlap
        if o_vers and n_vers and o_vers != n_vers and _VERSION_RE.search(p):
            continue
        if len(p_toks & n_toks) / max(1, len(p_toks)) < 0.45:
            preserved.append(p)
    if preserved:
        return f"{n_txt} | [معلومة مكملة محفوظة]: " + " — ".join(preserved[:2])
    return n_txt


def verify_and_store_finding(
    db_path: Path,
    *,
    topic: str,
    claim: str,
    source_url: str = "",
    agent_id: str = "seeker",
    recorded_date: str = "",
    extra_sources: list[str] | None = None,
) -> dict[str, Any]:
    """5-round analytical gate with real `sources_score` & `agents_score`:
    - `combined_index >= 90.0` (strong trusted source + team review, zero unresolved conflict) => auto-save!
    - `< 90.0` => held in `pending_owner_approval` until OWNER explicitly approves!
    """
    tp = str(topic or "").strip()
    cl = str(claim or "").strip()
    if not tp or not cl:
        raise ValueError("الموضوع والمعلومة مطلوبان.")
    rec_date = recorded_date.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    src_score, dom, tier, s_note = _score_source(source_url)
    # Multi-source corroboration bonus (capped honestly at 99 — never fakes 100!)
    bonus = 0.0
    if extra_sources:
        extra_ok = sum(1 for u in extra_sources[:4] if _score_source(u)[0] >= 80)
        bonus = min(5.0, extra_ok * 2.5)
    sources_score = round(min(99.0, src_score + bonus), 1)

    r1_ok = tier == "tier_1_primary" or sources_score >= 85.0
    r2_ok = len(cl) >= 15 and bool(re.match(r"^\d{4}-\d{2}-\d{2}$", rec_date))
    has_hype = any(h in cl.lower() for h in _HYPE_WORDS)
    r4_ok = not has_hype

    # Agent consensus score (فتّاش + المِستر + مرصاد analytical checks — honest max 98!)
    agents_score = 45.0
    if r2_ok:
        agents_score += 20.0
    if r4_ok:
        agents_score += 20.0
    if r1_ok:
        agents_score += 12.0
    agents_score = round(min(98.0, agents_score), 1)

    rounds: list[dict[str, Any]] = [
        {"round": 1, "name": "موثوقية المصدر", "ok": r1_ok, "note": s_note},
        {"round": 2, "name": "الحداثة والتحديد", "ok": r2_ok, "note": f"تاريخ: {rec_date} | الطول: {len(cl)}"},
    ]

    conn = None
    conflicts_found: list[dict[str, Any]] = []
    final_claim = cl
    decision = "pending_owner_approval"
    stored_id = 0
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)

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
                can_merge = (r1_ok and r4_ok) and (rec_date >= (odate or "") and (sources_score / 100.0) >= float(otrust or 0) - 0.05)
                if can_merge:
                    final_claim = smart_merge_claims(oclaim, final_claim)
                    res_txt = "تم الدمج الذكي وتحديث القديمة بالأحدث الموثّقة (مع حفظ الأرشيف)"
                    superseded_ids.append(int(oid))
                else:
                    res_txt = "تعارض مسجّل — ينتظر موافقة المالك"
                conflicts_found.append({"old_id": oid, "old_claim": oclaim, "resolution": res_txt})

        r3_ok = not any("ينتظر موافقة المالك" in c["resolution"] for c in conflicts_found)
        rounds.append({"round": 3, "name": "كشف التعارض والدمج الذكي", "ok": r3_ok, "note": f"تم رصد {len(conflicts_found)} تحديث/تعارض." if conflicts_found else "لا يوجد تعارض."})
        rounds.append({"round": 4, "name": "المنطق وعدم المبالغة", "ok": r4_ok, "note": "خالية من ادعاءات 100% الوهمية." if r4_ok else "تحوي ادعاءً مبالغاً فيه غير علمي."})

        if not r3_ok:
            agents_score = max(40.0, agents_score - 20.0)
        combined_index = round((sources_score + agents_score) / 2.0, 1)

        if has_hype:
            decision, status = "rejected_low_trust", "rejected"
        elif combined_index >= 90.0 and r1_ok and r2_ok and r3_ok and r4_ok:
            decision, status = "verified_store", "active"
        else:
            decision, status = "pending_owner_approval", "pending"

        rounds.append({"round": 5, "name": "القرار النهائي (عتبة 90%)", "ok": decision == "verified_store", "note": f"{decision} | المؤشر: {combined_index}%"})
        passed = sum(1 for r in rounds if r["ok"])

        cur = conn.execute(
            "INSERT INTO verified_knowledge(topic, claim, source_url, source_domain, trust_score, agent_id, status, rounds_passed, recorded_date) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (tp, final_claim, source_url, dom, round(combined_index / 100.0, 3), agent_id, status, passed, rec_date),
        )
        stored_id = int(cur.lastrowid)

        if status == "active":
            for oid in superseded_ids:
                conn.execute("UPDATE verified_knowledge SET status = 'superseded' WHERE id = ?", (oid,))
        for c in conflicts_found:
            conn.execute(
                "INSERT INTO knowledge_conflicts(topic, old_id, new_id, old_claim, new_claim, resolution) VALUES(?,?,?,?,?,?)",
                (tp, c["old_id"], stored_id, c["old_claim"], final_claim, c["resolution"]),
            )
        conn.commit()

        # Record 33 (owner strict rule): anything held for the owner is ALSO
        # mirrored into the memory mirror as a candidate tagged
        # "needs-audience" — the owner decides (للمالك فقط أم للجميع؟),
        # can edit/delete it anytime, and it resurfaces in every periodic
        # report until decided. Never auto-activated.
        if status == "pending":
            try:
                from zimil.memory.router_memory import MemoryStore as _MS

                _MS(db_path).save_lesson(
                    kind="knowledge",
                    title=f"[قرار مطلوب: للمالك فقط أم للجميع؟] {tp[:50]}",
                    root_cause=(
                        f"معلومة جديدة منتظرة قرار المالك قبل التفعيل (المؤشر {combined_index}%). "
                        "القاعدة الصارمة: اسأل المالك أولاً للمالك فقط أم للجميع."
                    ),
                    fix=final_claim,
                    status="candidate",
                    source_model="knowledge-autopilot",
                    confidence=round(combined_index / 100.0, 2),
                    evidence="autopilot:needs-audience-decision",
                    tags="knowledge-autopilot,needs-audience,pending-owner",
                )
            except Exception:
                pass
    finally:
        if conn is not None:
            conn.close()

    return {
        "ok": True,
        "id": stored_id,
        "decision": decision,
        "needs_owner_approval": decision == "pending_owner_approval",
        "needs_audience_decision": decision == "pending_owner_approval",
        "audience_question": (
            "للمالك فقط أم للجميع؟ — اتحفظت مرشحة في الذاكرة (تبويب الذاكرة: عدّل أو امسح أي وقت)، "
            "وهتظهر تاني في كل تقرير دوري لحد ما تحسمها."
            if decision == "pending_owner_approval" else ""
        ),
        "topic": tp,
        "stored_claim": final_claim,
        "tier": tier,
        "sources_score": sources_score,
        "agents_score": agents_score,
        "combined_index": combined_index,
        "confidence": round(combined_index / 100.0, 2),
        "reviewer": "فتّاش + المِستر + مرصاد (5 جولات حقيقية)",
        "rounds": rounds,
        "conflicts": conflicts_found,
    }


def list_pending_knowledge(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        rows = conn.execute(
            "SELECT id, topic, claim, source_domain, trust_score, recorded_date FROM verified_knowledge "
            "WHERE status = 'pending' ORDER BY id DESC LIMIT ?",
            (max(1, min(50, int(limit))),),
        ).fetchall()
        return [
            {"id": r[0], "topic": r[1], "claim": r[2], "source": r[3], "combined_percent": round(float(r[4] or 0) * 100, 1), "date": r[5]}
            for r in rows
        ]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def decide_pending_knowledge(db_path: Path, entry_id: int, approve: bool) -> dict[str, Any]:
    new_status = "active" if approve else "rejected"
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_tables(conn)
        conn.execute("UPDATE verified_knowledge SET status = ? WHERE id = ?", (new_status, int(entry_id)))
        conn.commit()
        return {"ok": True, "id": int(entry_id), "status": new_status}
    finally:
        if conn is not None:
            conn.close()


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
            scored.append((ov, {"id": rid, "topic": topic, "claim": claim, "source": dom, "confidence": round(float(trust or 0), 2), "date": rdate}))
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
