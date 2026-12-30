"""ZiMiL STRICT Wake-Word Filter (`wake_intent.py`).

EXACT OWNER DIRECTIVE (Record 50/51 — the two SECRET phrases only):
- Accept **ONLY**: 1) **«بقولك يا زميل»** 2) **«يا زميل»**
  (minor spacing tolerated: «بقول لك يا زميل»).
- The secret words «يا زميل» must be present in the utterance (alone or
  after «بقولك»); anything without them — «يا زميلي», casual friend-talk —
  is IGNORED (`should_reply=False`). Silence. The phrase alone = ack («تحت أمرك»); phrase + request =
  execute the tail. This filter is the single source of truth for the
  browser toggle, the far ear AND the Android wake service.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

WAKE_REPLIES_AR: tuple[str, ...] = (
    "معاك يا سيدي، قولي عايز إيه؟",
    "سامعك كويس، أمرك؟",
    "أيوة موجود، اتفضل.",
    "عيوني ليك، قولي بسرعة.",
    "تمام، أنا مركز معاك.",
)

WAKE_REPLIES_EN: tuple[str, ...] = (
    "I'm here — go ahead.",
    "Listening. What do you need?",
)

STRICT_WAKE_PHRASES: tuple[str, ...] = (
    "بقولك يا زميل",
    "يا زميل",
)

_TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_PUNCT_RE = re.compile(r"[^\w\s\u0600-\u06FF]+")

# STRICT (Record 51, tightened Record 52): the two secret phrases ONLY,
# at the START of the utterance. «يا زميلي» never matches (?=\s|$)
# after «زميل»); anything before the phrase (any other wording) means
# NO wake — the old standalone variants were deleted entirely, code
# and all. «بقولك يا زميل» is checked first so its tail handling wins
# over the bare «يا زميل».
_STRICT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("بقولك يا زميل", re.compile(r"^بقول\s*ل?ك\s+يا\s*زميل(?=\s|$)")),
    ("يا زميل", re.compile(r"^يا\s*زميل(?=\s|$)")),
)


def normalize_wake_text(text: str) -> str:
    """Lowercase, strip diacritics/punctuation, unify Arabic alef/ya/ta marbuta."""
    s = _TASHKEEL_RE.sub("", str(text or "")).strip().lower()
    # (older note) Arabic comma/semicolon/question marks survive the punct
    # strip below (they are inside the Arabic block) and used to break the
    # strict wake match ("بقولك يا زميل، عندي سؤال") — turn them into spaces.
    s = s.replace("،", " ").replace("؛", " ").replace("؟", " ")
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = _PUNCT_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _pick_next_reply(db_path: Path | None) -> str:
    idx = 0
    if db_path is not None:
        conn = None
        try:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path), timeout=5)
            conn.execute("CREATE TABLE IF NOT EXISTS wake_state (k TEXT PRIMARY KEY, v INTEGER)")
            row = conn.execute("SELECT v FROM wake_state WHERE k='idx'").fetchone()
            idx = int(row[0]) if row else 0
            conn.execute("INSERT INTO wake_state(k,v) VALUES('idx',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (idx + 1,))
            conn.commit()
        except Exception:
            idx = 0
        finally:
            if conn is not None:
                conn.close()
    return WAKE_REPLIES_AR[idx % len(WAKE_REPLIES_AR)]


def evaluate_wake_intent(text: str, *, db_path: Path | None = None, owner_voice_ok: bool | None = None) -> dict[str, Any]:
    """Return `should_reply=True` ONLY when the utterance STARTS with
    «بقولك يا زميل» (or its spacing variant) or «يا زميل»."""
    norm = normalize_wake_text(text)
    if not norm:
        return {
            "ok": True, "should_reply": False, "mode": "ignore", "confidence": 0.99, "score": 0,
            "matched_phrase": "", "ack_reply": "", "command_tail": "",
            "reasons": ["نص فارغ"], "allowed_phrases": list(STRICT_WAKE_PHRASES),
        }

    if owner_voice_ok is False:
        return {
            "ok": True, "should_reply": False, "mode": "ignore", "confidence": 0.95, "score": 0,
            "matched_phrase": "", "ack_reply": "", "command_tail": "",
            "reasons": ["بصمة الصوت غير مطابقة للمالك"], "allowed_phrases": list(STRICT_WAKE_PHRASES),
        }

    for phrase, pat in _STRICT_PATTERNS:
        m = pat.search(norm)
        if m:
            tail = norm[m.end():].strip()
            mode = "execute" if tail else "ack"
            ack = _pick_next_reply(db_path)
            return {
                "ok": True,
                "should_reply": True,
                "mode": mode,
                "confidence": 0.92,
                "score": 92,
                "matched_phrase": phrase,
                "ack_reply": ack,
                "command_tail": tail,
                "reasons": [f"مطابقة صارمة لعبارة النداء المعتمدة: «{phrase}»"],
                "allowed_phrases": list(STRICT_WAKE_PHRASES),
            }

    return {
        "ok": True,
        "should_reply": False,
        "mode": "ignore",
        "confidence": 0.96,
        "score": 0,
        "matched_phrase": "",
        "ack_reply": "",
        "command_tail": "",
        "reasons": ["مرفوض — العبارات السرية المسموحة فقط: «بقولك يا زميل» أو «يا زميل»"],
        "allowed_phrases": list(STRICT_WAKE_PHRASES),
    }


def check_wake_intent(
    text: str,
    db_path: Path | None = None,
    *,
    is_owner_voice: bool | None = None,
    owner_voice_match: bool | None = None,
    **_ignored: Any,
) -> dict[str, Any]:
    """Back-compatible wrapper enforcing the strict 2-phrase wake rule."""
    v_ok = is_owner_voice if is_owner_voice is not None else owner_voice_match
    return evaluate_wake_intent(text, db_path=db_path, owner_voice_ok=v_ok)
