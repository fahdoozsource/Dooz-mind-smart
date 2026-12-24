"""ZiMiL v2.4.2 Smart Wake-Word & Addressed-To-Me Intent Filter (`wake_intent.py`).

Solves two real-world Egyptian Arabic voice problems:
1) Supports natural variations — not only «يا زميل», also «يا زميلي», «إيه يا زميلي»,
   «رد يا زميلي», «قولي يا زميلي», «يا zimil», «hey zimil».
2) Distinguishes calling ZiMiL the assistant vs. chatting casually with a human friend
   (e.g. «إيه يا زميلي عامل إيه», «إنت فين يا زميلي», «واحد زميلي قالي امبارح»).
   When ambiguous or directed at a human friend → stays SILENT (`should_reply=False`).
3) Rotates short, natural, non-repetitive Egyptian Arabic acknowledgments (tracked in SQLite).
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

# Varied, concise, friendly Egyptian Arabic wake replies (never robotic or repeated back-to-back)
WAKE_REPLIES_AR: tuple[str, ...] = (
    "معاك يا سيدي، قولي عايز إيه؟",
    "سامعك، أمرك؟",
    "ها، إيه الجديد؟",
    "عيوني ليك، اتفضل.",
    "موجود أهو، احكي.",
    "تحت أمرك، قولي بسرعة.",
    "أيوه سامعك كويس، إيه المطلوب؟",
    "معاك على طول، نبدأ بإيه؟",
    "أهو، كنت منتظرك — قولي.",
    "تمام، أنا مركز معاك.",
)

WAKE_REPLIES_EN: tuple[str, ...] = (
    "I'm here — what do you need?",
    "Listening. Go ahead.",
    "Right here. What's up?",
    "Ready whenever you are.",
)

_TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_PUNCT_RE = re.compile(r"[^\w\s\u0600-\u06FF]+")

# Direct vocative / wake patterns (normalized Arabic)
_WAKE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|\s)(?:ايه\s+|رد\s+|قول(?:ي)?\s+|اسمع(?:ني)?\s+|لو\s+سمحت\s+|معلش\s+|طب\s+|طيب\s+)?يا\s*(?:زميل|زميلي|زيميل|زيميلي|zimil)(?=\s|$)"),
    re.compile(r"(?:^|\s)(?:hey|hi|ok|okay|yo)\s+zimil(?=\s|$)"),
    re.compile(r"(?:^|\s)zimil(?=\s|$)"),
)

# Cues that strongly indicate calling / commanding an AI assistant
_ASSISTANT_CUES: tuple[str, ...] = (
    "افتح", "شغل", "اقفل", "دور", "ابحث", "بحث", "لخص", "ترجم", "احسب", "اكتب", "اعمل",
    "فكرني", "ذكرني", "تذكير", "منبه", "ميعاد", "الساعه", "الوقت", "الطقس", "الجو",
    "ترند", "ترندات", "اخبار", "الاخبار", "خطة", "خطه", "كود", "راجع", "نظف", "امسح",
    "صورة", "صوره", "صور", "فيديو", "كاميرا", "يوتيوب", "واتساب", "جوجل", "تطبيق", "ملف",
    "موبايل", "تليفون", "صوت", "موسيقي", "رد علي", "رد عليا", "ساعدني", "فهمني", "اشرح",
    "قولي", "قول لي", "ابعت", "سجل", "احفظ", "نزل", "حمل", "قارن", "حلل", "اقترح",
    "open", "search", "remind", "translate", "summarize", "weather", "time", "trend",
)

# Cues that strongly indicate chatting with a human friend named/called «يا زميلي»
_HUMAN_CHAT_CUES: tuple[str, ...] = (
    "عامل ايه", "عامله ايه", "اخبارك", "ازيك", "فينك", "انت فين", "رايح فين", "هتيجي",
    "هتروح", "قابلتك", "شوفتك", "امبارح", "اول امبارح", "القهوه", "القهوة", "الشاي",
    "كوبايه", "كوباية", "سلفني", "فلوس", "استناني", "مراتي", "خطيبتي", "صاحبك",
    "ابوك", "امك", "اخوك", "نايم", "صاحي", "تعالي", "تعال ", "اركب", "هاتلي",
    "روح هات", "يا اسطي", "يا اسطى", "وحشتني", "يلا ننزل", "هننزل", "متغديتش", "اكلت",
    "العب كورة", "هنلعب", "هتسهر", "عازمك", "بص يا", "خد يا", "مشغول",
)

# Third-person references («my coworker/colleague» — definitely NOT calling ZiMiL!)
_THIRD_PERSON_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:واحد|كان|مع|عن|من|بتاع|صاحبي|دا|ده|هو)\s+زميل[ي]?"),
    re.compile(r"زميل[ي]?\s+(?:في|بتاع|اللي|كان|قال|قالي|راح|جه|بتاعي|عندي|من)"),
)

# Bare direct call phrases aimed directly at waking the phone assistant
_EXACT_DIRECT_CALLS: tuple[str, ...] = (
    "يا زميل", "يا زميلي", "ايه يا زميلي", "ايه يا زميل", "رد يا زميلي",
    "رد يا زميل", "اسمع يا زميل", "اسمع يا زميلي", "يا zimil", "hey zimil", "ok zimil",
)


def normalize_wake_text(text: str) -> str:
    """Lowercase, strip diacritics/punctuation, unify Arabic alef/ya/ta marbuta."""
    s = _TASHKEEL_RE.sub("", str(text or "")).strip().lower()
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = _PUNCT_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_english(text: str) -> bool:
    return bool(re.search(r"[a-z]", text)) and not bool(re.search(r"[\u0600-\u06FF]", text))


def pick_wake_reply(
    db_path: Path | None = None,
    user_id: str = "owner",
    *,
    english: bool = False,
) -> str:
    """Return a short, fresh acknowledgment that never repeats the immediately previous line."""
    pool = WAKE_REPLIES_EN if english else WAKE_REPLIES_AR
    if db_path is None:
        return pool[0]

    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=5)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS wake_state ("
                "user_id TEXT PRIMARY KEY, last_idx INTEGER NOT NULL DEFAULT -1, updated_at TEXT)"
            )
            row = conn.execute("SELECT last_idx FROM wake_state WHERE user_id = ?", (user_id,)).fetchone()
            prev = int(row[0]) if row else -1
            nxt = (prev + 1) % len(pool)
            conn.execute(
                "INSERT INTO wake_state(user_id, last_idx, updated_at) VALUES(?, ?, datetime('now')) "
                "ON CONFLICT(user_id) DO UPDATE SET last_idx=excluded.last_idx, updated_at=excluded.updated_at",
                (user_id, nxt),
            )
            conn.commit()
            return pool[nxt]
        finally:
            conn.close()
    except Exception:
        return pool[0]


def check_wake_intent(
    text: str,
    *,
    db_path: Path | None = None,
    user_id: str = "owner",
    in_followup_window: bool = False,
    owner_voice_match: bool | None = None,
) -> dict[str, Any]:
    """Classify whether spoken text is addressed to ZiMiL vs. casual human friend talk.

    Returns:
        trigger / should_reply: bool (False => stay completely silent!)
        mode: "execute" | "listen" | "followup" | "silent"
        confidence: 0.0–0.99 (never claims 100%)
        score: int decision score
        task_text: cleaned command after stripping the wake phrase
        ack_reply: varied short reply when triggered, else ""
        reasons: short human-readable explanation in Arabic
    """
    raw = str(text or "").strip()
    norm = normalize_wake_text(raw)
    english = _is_english(norm)

    if not norm:
        return {
            "trigger": False, "should_reply": False, "mode": "silent",
            "confidence": 0.0, "score": 0, "wake_phrase": "",
            "task_text": "", "ack_reply": "", "reasons": ["لا يوجد كلام مسموع."],
        }

    # Optional owner voiceprint lock (from voice_guard.py)
    if owner_voice_match is False:
        return {
            "trigger": False, "should_reply": False, "mode": "silent",
            "confidence": 0.92, "score": -100, "wake_phrase": "",
            "task_text": "", "ack_reply": "",
            "reasons": ["بصمة الصوت لا تطابق صوت المالك — تجاهل تلقائي لحمايتك."],
        }

    # 1) Third-person mention ("واحد زميلي قالي", "زميلي في الشغل") -> always ignore
    for pat in _THIRD_PERSON_PATTERNS:
        if pat.search(norm):
            return {
                "trigger": False, "should_reply": False, "mode": "silent",
                "confidence": 0.91, "score": -60, "wake_phrase": "",
                "task_text": "", "ack_reply": "",
                "reasons": ["الحديث عن شخص ثالث (زميل/صاحب) وليس نداءً مباشراً للمساعد."],
            }

    # 2) Detect wake phrase
    matched_phrase = ""
    remainder = norm
    for pat in _WAKE_PATTERNS:
        m = pat.search(norm)
        if m:
            matched_phrase = m.group(0).strip()
            remainder = (norm[:m.start()] + " " + norm[m.end():]).strip()
            break

    # 3) Score assistant-directed vs human-directed cues
    score = 0
    reasons: list[str] = []

    if matched_phrase:
        score += 35
        reasons.append(f"تم رصد نداء: «{matched_phrase}»")
    elif in_followup_window:
        score += 20
        reasons.append("ضمن نافذة متابعة قصيرة بعد رد سابق.")
    else:
        return {
            "trigger": False, "should_reply": False, "mode": "silent",
            "confidence": 0.85, "score": 0, "wake_phrase": "",
            "task_text": "", "ack_reply": "",
            "reasons": ["لا يوجد نداء موجه لـ ZiMiL — صمت تلقائي."],
        }

    # Exact explicit call ("رد يا زميلي" / "يا زميل") with no friend-talk words
    if norm in _EXACT_DIRECT_CALLS:
        score += 30
        reasons.append("نداء مباشر صريح للمساعد.")

    # Assistant cues boost strongly
    a_hits = [c for c in _ASSISTANT_CUES if c in norm]
    if a_hits:
        boost = min(55, 25 + 10 * (len(a_hits) - 1))
        score += boost
        reasons.append("أمر/طلب واضح لمساعد ذكي: " + "، ".join(a_hits[:3]))

    # Human friend-talk cues suppress strongly!
    h_hits = [c for c in _HUMAN_CHAT_CUES if c in norm]
    if h_hits:
        penalty = min(85, 50 + 15 * (len(h_hits) - 1))
        score -= penalty
        reasons.append("مؤشر حديث شخصي مع صديق: " + "، ".join(h_hits[:3]))

    # Calling "يا زميلي" vs "يا زميل" without a task needs extra caution!
    if "زميلي" in norm and not a_hits and norm not in _EXACT_DIRECT_CALLS:
        score -= 25
        reasons.append("صيغة «يا زميلي» شائعة بين الأصدقاء — حذر إضافي.")

    # Long conversational chat without any assistant verb is likely people talking nearby
    if len(norm.split()) >= 9 and not a_hits:
        score -= 30
        reasons.append("جملة حوارية طويلة بلا أمر للمساعد.")

    # Explicit "رد يا زميلي" is unmistakable direct call
    if "رد يا زميل" in norm or "رد يا زميلي" in norm:
        score += 30
        reasons.append("طلب رد مباشر.")

    if score >= 50:
        if a_hits or (in_followup_window and remainder):
            mode = "execute" if a_hits else "followup"
        else:
            mode = "listen"
        conf = round(min(0.95, 0.58 + (score - 50) * 0.008), 2)
        return {
            "trigger": True,
            "should_reply": True,
            "mode": mode,
            "confidence": conf,
            "score": score,
            "wake_phrase": matched_phrase,
            "task_text": remainder if mode in ("execute", "followup") else "",
            "ack_reply": pick_wake_reply(db_path, user_id, english=english),
            "reasons": reasons,
        }

    # Ambiguous or friend-directed -> STAY SILENT!
    conf = round(min(0.93, 0.60 + max(0, 50 - score) * 0.006), 2)
    return {
        "trigger": False,
        "should_reply": False,
        "mode": "silent",
        "confidence": conf,
        "score": score,
        "wake_phrase": matched_phrase,
        "task_text": "",
        "ack_reply": "",
        "reasons": reasons + ["احتمال كبير إن الكلام مش موجه لـ ZiMiL — هيفضل ساكت."],
    }
