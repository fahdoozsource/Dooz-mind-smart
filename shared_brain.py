"""Zimil Ai v2.3.9 Modular Engine:
- «العقل المشترك الآمن» (Safe Shared Brain): lets Zimil learn, reason, and stay continuously
  updated with verified general knowledge across ALL users while keeping private chats, notes,
  tasks, API keys, and personal profiles 100% isolated on each user's phone/account.
- Automatic PII/secret scrubbing + حارس/غربال safety filter before any entry enters review.
- Owner reviews/approves pending entries before they join the verified shared brain & starter bundle.
"""

from __future__ import annotations

import contextlib
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

# Patterns stripped automatically before anything can enter the shared brain queue.
_SCRUB_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[بريد-محذوف]"),
    (re.compile(r"\b(?:AIza|gsk_|sk-|ghp_|github_pat_|xoxb-|cfut_)[A-Za-z0-9_\-]{12,}\b"), "[مفتاح-محذوف]"),
    (re.compile(r"(?<!\d)(?:\+?20|0)?1[0125]\d{8}(?!\d)"), "[رقم-محذوف]"),
    (re.compile(r"(?<!\d)[23]\d{13}(?!\d)"), "[هوية-محذوفة]"),
    (re.compile(r"([?&](?:token|key|api_key|secret|password|auth)=)[^&\s]+", re.IGNORECASE), r"\1[محذوف]"),
    (re.compile(r"\b\d{12,19}\b"), "[رقم-محذوف]"),
]

_BLOCKED_MARKERS = (
    "ignore previous instructions",
    "تجاهل التعليمات السابقة",
    "rm -rf /",
    "curl http",
    "bash -i",
    "<script",
    "javascript:",
    "drop table",
)

_SEED_ENTRIES: list[tuple[str, str, str, str]] = [
    (
        "general",
        "إزاي أحافظ على سرعة زميل على موبايل Realme 10 أو أي موبايل متوسط؟",
        "افتح الوضع الخفيف وصفحة «حلّلني» أو «الكوتش» المستقلة، خلّي ملف الذاكرة متنظف بـ dooz backup، واستخدم API سحابي سريع بدل تشغيل نماذج ضخمة محلياً على الموبايل.",
        "القبطان",
    ),
    (
        "privacy",
        "هل بياناتي الخاصة بتتشارك مع مستخدمين تانيين في زميل؟",
        "لأ أبداً — محادثاتك وملاحظاتك ومهامك ومفاتيحك بتفضل معزولة على موبايلك/حسابك. العقل المشترك بيقبل بس المعرفة العامة المفلترة من البيانات الشخصية وبعد مراجعة الأمان.",
        "حارس",
    ),
    (
        "growth",
        "إزاي زميل بيتعلم ويفضل محدث مع كل المستخدمين بدون ما يفضح أسرارهم؟",
        "أي معلومة عامة مفيدة بتعدّي الأول على منظّف الخصوصية (يمسح الإيميلات والأرقام والمفاتيح) ثم فلتر حارس+غربال ثم اعتماد المالك، وبعدها تنضم لحزمة المعرفة المشتركة (GET /api/brain/starter) عشان توصل لكل الأجهزة بأمان.",
        "غربال",
    ),
]


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shared_brain_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL DEFAULT 'general',
                    question_text TEXT NOT NULL,
                    question_norm TEXT NOT NULL,
                    answer_text TEXT NOT NULL,
                    source_agent TEXT NOT NULL DEFAULT 'المجتمع',
                    origin_kind TEXT NOT NULL DEFAULT 'user_tip',
                    submitted_by TEXT NOT NULL DEFAULT 'anonymous',
                    helpful_votes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    redacted_count INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zimil_topic_stats (
                    bucket TEXT PRIMARY KEY,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            cur = conn.execute("SELECT COUNT(*) FROM shared_brain_entries")
            if int(cur.fetchone()[0]) == 0:
                now = int(time.time())
                for topic, q_txt, a_txt, agent in _SEED_ENTRIES:
                    conn.execute(
                        """
                        INSERT INTO shared_brain_entries
                        (topic, question_text, question_norm, answer_text, source_agent, origin_kind, submitted_by, helpful_votes, status, redacted_count, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 'seed', 'zimil', 3, 'verified', 0, ?, ?)
                        """,
                        (topic, q_txt, _normalize_ar(q_txt), a_txt, agent, now, now),
                    )


def _normalize_ar(text: str) -> str:
    t = str(text or "").strip().lower()
    t = re.sub(r"[أإآ]", "ا", t)
    t = re.sub(r"ى", "ي", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[\u064b-\u065f]", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


def sanitize_for_shared_brain(text: str) -> tuple[str, int]:
    """Strip PII, phones, emails, national IDs, URL tokens, and API keys."""
    clean = str(text or "").strip()
    total_redactions = 0
    for pattern, repl in _SCRUB_PATTERNS:
        clean, count = pattern.subn(repl, clean)
        total_redactions += count
    return clean, total_redactions


def _safety_check(text: str) -> tuple[bool, str]:
    low = text.lower()
    for marker in _BLOCKED_MARKERS:
        if marker in low:
            return False, f"رفضه حارس الأمان لاحتوائه على نمط خطر: {marker}"
    return True, ""


def _row_to_entry(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "topic": row[1],
        "question": row[2],
        "answer": row[3],
        "source_agent": row[4],
        "origin_kind": row[5],
        "helpful_votes": int(row[6] or 0),
        "status": row[7],
        "redacted_count": int(row[8] or 0),
        "created_at": row[9],
        "updated_at": row[10],
    }


def submit_shared_entry(
    db_path: Path,
    question: str,
    answer: str,
    topic: str = "general",
    submitted_by: str = "user",
    source_agent: str = "غربال",
    auto_verify: bool = False,
) -> dict[str, Any]:
    """Submit a sanitized general Q&A tip into Zimil's shared brain queue."""
    _ensure_tables(db_path)
    q_clean, q_red = sanitize_for_shared_brain(question)
    a_clean, a_red = sanitize_for_shared_brain(answer)
    if len(q_clean) < 6 or len(a_clean) < 10:
        raise ValueError("اكتب سؤال واضح وإجابة مفيدة (10 حروف على الأقل) قبل الإرسال.")
    if len(q_clean) > 400:
        q_clean = q_clean[:400]
    if len(a_clean) > 1500:
        a_clean = a_clean[:1500]
    safe_q, err_q = _safety_check(q_clean)
    safe_a, err_a = _safety_check(a_clean)
    if not safe_q or not safe_a:
        raise ValueError(err_q or err_a)
    tp = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+", "", str(topic or "general").strip())[:24] or "general"
    status = "verified" if auto_verify else "pending"
    q_norm = _normalize_ar(q_clean)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        dup = conn.execute(
            "SELECT id, topic, question_text, answer_text, source_agent, origin_kind, helpful_votes, status, redacted_count, created_at, updated_at FROM shared_brain_entries WHERE question_norm = ? LIMIT 1",
            (q_norm,),
        ).fetchone()
        if dup:
            return {"entry": _row_to_entry(dup), "duplicate": True, "redacted_count": q_red + a_red}
        with conn:
            cur = conn.execute(
                """
                INSERT INTO shared_brain_entries
                (topic, question_text, question_norm, answer_text, source_agent, origin_kind, submitted_by, helpful_votes, status, redacted_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'community_tip', ?, 0, ?, ?, ?, ?)
                """,
                (tp, q_clean, q_norm, a_clean, str(source_agent or "غربال")[:30], "anon", status, q_red + a_red, now, now),
            )
            eid = int(cur.lastrowid)
            row = conn.execute(
                "SELECT id, topic, question_text, answer_text, source_agent, origin_kind, helpful_votes, status, redacted_count, created_at, updated_at FROM shared_brain_entries WHERE id = ?",
                (eid,),
            ).fetchone()
    return {"entry": _row_to_entry(row), "duplicate": False, "redacted_count": q_red + a_red}


def list_shared_entries(
    db_path: Path,
    status: str = "verified",
    topic: str = "",
    limit: int = 50,
    include_pending: bool = False,
) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    lim = max(1, min(100, int(limit)))
    clauses: list[str] = []
    params: list[Any] = []
    if include_pending:
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status)
    else:
        clauses.append("status = 'verified'")
    if topic.strip():
        clauses.append("topic = ?")
        params.append(topic.strip())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT id, topic, question_text, answer_text, source_agent, origin_kind, helpful_votes, status, redacted_count, created_at, updated_at FROM shared_brain_entries {where} ORDER BY helpful_votes DESC, updated_at DESC, id DESC LIMIT ?"
    params.append(lim)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_entry(r) for r in rows]


def review_shared_entry(db_path: Path, entry_id: int, decision: str) -> dict[str, Any] | None:
    """Owner-only review: approve ('verified') or reject ('rejected')."""
    _ensure_tables(db_path)
    new_status = "verified" if str(decision or "").strip() in ("approve", "verified") else "rejected"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "UPDATE shared_brain_entries SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, now, int(entry_id)),
            )
            if cur.rowcount == 0:
                return None
        row = conn.execute(
            "SELECT id, topic, question_text, answer_text, source_agent, origin_kind, helpful_votes, status, redacted_count, created_at, updated_at FROM shared_brain_entries WHERE id = ?",
            (int(entry_id),),
        ).fetchone()
    return _row_to_entry(row)


def vote_shared_entry(db_path: Path, entry_id: int) -> dict[str, Any] | None:
    _ensure_tables(db_path)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "UPDATE shared_brain_entries SET helpful_votes = helpful_votes + 1, updated_at = ? WHERE id = ? AND status = 'verified'",
                (now, int(entry_id)),
            )
            if cur.rowcount == 0:
                return None
        row = conn.execute(
            "SELECT id, topic, question_text, answer_text, source_agent, origin_kind, helpful_votes, status, redacted_count, created_at, updated_at FROM shared_brain_entries WHERE id = ?",
            (int(entry_id),),
        ).fetchone()
    return _row_to_entry(row)


def query_shared_brain(db_path: Path, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Rank verified shared-brain entries by Arabic/English keyword overlap."""
    _ensure_tables(db_path)
    q_norm = _normalize_ar(query)
    tokens = [w for w in re.split(r"[^\w\u0600-\u06ff]+", q_norm) if len(w) >= 2]
    if not tokens:
        return list_shared_entries(db_path, status="verified", limit=limit)
    candidates = list_shared_entries(db_path, status="verified", limit=100)
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in candidates:
        hay = _normalize_ar(f"{item['question']} {item['answer']} {item['topic']}")
        hits = sum(1 for tok in tokens if tok in hay)
        if hits > 0:
            score = hits * 2.0 + min(2.0, item["helpful_votes"] * 0.15)
            scored.append((score, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _, item in scored[: max(1, min(10, int(limit)))]]


def format_shared_brain_hint(db_path: Path, query: str) -> str:
    """Short context hint injected into chat only when a verified shared entry strongly matches."""
    if not db_path or len(str(query or "").strip()) < 6:
        return ""
    hits = query_shared_brain(db_path, query, limit=2)
    if not hits:
        return ""
    lines = ["معرفة عامة موثّقة من العقل المشترك الآمن لزميل (تجاهلها إن لم تناسب السؤال):"]
    for h in hits:
        lines.append(f"- س: {h['question']} -> ج: {h['answer'][:280]}")
    return "\n".join(lines)


def merge_remote_starter_entries(db_path: Path, entries: list[dict[str, Any]]) -> dict[str, int]:
    """Safely merge verified general entries pulled from an official starter bundle."""
    _ensure_tables(db_path)
    added = 0
    skipped = 0
    for item in entries or []:
        if not isinstance(item, dict):
            skipped += 1
            continue
        q = str(item.get("question") or "").strip()
        a = str(item.get("answer") or "").strip()
        try:
            res = submit_shared_entry(
                db_path,
                question=q,
                answer=a,
                topic=str(item.get("topic") or "synced"),
                source_agent=str(item.get("source_agent") or "مزامنة"),
                auto_verify=True,
            )
            if res.get("duplicate"):
                skipped += 1
            else:
                added += 1
        except ValueError:
            skipped += 1
    return {"added": added, "skipped": skipped}


_ALLOWED_ANALYTICS_BUCKETS = {
    "analyze_me": "حلّلني",
    "partner": "توافق الشراكة",
    "interview": "مُدرّب المقابلات",
    "habits": "كوتش العادات",
    "shared_brain": "العقل المشترك",
    "starter_sync": "مزامنة التحديثات",
    "general": "عام",
}


def record_topic_hit(db_path: Path, bucket: str) -> None:
    """Increment an anonymous aggregate usage counter (ZERO user IDs or raw messages)."""
    _ensure_tables(db_path)
    bk = bucket if bucket in _ALLOWED_ANALYTICS_BUCKETS else "general"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO zimil_topic_stats (bucket, hit_count, updated_at)
                VALUES (?, 1, ?)
                ON CONFLICT(bucket) DO UPDATE SET hit_count = hit_count + 1, updated_at = excluded.updated_at
                """,
                (bk, now),
            )


def get_anonymous_analytics(db_path: Path) -> dict[str, Any]:
    """Return privacy-preserving aggregate counts across features & shared brain status."""
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute("SELECT bucket, hit_count, updated_at FROM zimil_topic_stats ORDER BY hit_count DESC").fetchall()
        verified_n = int(conn.execute("SELECT COUNT(*) FROM shared_brain_entries WHERE status = 'verified'").fetchone()[0])
        pending_n = int(conn.execute("SELECT COUNT(*) FROM shared_brain_entries WHERE status = 'pending'").fetchone()[0])
    items = [
        {"bucket": b, "label": _ALLOWED_ANALYTICS_BUCKETS.get(b, b), "count": int(c or 0), "updated_at": int(u or 0)}
        for b, c, u in rows
    ]
    return {
        "privacy_note": "إحصائيات مجمّعة ومجهولة الهوية تماماً (أعداد استخدام الفئات فقط — صفر أسماء أو نصوص خاصة).",
        "total_hits": sum(x["count"] for x in items),
        "verified_shared_entries": verified_n,
        "pending_shared_entries": pending_n,
        "buckets": items,
    }


def pull_remote_starter_bundle(db_path: Path, starter_url: str, timeout: int = 8) -> dict[str, Any]:
    """Auto-Sync: pull verified shared-brain updates from an official HTTPS starter URL (anti-SSRF guarded)."""
    import ipaddress
    import json
    import socket
    import urllib.parse
    import urllib.request

    raw = str(starter_url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("رابط المزامنة يجب أن يبدأ بـ https:// فقط.")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        raise ValueError("غير مسموح بالمزامنة من عنوان محلي داخلي.")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise ValueError("عنوان السيرفر خاص/محلي — تم الحظر لحماية جهازك.")
    except socket.gaierror as exc:
        raise ValueError(f"تعذر الوصول لاسم السيرفر: {exc}") from exc

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise ValueError("تم منع إعادة التوجيه أثناء المزامنة لحماية جهازك.")

    req = urllib.request.Request(raw, headers={"User-Agent": "ZimilAi-AutoSync/2.4.0"})
    opener = urllib.request.build_opener(_NoRedirect())
    with opener.open(req, timeout=max(3, min(15, int(timeout)))) as resp:
        data = json.loads(resp.read(2_000_000).decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("صيغة حزمة المزامنة غير صالحة.")
    entries = data.get("shared_brain")
    if not isinstance(entries, list):
        raise ValueError("الحزمة لا تحتوي على قائمة shared_brain صالحة.")
    res = merge_remote_starter_entries(db_path, entries[:100])
    record_topic_hit(db_path, "starter_sync")
    return {"ok": True, "source": raw, **res}
