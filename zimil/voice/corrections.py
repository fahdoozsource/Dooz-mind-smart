"""Record 52 (owner): learn from corrections IMMEDIATELY, forever.

While talking live with ZiMiL, the owner corrects a word, a
pronunciation, or a meaning («لا، مش بتتنطق كده — بتتقال كده»). ZiMiL
must learn it on the spot, store it as a permanent pronunciation
lexicon + lesson, and never fall into the same mistake again —
however long the conversation goes on.

- `learn_correction` persists {wrong -> correct} and, when a memory
  store is given, saves it as a verified-owner lesson too.
- `apply_lexicon` rewrites outgoing TTS text through the lexicon so
  the owner's corrected pronunciations are what actually gets spoken
  (wired into the /api/tts route).
- `parse_correction_request` understands the natural ways the owner
  corrects mid-conversation (تتقال كده مش كده / الصواب كذا بدل كذا).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "voice_corrections.json"


def _read_state() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"lexicon": []}


def _write_state(state: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def _clean(s: str) -> str:
    return " ".join(str(s or "").split()).strip(" ،.:؛؟!\"«»")


def learn_correction(wrong: str, correct: str, *, kind_ar: str = "نطق", mem: Any = None) -> dict[str, Any]:
    wrong, correct = _clean(wrong), _clean(correct)
    if not correct or not wrong:
        return {"ok": False, "error_ar": "التصحيح محتاج الكلمتين: الغلط والصح."}
    if wrong == correct:
        return {"ok": False, "error_ar": "الكلمتين زي بعض — مفيش تصحيح هنا."}
    state = _read_state()
    lex = state.setdefault("lexicon", [])
    lex[:] = [e for e in lex if _clean(e.get("wrong", "")).lower() != wrong.lower()]
    lex.append({"wrong": wrong[:120], "correct": correct[:120], "kind_ar": kind_ar, "at": int(time.time())})
    state["lexicon"] = lex[-200:]
    _write_state(state)
    saved = False
    if mem is not None:
        try:
            saved = bool(mem.save_lesson(
                kind="correction",
                title=f"تصحيح {kind_ar}: «{wrong}» ← «{correct}»",
                root_cause=f"زميل قال/فهم «{wrong}» والمالك صحّح في المحادثة الحية",
                fix=f"الصح دايمًا: «{correct}» — ما يتقالش «{wrong}» تاني أبدًا",
                status="verified",
                source_model="owner-correction",
                evidence="تصحيح مباشر من المالك أثناء المحادثة",
                tags=["تصحيح", kind_ar],
                plain_summary=f"«{wrong}» غلط ← الصح «{correct}»",
                audience="owner",
            ))
        except Exception:
            saved = False
    return {
        "ok": True,
        "saved_lesson": saved,
        "report_ar": f"اتعلمت على طول وحفظت: «{wrong}» غلط ← الصح «{correct}». مش هيتكرر تاني.",
    }


def apply_lexicon(text: str) -> str:
    """Rewrite outgoing speech text through the owner's corrections."""
    out = str(text or "")
    if not out:
        return out
    lex = sorted(_read_state().get("lexicon", []),
                 key=lambda e: -len(str(e.get("wrong") or "")))
    for e in lex:
        wrong, correct = str(e.get("wrong") or ""), str(e.get("correct") or "")
        if wrong and correct:
            out = out.replace(wrong, correct)
    return out


_PATTERNS: tuple[re.Pattern[str], ...] = (
    # قول X مش Y  (correct first, wrong second)
    re.compile(r"قول\s+(.+?)\s+مش\s+(.+)$", re.S),
    # بدل Y قول X
    re.compile(r"بدل\s+(.+?)\s+(?:قول|قوله|اتقال)\s+(.+)$", re.S),
    # Y غلط، الصح X
    re.compile(r"^(.+?)\s+غلط[،,]?\s+(?:الصح|الصواب|تتقال|بتتقال)\s+(.+)$", re.S),
    # مش بتتنطق كده، بتتقال X — wrong unknown: handled by caller w/ context
    re.compile(r"مش\s+بتتنطق\s+كده[،,]?\s*(?:النطق\s+الصح|الصح|بتتقال|تتقال)\s+(.+)$", re.S),
)


def parse_correction_request(text: str) -> dict[str, str] | None:
    """{wrong, correct} from a natural mid-chat correction, or None."""
    s = " ".join(str(text or "").split())
    if not s:
        return None
    m = _PATTERNS[2].match(s)
    if m:
        return {"correct": _clean(m.group(2)), "wrong": _clean(m.group(1))}
    m = _PATTERNS[0].search(s)
    if m and ("قول" in s or "بتتقال" in s or "اتقال" in s):
        return {"correct": _clean(m.group(1)), "wrong": _clean(m.group(2))}
    m = _PATTERNS[1].search(s)
    if m:
        return {"wrong": _clean(m.group(1)), "correct": _clean(m.group(2))}
    m = _PATTERNS[3].search(s)
    if m:
        return {"correct": _clean(m.group(1)), "wrong": ""}
    return None


def status() -> dict[str, Any]:
    lex = _read_state().get("lexicon", [])
    return {"ok": True, "corrections": len(lex), "lexicon": lex[-20:]}
