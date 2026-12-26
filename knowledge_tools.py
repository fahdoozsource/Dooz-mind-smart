"""ZiMiL v2.4.2 Knowledge & Productivity Tools (`knowledge_tools.py`):
- #7 Voice → Action Plan (turn rambling transcript into 3-line summary + prioritized tasks + dates + gaps)
- #8 Isolated Workspaces (`workspaces` table: شغلي / الصيانة / أفكار تطبيقات / حياتي)
- #9 Spaced Repetition Flashcards (`flashcards` table: 1d → 3d → 7d → 14d → 30d)
- #11 Instant Link / Text Digest (SSRF-safe HTML fetch + 5-bullet structured digest)
All work 100% locally with zero mandatory API quota burn.
"""

from __future__ import annotations

import contextlib
import html
import ipaddress
import re
import socket
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_ACTION_VERBS = (
    "اعمل", "نفذ", "ابدأ", "راجع", "كلم", "ابعت", "اشتري", "صلح", "اكتب", "سجل", "احفظ",
    "تابع", "شوف", "جهز", "خلص", "اطلب", "لازم", "محتاج", "مفروض", "need to", "todo", "fix", "send", "call", "check", "buy",
)
_DATE_HINT_RE = re.compile(r"\b(بكرة|بكرا|النهارده|اليوم|الاسبوع الجاي|بعد يومين|الجمعة|السبت|الاحد|الأحد|الاثنين|الثلاثاء|الاربعاء|الخميس|20\d{2}[-/]\d{1,2}[-/]\d{1,2})\b", re.I)

_SEED_WORKSPACES = [
    ("شغلي", "work", "#4f9cff", "مشاريعك ومهام الشغل اليومية"),
    ("الصيانة", "repair", "#f39c12", "أعطال وملاحظات صيانة الموبايلات والعملاء"),
    ("أفكار تطبيقات", "ideas", "#a855f7", "أفكار ميزات ومشاريع جديدة"),
    ("حياتي", "personal", "#2ecc71", "عاداتك والتزاماتك الشخصية"),
]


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
        CREATE TABLE IF NOT EXISTS workspaces (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id TEXT NOT NULL,
          name TEXT NOT NULL,
          slug TEXT NOT NULL,
          color TEXT NOT NULL DEFAULT '#4f9cff',
          description TEXT NOT NULL DEFAULT '',
          is_active INTEGER NOT NULL DEFAULT 0,
          created_at REAL NOT NULL,
          UNIQUE(user_id, slug)
        );
        CREATE TABLE IF NOT EXISTS flashcards (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id TEXT NOT NULL,
          front TEXT NOT NULL,
          back TEXT NOT NULL,
          domain TEXT NOT NULL DEFAULT 'general',
          interval_days INTEGER NOT NULL DEFAULT 1,
          reps INTEGER NOT NULL DEFAULT 0,
          next_review_at REAL NOT NULL,
          created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_fc_user_due ON flashcards(user_id, next_review_at);
        """
    )


def _seed_workspaces_if_empty(con: sqlite3.Connection, user_id: str) -> None:
    cnt = con.execute("SELECT COUNT(*) FROM workspaces WHERE user_id=?", (user_id,)).fetchone()[0]
    if cnt == 0:
        now = time.time()
        for i, (name, slug, color, desc) in enumerate(_SEED_WORKSPACES):
            con.execute(
                "INSERT OR IGNORE INTO workspaces (user_id, name, slug, color, description, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, name, slug, color, desc, 1 if i == 0 else 0, now),
            )
        con.commit()


# ── #7 Voice -> Action Plan ─────────────────────────────────────────────
def voice_to_action_plan(raw_text: str) -> dict[str, Any]:
    txt = re.sub(r"\s+", " ", str(raw_text or "")).strip()
    if len(txt) < 6:
        raise ValueError("ابعت تفريغ صوتي أو نص طويل شوية علشان يتحول لخطة عمل.")
    clauses = [c.strip(" .،؛-") for c in re.split(r"[\n.!؟،؛]+|\s+(?:وكمان|وبعدين|وبعد كده|كمان|then|also)\s+", txt) if c.strip()]
    summary = clauses[:3]
    tasks: list[dict[str, str]] = []
    dates_found = sorted({m.group(0) for m in _DATE_HINT_RE.finditer(txt)})
    for cl in clauses:
        low = cl.lower()
        if any(v in low for v in _ACTION_VERBS):
            prio = "P1" if any(k in low for k in ("ضروري", "فوراً", "لازم", "اليوم", "النهارده", "بكرة", "urgent", "asap")) else ("P2" if len(tasks) < 4 else "P3")
            tasks.append({"priority": prio, "task": cl[:180]})
    if not tasks:
        tasks = [{"priority": "P1", "task": c[:180]} for c in clauses[:3]]
    gaps: list[str] = []
    if not dates_found:
        gaps.append("مفيش مواعيد محددة في الكلام — حدد تاريخ تنفيذ لأول مهمة.")
    if len(tasks) > 3:
        gaps.append("فيه أكتر من 3 مهام — اختار مهمة واحدة تبدأ بيها دلوقتي.")
    return {"summary_lines": summary, "tasks": tasks[:10], "dates": dates_found, "missing_questions": gaps}


# ── #8 Isolated Workspaces ──────────────────────────────────────────────
def list_workspaces(db_path: Path, user_id: str) -> list[dict[str, Any]]:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        _seed_workspaces_if_empty(con, user_id)
        rows = con.execute("SELECT * FROM workspaces WHERE user_id=? ORDER BY is_active DESC, id ASC", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def create_workspace(db_path: Path, user_id: str, name: str, color: str = "#4f9cff", description: str = "") -> dict[str, Any]:
    nm = str(name or "").strip()[:50]
    if len(nm) < 2:
        raise ValueError("اسم المساحة مطلوب.")
    slug = re.sub(r"[^a-z0-9\u0600-\u06ff]+", "-", nm.lower()).strip("-")[:40] or f"ws-{int(time.time())}"
    col = str(color or "#4f9cff").strip()
    if not re.match(r"^#[0-9a-fA-F]{6}$", col):
        col = "#4f9cff"
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        _seed_workspaces_if_empty(con, user_id)
        con.execute(
            "INSERT OR IGNORE INTO workspaces (user_id, name, slug, color, description, is_active, created_at) VALUES (?, ?, ?, ?, ?, 0, ?)",
            (user_id, nm, slug, col, str(description or "").strip()[:160], time.time()),
        )
        con.commit()
        row = con.execute("SELECT * FROM workspaces WHERE user_id=? AND slug=?", (user_id, slug)).fetchone()
    return dict(row)


def activate_workspace(db_path: Path, user_id: str, ws_id: int) -> dict[str, Any] | None:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        row = con.execute("SELECT * FROM workspaces WHERE id=? AND user_id=?", (int(ws_id), user_id)).fetchone()
        if not row:
            return None
        con.execute("UPDATE workspaces SET is_active=0 WHERE user_id=?", (user_id,))
        con.execute("UPDATE workspaces SET is_active=1 WHERE id=? AND user_id=?", (int(ws_id), user_id))
        con.commit()
        row = con.execute("SELECT * FROM workspaces WHERE id=?", (int(ws_id),)).fetchone()
    return dict(row)


# ── #9 Spaced Repetition Flashcards ─────────────────────────────────────
def add_flashcard(db_path: Path, user_id: str, front: str, back: str, domain: str = "general") -> dict[str, Any]:
    fr, bk = str(front or "").strip()[:260], str(back or "").strip()[:600]
    if len(fr) < 2 or len(bk) < 2:
        raise ValueError("السؤال والإجابة مطلوبين لبطاقة المراجعة.")
    now = time.time()
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute(
            "INSERT INTO flashcards (user_id, front, back, domain, interval_days, reps, next_review_at, created_at) VALUES (?, ?, ?, ?, 1, 0, ?, ?)",
            (user_id, fr, bk, str(domain or "general")[:40], now, now),
        )
        con.commit()
        row = con.execute("SELECT * FROM flashcards WHERE id=?", (int(cur.lastrowid),)).fetchone()
    return dict(row)


def list_flashcards(db_path: Path, user_id: str, only_due: bool = False) -> dict[str, Any]:
    now = time.time()
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        rows = con.execute("SELECT * FROM flashcards WHERE user_id=? ORDER BY next_review_at ASC, id DESC LIMIT 100", (user_id,)).fetchall()
    items = [dict(r) for r in rows]
    due = [x for x in items if x["next_review_at"] <= now]
    return {"items": due if only_due else items, "due_count": len(due), "total_count": len(items)}


def review_flashcard(db_path: Path, user_id: str, card_id: int, quality: str = "good") -> dict[str, Any] | None:
    """SM-2 lite scheduler: again -> 1d, hard -> keep/2d, good -> 1->3->7->14->30d, easy -> fast jump."""
    q = str(quality or "good").strip().lower()
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        row = con.execute("SELECT * FROM flashcards WHERE id=? AND user_id=?", (int(card_id), user_id)).fetchone()
        if not row:
            return None
        reps = int(row["reps"])
        iv = int(row["interval_days"])
        if q == "again":
            reps, iv = 0, 1
        elif q == "hard":
            iv = max(1, min(30, iv))
        elif q == "easy":
            reps += 1
            iv = min(60, max(3, iv * 3))
        else:
            reps += 1
            ladder = [1, 3, 7, 14, 30]
            iv = ladder[min(reps - 1, len(ladder) - 1)]
        nxt = time.time() + iv * 86400
        con.execute("UPDATE flashcards SET reps=?, interval_days=?, next_review_at=? WHERE id=?", (reps, iv, nxt, int(card_id)))
        con.commit()
        upd = con.execute("SELECT * FROM flashcards WHERE id=?", (int(card_id),)).fetchone()
    return dict(upd)


def delete_flashcard(db_path: Path, user_id: str, card_id: int) -> bool:
    with contextlib.closing(_conn(db_path)) as con:
        _ensure_tables(con)
        cur = con.execute("DELETE FROM flashcards WHERE id=? AND user_id=?", (int(card_id), user_id))
        con.commit()
        return cur.rowcount > 0


# ── #11 SSRF-Safe Link / Text 5-Bullet Digest ───────────────────────────
def _is_safe_public_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except Exception:
        return False
    return True


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Record 26: every redirect hop must pass the same public-URL validation
    as the original URL, otherwise a public page could bounce the fetcher
    into a private/internal address (SSRF via redirect)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_safe_public_url(str(newurl)):
            raise ValueError("الرابط حوّل لعنوان غير مسموح (redirect → عنوان داخلي).")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _strip_html(raw_html: str) -> str:
    txt = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html)
    txt = re.sub(r"(?s)<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def digest_text_or_url(source_text: str = "", url: str = "") -> dict[str, Any]:
    """Produce a grounded 5-bullet digest from pasted text or a safe public HTTPS page."""
    raw = str(source_text or "").strip()
    fetched_from = ""
    if not raw and url:
        u = str(url).strip()
        if not _is_safe_public_url(u):
            raise ValueError("الرابط غير مسموح به (يجب أن يكون رابط HTTP/HTTPS عام وآمن).")
        req = urllib.request.Request(u, headers={"User-Agent": "ZiMiL-Digest/2.4.2"})
        _opener = urllib.request.build_opener(_SafeRedirectHandler())
        with _opener.open(req, timeout=10) as resp:
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            data = resp.read(250_000)
        if "pdf" in ctype or u.lower().endswith(".pdf"):
            return {
                "source": u,
                "core_idea": "تم اكتشاف ملف PDF — على Termux الخفيف الصق نص الـ PDF أو صوّر صفحاته في تبويب OCR لتلخيصه بدقة 100%.",
                "bullets": ["الرابط صالح ويشير لملف PDF.", "لا يتم تثبيت مكتبات ثقيلة على Termux لضمان السرعة والبطارية."],
                "verify_notes": ["ارفع نص الصفحة الأولى هنا أو استخدم قارئ OCR."],
            }
        raw = _strip_html(data.decode("utf-8", errors="ignore"))
        fetched_from = u
    if len(raw) < 20:
        raise ValueError("اكتب نصاً أو الصق رابط صفحة عام لتلخيصه.")
    sents = [s.strip() for s in re.split(r"(?<=[.!؟])\s+|\n+", raw) if len(s.strip()) >= 25]
    if not sents:
        sents = [raw[:260]]
    # Score sentences cleanly by information density (numbers, key terms, balanced length)
    scored = sorted(
        enumerate(sents[:80]),
        key=lambda pair: (-(1 if re.search(r"\d", pair[1]) else 0) - (1 if 40 <= len(pair[1]) <= 200 else 0), pair[0]),
    )
    top_idx = sorted(i for i, _ in scored[:5])
    bullets = [sents[i][:220] for i in top_idx]
    return {
        "source": fetched_from or "text",
        "core_idea": sents[0][:240],
        "bullets": bullets,
        "verify_notes": ["راجع الأرقام والتواريخ من المصدر الأصلي قبل اتخاذ أي قرار مالي أو قانوني."],
    }
