"""ZiMiL v2.4.1 Modular Toolkit:
1) Daily 30-Second Brief (`build_daily_brief`): top 3 tasks + 3 habits + 1 verified shared-brain tip.
2) Local Arabic/English OCR (`run_local_ocr`): zero-API receipt/contract/book reader via local `tesseract`
   (already installed on Termux!), extracts totals, dates & contract risk words.
3) ATS CV-vs-Job Fit Checker (`check_ats_fit`): HR أفندي match score + matched/missing keywords.
4) Quick Tags & Favorites (`favorites` SQLite table): offline 1-tap bookmark archive.
"""

from __future__ import annotations

import base64
import contextlib
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

_CONTRACT_WARN_WORDS = ("شرط جزائي", "غرامة", "إلغاء", "لا يحق", "تأخير", "خصم", "ضمان", "تنازل", "penalty", "fine", "non-refundable")
_AR_STOPWORDS = {
    "في", "من", "على", "إلى", "الى", "عن", "مع", "هذا", "هذه", "التي", "الذي", "كان", "يكون",
    "و", "أو", "او", "ثم", "أن", "ان", "ما", "لا", "لم", "لن", "كل", "بعض", "بين", "عند",
    "the", "and", "for", "with", "that", "this", "from", "are", "you", "will", "have", "our", "your",
}


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zimil_favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tag TEXT NOT NULL DEFAULT 'مرجع',
                    source TEXT NOT NULL DEFAULT 'manual',
                    created_at INTEGER NOT NULL
                )
                """
            )


# ── 1) Daily 30-Second Brief ─────────────────────────────────────────────────

def build_daily_brief(db_path: Path, owner_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id)
    tasks: list[dict[str, Any]] = []
    try:
        from zimil.ops.phone_actions import list_tasks
        tasks = [t for t in list_tasks(db_path, owner_id=uid) if not t.get("done")][:3]
    except Exception:
        tasks = []

    habits: list[dict[str, Any]] = []
    weekly_summary = ""
    try:
        from zimil.knowledge.coaches_hub import get_habit_dashboard
        hd = get_habit_dashboard(db_path, uid)
        habits = hd.get("habits") or []
        weekly_summary = str(hd.get("weekly_summary") or "")
    except Exception:
        habits = []

    tip = None
    try:
        from zimil.brain.shared_brain import list_shared_entries
        entries = list_shared_entries(db_path, status="verified", limit=10)
        if entries:
            idx = int(time.strftime("%j", time.gmtime())) % len(entries)
            tip = {"question": entries[idx]["question"], "answer": entries[idx]["answer"]}
    except Exception:
        tip = None

    fav_count = 0
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        fav_count = int(conn.execute("SELECT COUNT(*) FROM zimil_favorites WHERE owner_id = ?", (uid,)).fetchone()[0])

    return {
        "date": time.strftime("%Y-%m-%d", time.gmtime()),
        "top_tasks": [{"id": t.get("id"), "text": t.get("text") or t.get("title") or ""} for t in tasks],
        "habits": [{"id": h.get("id"), "label": h.get("label"), "done_today": bool(h.get("done_today"))} for h in habits],
        "daily_tip": tip,
        "weekly_hint": weekly_summary,
        "favorites_count": fav_count,
    }


# ── 2) Local Receipt / Contract / Image OCR (tesseract) ──────────────────────

def _analyze_ocr_text(text: str) -> dict[str, Any]:
    amounts = re.findall(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?\s*(?:جنيه|ج\.م|EGP|USD|\$|ريال|€)?", text)
    money_hits = [a.strip() for a in amounts if re.search(r"(?:جنيه|ج\.م|EGP|USD|\$|ريال|€|\.\d{2})", a)][:8]
    dates = re.findall(r"\b\d{2,4}[/\-\.]\d{1,2}[/\-\.]\d{1,4}\b", text)[:6]
    low = text.lower()
    warnings = [w for w in _CONTRACT_WARN_WORDS if w.lower() in low]
    return {
        "amounts_detected": money_hits,
        "dates_detected": dates,
        "warning_terms": warnings,
        "char_count": len(text),
        "lines_preview": [ln.strip() for ln in text.splitlines() if ln.strip()][:8],
    }


def run_local_ocr(image_b64: str, lang: str = "ara+eng") -> dict[str, Any]:
    """Run local zero-API OCR using `tesseract` on a base64 image (strictly deleted after read)."""
    tess = shutil.which("tesseract")
    if not tess:
        return {
            "ok": False,
            "error": "أداة tesseract غير مثبتة على هذا الجهاز. على Termux شغّل: pkg install -y tesseract",
            "has_tesseract": False,
        }
    raw = str(image_b64 or "").strip()
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    if not raw:
        return {"ok": False, "error": "ارفع صورة أولاً.", "has_tesseract": True}
    try:
        img_bytes = base64.b64decode(raw, validate=True)
    except Exception:
        return {"ok": False, "error": "صيغة الصورة غير صالحة.", "has_tesseract": True}
    if len(img_bytes) > 6 * 1024 * 1024:
        return {"ok": False, "error": "حجم الصورة أكبر من 6MB.", "has_tesseract": True}

    safe_lang = "ara+eng" if lang not in ("ara", "eng", "ara+eng") else lang
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tf.write(img_bytes)
        tmp_path = Path(tf.name)
    try:
        proc = subprocess.run(
            [tess, str(tmp_path), "stdout", "-l", safe_lang],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        # Fallback to eng-only if ara traineddata isn't installed
        if proc.returncode != 0 and safe_lang != "eng":
            proc = subprocess.run(
                [tess, str(tmp_path), "stdout", "-l", "eng"],
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
        if proc.returncode != 0:
            return {"ok": False, "error": f"تعذر قراءة النص: {proc.stderr[:200]}", "has_tesseract": True}
        text = proc.stdout.strip()
        return {
            "ok": True,
            "has_tesseract": True,
            "text": text,
            "analysis": _analyze_ocr_text(text),
            "privacy_note": "تمت القراءة محلياً على جهازك وحُذفت الصورة المؤقتة فوراً (صفر API).",
        }
    finally:
        tmp_path.unlink(missing_ok=True)


# ── 3) ATS CV-vs-Job Fit Checker ─────────────────────────────────────────────

def _extract_keywords(text: str) -> list[str]:
    t = str(text or "").lower()
    t = re.sub(r"[أإآ]", "ا", t)
    t = re.sub(r"ى", "ي", t)
    t = re.sub(r"ة", "ه", t)
    words = re.findall(r"[\w\u0600-\u06ff\+#\.]{3,}", t)
    seen: list[str] = []
    for w in words:
        w = w.strip(".,-+")
        if len(w) < 3 or w in _AR_STOPWORDS or w.isdigit():
            continue
        if w not in seen:
            seen.append(w)
    return seen


def check_ats_fit(job_text: str, cv_text: str) -> dict[str, Any]:
    jt = str(job_text or "").strip()
    ct = str(cv_text or "").strip()
    if len(jt) < 15 or len(ct) < 15:
        raise ValueError("الصق وصف الوظيفة ونص الـ CV (15 حرف على الأقل لكل واحد).")
    job_kws = _extract_keywords(jt)[:45]
    cv_set = set(_extract_keywords(ct))
    matched = [k for k in job_kws if k in cv_set]
    missing = [k for k in job_kws if k not in cv_set]
    score = int(round((len(matched) / max(1, len(job_kws))) * 100))
    advice = (
        "تطابق ممتاز! راجع بس تنسيق العناوين وتواريخ الخبرات قبل الإرسال."
        if score >= 75
        else (
            "تطابق جيد — أضف 3–5 كلمات مفتاحية حقيقية من اللي ناقصة جوه وصف خبراتك (بدون مبالغة)."
            if score >= 45
            else "التطابق منخفض حالياً — صِغ ملخص الـ CV وإنجازاتك لتناسب متطلبات الوظيفة بدقة."
        )
    )
    return {
        "score": score,
        "matched_count": len(matched),
        "total_job_keywords": len(job_kws),
        "matched_keywords": matched[:20],
        "missing_keywords": missing[:20],
        "advice": advice,
        "reviewer": "HR أفندي",
    }


# ── 4) Quick Tags & Favorites Offline Archive ────────────────────────────────

def add_favorite(db_path: Path, owner_id: str, title: str, content: str, tag: str = "مرجع", source: str = "manual") -> dict[str, Any]:
    _ensure_tables(db_path)
    ttl = str(title or "").strip()[:100]
    cnt = str(content or "").strip()[:4000]
    tg = str(tag or "مرجع").strip()[:24] or "مرجع"
    if not ttl or not cnt:
        raise ValueError("اكتب عنوان ومحتوى لحفظ العنصر في المفضلة.")
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO zimil_favorites (owner_id, title, content, tag, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(owner_id), ttl, cnt, tg, str(source or "manual")[:30], now),
            )
            fid = int(cur.lastrowid)
    return {"id": fid, "title": ttl, "content": cnt, "tag": tg, "source": source, "created_at": now}


def list_favorites(db_path: Path, owner_id: str, tag: str = "", query: str = "") -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    clauses = ["owner_id = ?"]
    params: list[Any] = [str(owner_id)]
    if tag.strip():
        clauses.append("tag = ?")
        params.append(tag.strip())
    if query.strip():
        clauses.append("(title LIKE ? OR content LIKE ?)")
        like = f"%{query.strip()}%"
        params.extend([like, like])
    sql = f"SELECT id, title, content, tag, source, created_at FROM zimil_favorites WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT 100"
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [{"id": r[0], "title": r[1], "content": r[2], "tag": r[3], "source": r[4], "created_at": r[5]} for r in rows]


def delete_favorite(db_path: Path, owner_id: str, fav_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM zimil_favorites WHERE id = ? AND owner_id = ?", (int(fav_id), str(owner_id)))
            return cur.rowcount > 0
