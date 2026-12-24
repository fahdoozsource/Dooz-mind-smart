"""ZiMiL v2.4.2 Human-Like Greeting & Buddy Tone Engine (`greeting_engine.py`):
- First message of a NEW conversation: warm, natural buddy opener + playful Egyptian Arabic
  (or English / matched language) phrase — feels like a real friend («زميلك بجد»).
- Subsequent turns inside the SAME chat session: ZERO greeting repetition! Straight to the answer.
- New chat / reset session: picks a fresh playful line (no repeating the exact same phrase twice).
- Shared across Web UI, Telegram, API, and APK so ZiMiL behaves as ONE unified personality.
"""

from __future__ import annotations

import hashlib
import re
import time

_AR_NEW_CHAT_OPENERS = [
    "إيه الأخبار يا معلم! صفحة جديدة على نضيف — قولّي إيه اللي في دماغك؟",
    "آهلاً بيك تاني يا زميلي! فتحنا موضوع جديد، أنا سامعك ومركز معاك.",
    "منوّر يا باشا! جديد في جديد بقى — احكيلي عاوز نشتغل على إيه؟",
    "يا مرحب بالصاحب! نبدأها صح من الأول، إيه الخطة؟",
    "إنت جيتلي هنا تاني؟ عادي ده بيتك! قولي بس إيه المطلوب وهظبطهولك.",
    "بسم الله، بداية جديدة نضيفة! إيه المهمة النهاردة يا زميلي؟",
    "جاهز ومتشحن يا معلم! ركّز معايا وقولي نبدأ منين.",
]

_EN_NEW_CHAT_OPENERS = [
    "Hey friend, fresh chat! What are we tackling today?",
    "Back for round two? Love it — drop your idea and let's go!",
    "Clean slate, sharp focus. What's on your mind?",
    "Ready when you are! Tell me what we're building or figuring out.",
]

_AR_FIRST_TIME_INTRO = (
    "إيه يا زميلي! أنا ZiMiL — فريقك الذكي بـ 14 متخصص جاهزين يساعدوك في الشغل والكود والبحث والقانون والتنظيم.\n"
    "احكيلي عاوز إيه على طول، ومن الرسالة الجاية هندخل في الموضوع فوراً من غير رغي!"
)

_EN_FIRST_TIME_INTRO = (
    "Hey! I'm ZiMiL — your smart buddy backed by 14 focused specialists for coding, research, planning, law overview & daily life.\n"
    "Tell me what you need — from the next message on, we jump straight to answers!"
)

_GREETING_PREFIX_RE = re.compile(
    r"^\s*(أهلاً|اهلا|أهلا|مرحباً|مرحبا|السلام عليكم|هلو|hi|hello|hey|welcome back)[^.!؟\n]{0,60}[.!؟\n]\s*",
    re.IGNORECASE,
)


def _is_english(text: str) -> bool:
    s = str(text or "")
    latin = len(re.findall(r"[A-Za-z]", s))
    arabic = len(re.findall(r"[\u0600-\u06FF]", s))
    return latin > arabic and latin >= 2


def is_pure_greeting(text: str) -> bool:
    low = str(text or "").strip().lower()
    if len(low) > 28:
        return False
    tokens = ("سلام", "اهلا", "أهلا", "اهلاً", "أهلاً", "هاي", "هلو", "ازيك", "إزيك", "عامل ايه", "صباح", "مساء", "hi", "hello", "hey", "yo")
    return any(t in low for t in tokens)


def pick_opener(seed: str = "", *, language: str = "ar", is_first_ever: bool = False) -> str:
    """Return a varied, natural buddy opener matching the user's language."""
    if language == "en":
        if is_first_ever:
            return _EN_FIRST_TIME_INTRO
        pool = _EN_NEW_CHAT_OPENERS
    else:
        if is_first_ever:
            return _AR_FIRST_TIME_INTRO
        pool = _AR_NEW_CHAT_OPENERS
    h = int(hashlib.sha256(f"{seed}:{int(time.time() // 2)}".encode("utf-8")).hexdigest()[:8], 16)
    return pool[h % len(pool)]


def format_turn_reply(
    user_text: str,
    raw_reply: str,
    *,
    turn_index: int,
    seed: str = "",
) -> str:
    """Apply buddy-greeting rule:
    - Turn 0 (new chat) with pure greeting -> natural opener (+ intro only on brand-new chat).
    - Turn >= 1 (ongoing chat) -> STRIP any repetitive 'أهلاً بك / مرحباً' prefix so ZiMiL talks
      like a real friend jumping straight to the answer!
    """
    lang = "en" if _is_english(user_text) else "ar"
    reply = str(raw_reply or "").strip()
    if turn_index <= 0 and is_pure_greeting(user_text):
        return pick_opener(seed or user_text, language=lang, is_first_ever=(len(user_text.strip()) <= 12))
    if turn_index >= 1:
        cleaned = _GREETING_PREFIX_RE.sub("", reply).strip()
        if len(cleaned) >= 12:
            return cleaned
    return reply
