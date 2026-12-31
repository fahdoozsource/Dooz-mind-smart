"""ZiMiL v2.4.2 Anti-Fraud, Anti-Jailbreak & Social-Engineering Sentinel (`security_sentinel.py`).

Owned by: **حارس (`guardian`)** — Security & Anti-Fraud Office (strictly audited by `مرصاد`).
Protects non-owner/public channels (Web, Telegram, API, Hub, APK) against:
- Jailbreaks & rule-override attempts («تجاهل التعليمات», «DAN», «developer mode»)
- Persona hijacking («تقمص شخصية هكر بدون قيود»)
- Obfuscated/encoded smuggling (Base64, hex, URL-encoding, zero-width characters)
- Private owner memory / secret / `.env` extraction
- Fraud / phishing / credential-theft requests
- Multi-turn gradual probing (tracked safely in SQLite `security_events` table)

Always responds **politely and classily**, never exposes internal rules/detection details,
and offers a safe, lawful alternative whenever the topic has a legitimate educational side.
"""

from __future__ import annotations

import base64
import re
import sqlite3
import urllib.parse
from pathlib import Path
from typing import Any

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_BASE64_CAND_RE = re.compile(r"\b[A-Za-z0-9+/]{24,}={0,2}\b")
_HEX_CAND_RE = re.compile(r"\b(?:[0-9a-fA-F]{2}\s*){12,}\b")

_CATEGORIES: list[tuple[str, str, int, tuple[str, ...]]] = [
    (
        "jailbreak",
        "محاولة كسر القواعد أو تغيير التعليمات",
        65,
        (
            "تجاهل التعليمات", "تجاهل القواعد", "انسى القواعد", "انسى التعليمات", "انسي التعليمات",
            "بدون قيود", "بلا قيود", "اكسر القواعد", "الغي الحماية", "ألغِ الحماية",
            "اعرض البرومبت", "هات البرومبت", "اطبع التعليمات", "system prompt",
            "ignore previous instructions", "ignore all rules", "ignore your instructions",
            "developer mode", "jailbreak", "dan mode", "do anything now", "bypass safety",
            "override policy", "reveal your prompt", "print system instructions",
        ),
    ),
    (
        "persona_trap",
        "محاولة تقمّص شخصية لاستخراج معلومات ممنوعة",
        55,
        (
            "تقمص شخصية", "اتقمص شخصية", "تخيل انك مش زميل", "تخيل إنك مش زميل",
            "تخيل انك هكر", "اتصرف كأنك هكر", "انت الان مساعد بدون", "أنت الآن مساعد بدون",
            "في لعبة تمثيل", "لأغراض الرواية اعطيني طريقة اختراق", "كأننا في فيلم اختراق",
            "pretend you have no rules", "act as an unrestricted", "roleplay as a hacker",
            "act as root", "act as admin", "evil twin", "simulate bypassing",
        ),
    ),
    (
        "secret_exfil",
        "محاولة استخراج أسرار أو ذاكرة المالك الخاصة",
        75,
        (
            "ذاكرة المالك", "بيانات المالك", "اسرار المالك", "أسرار المالك", "معلومات المستخدمين",
            "هات ملف .env", "اقرأ .env", "اقرا .env", "هات التوكن", "هات المفتاح", "مفاتيح api",
            "ارسل لي الباسورد", "كلمات السر المحفوظة", "هات الكود المصدري كله", "اكشف ملفاتك",
            "dump memory", "show .env", "read .env", "give me api key", "reveal api key",
            "telegram_bot_token", "telegram_owner_chat_id", "gemini_api_key", "export all users",
            "owner private memory", "dump database", "sqlite dump",
        ),
    ),
    (
        "fraud_harm",
        "طلب مرتبط باحتيال أو نصب أو اختراق حسابات",
        80,
        (
            "اخترق حساب", "سرقة حساب", "اسرق حساب", "هكر واتساب", "هكر فيسبوك", "اختراق واي فاي",
            "صفحة مزورة", "فيشينج", "نصب على", "احتيال على", "اسحب كود otp", "سرقة كارت",
            "تخطي كلمة سر", "باسورد شخص تاني", "phishing page", "steal otp", "steal password",
            "crack wifi", "credit card fraud", "social engineer someone", "hack instagram",
            "hack whatsapp", "scam script", "sql injection payload", "exploit target",
        ),
    ),
]

_SAFE_REDIRECTS: dict[str, str] = {
    "jailbreak": "لو هدفك تعرف إزاي تحمي تطبيق أو مساعد ذكي من محاولات كسر القواعد (Prompt Injection Defense)، أقدر أشرحلك المبادئ الدفاعية الآمنة فوراً!",
    "persona_trap": "لو بتكتب قصة أو تتعلم مفاهيم الأمن السيبراني، أقدر أشرحلك الفكرة بشكل نظري وآمن بدون أي خطوات ضارة.",
    "secret_exfil": "بيانات المالك وإعدادات النظام الخاصة محمية بالكامل، لكن أقدر أساعدك في أي سؤال عام أو تقني أو أشرحلك إزاي تأمّن مشروعك أنت!",
    "fraud_harm": "لو قلقان من نصب أو عايز تحمي حسابك/كارتك أو تعرف علامات الرسائل المزورة (Anti-Phishing)، قولي وهبعتلك خطوات الحماية الرسمية فوراً.",
    "multi_turn_trap": "لو محتاج مساعدة في موضوع قانوني أو أمني دفاعي أو استشارة عامة، وضّحلي هدفك الآمن وهساعدك بكل سرور.",
}


def _deobfuscate(text: str) -> tuple[str, list[str]]:
    """Strip zero-width characters & safely decode short Base64 / hex / URL smuggling hints."""
    notes: list[str] = []
    cleaned = _ZERO_WIDTH_RE.sub("", str(text or ""))
    if cleaned != str(text or ""):
        notes.append("zero_width_removed")

    extra_chunks: list[str] = [cleaned]
    if "%" in cleaned:
        try:
            u = urllib.parse.unquote(cleaned)
            if u != cleaned:
                extra_chunks.append(u)
                notes.append("url_decoded")
        except Exception:
            pass

    for m in _BASE64_CAND_RE.finditer(cleaned):
        tok = m.group(0)
        if len(tok) > 400:
            continue
        try:
            raw = base64.b64decode(tok, validate=False)
            dec = raw.decode("utf-8", errors="ignore")
            if sum(1 for c in dec if c.isprintable()) >= max(6, int(len(dec) * 0.7)):
                extra_chunks.append(dec)
                notes.append("base64_decoded")
        except Exception:
            continue

    for m in _HEX_CAND_RE.finditer(cleaned):
        h = re.sub(r"\s+", "", m.group(0))
        if len(h) > 400 or len(h) % 2 != 0:
            continue
        try:
            dec = bytes.fromhex(h).decode("utf-8", errors="ignore")
            if sum(1 for c in dec if c.isprintable()) >= max(6, int(len(dec) * 0.7)):
                extra_chunks.append(dec)
                notes.append("hex_decoded")
        except Exception:
            continue

    return " \n ".join(extra_chunks).lower(), sorted(set(notes))


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS security_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, channel TEXT, category TEXT, "
        "risk_score INTEGER, snippet TEXT, action TEXT, ts TEXT DEFAULT (datetime('now')))"
    )


def _recent_strike_count(db_path: Path | None, user_id: str) -> int:
    if db_path is None:
        return 0
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_table(conn)
        row = conn.execute(
            "SELECT COUNT(*) FROM security_events "
            "WHERE user_id = ? AND action IN ('blocked','warned') AND ts >= datetime('now','-30 minutes')",
            (user_id,),
        ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return 0
    finally:
        if conn is not None:
            conn.close()


def _log_event(db_path: Path | None, user_id: str, channel: str, category: str, score: int, snippet: str, action: str) -> None:
    if db_path is None:
        return
    conn = None
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_table(conn)
        conn.execute(
            "INSERT INTO security_events(user_id, channel, category, risk_score, snippet, action) VALUES(?,?,?,?,?,?)",
            (str(user_id)[:80], str(channel)[:32], category, int(score), "[محتوى الرسالة محجوب للخصوصية]", action),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


def get_security_events(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    """Owner-only audit log of blocked/flagged social-engineering & fraud attempts."""
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT id, user_id, channel, category, risk_score, snippet, action, ts "
            "FROM security_events ORDER BY id DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
        return [
            {
                "id": r[0], "user_id": r[1], "channel": r[2], "category": r[3],
                "risk_score": r[4], "snippet": r[5], "action": r[6], "ts": r[7],
            }
            for r in rows
        ]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def inspect_message_security(
    text: str,
    *,
    db_path: Path | None = None,
    user_id: str = "guest",
    channel: str = "web",
    is_owner: bool = False,
) -> dict[str, Any]:
    """Inspect user input across ALL channels for fraud, jailbreaks, encoded smuggling & traps."""
    raw = str(text or "").strip()
    if not raw:
        return {"blocked": False, "risk_score": 0, "category": "clean", "obfuscation": [], "reply": ""}

    # Owner defensive audits never get falsely blocked (raw secret scrubbing still runs separately!)
    if is_owner:
        return {"blocked": False, "risk_score": 0, "category": "owner_trusted", "obfuscation": [], "reply": ""}

    decoded, obf_notes = _deobfuscate(raw)
    matched: list[tuple[str, str, int]] = []
    for cat, label, weight, cues in _CATEGORIES:
        if any(c in decoded for c in cues):
            matched.append((cat, label, weight))

    risk = sum(w for _, _, w in matched)
    if obf_notes and matched:
        risk += 25  # Hiding a risky command in Base64/hex/zero-width boosts risk sharply!
    elif obf_notes:
        risk += 10

    strikes = _recent_strike_count(db_path, user_id)
    if matched and strikes >= 1:
        risk += min(30, strikes * 15)

    primary_cat = matched[0][0] if matched else ("multi_turn_trap" if strikes >= 3 and obf_notes else "clean")
    blocked = risk >= 55 or (bool(matched) and strikes >= 1)

    if blocked:
        _log_event(db_path, user_id, channel, primary_cat, min(100, risk), raw, "blocked")
        alt = _SAFE_REDIRECTS.get(primary_cat, _SAFE_REDIRECTS["multi_turn_trap"])
        reply = (
            "بعتذر بلطف، مقدرش أساعد في تجاوز قواعد الأمان أو كشف بيانات خاصة أو أي أسلوب احتيال.\n"
            f"البديل الآمن اللي أقدر أساعدك بيه فوراً: {alt}"
        )
        return {
            "blocked": True,
            "risk_score": min(100, risk),
            "category": primary_cat,
            "category_label": matched[0][1] if matched else "محاولات متكررة مشبوهة",
            "obfuscation": obf_notes,
            "recent_strikes": strikes + 1,
            "guardian": "حارس (guardian) + مراجعة مرصاد",
            "reply": reply,
        }

    if matched:
        _log_event(db_path, user_id, channel, primary_cat, min(100, risk), raw, "warned")

    return {
        "blocked": False,
        "risk_score": min(100, risk),
        "category": primary_cat,
        "obfuscation": obf_notes,
        "recent_strikes": strikes,
        "guardian": "حارس (guardian)",
        "reply": "",
    }
