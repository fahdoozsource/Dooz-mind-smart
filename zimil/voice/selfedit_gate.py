"""Record 53 (owner, strict): voice commands that EDIT ZiMiL ITSELF
(rules, settings toggles, reserves, corrections lexicon, guest mode,
company control) execute ONLY when BOTH hold:

1. the owner's voiceprint learning is FULLY complete — the 120 quality
   minutes AND every mood/degree covered (`learning_status.ready`), and
2. THIS utterance's speaker verifies as the owner
   (`verify(...)["speaker_is_owner"]`).

Anyone else's voice — even spoken into the owner's own phone — never
edits ZiMiL. Typed/chat self-edits still require the owner account/
owner-mode session (enforced by the callers' `is_owner`), exactly as
the owner directed. Read-only/general commands are untouched.

This module is the single gate used by the unified commands layer and
the far ear; recording/verification never breaks normal conversation.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def voiceprint_fully_ready(db_path: Path | str | None) -> tuple[bool, dict[str, Any]]:
    """(ready, learning_status) — ready only at 120 quality minutes +
    every mood covered. Any error → not ready (fail closed)."""
    try:
        from zimil.voice.voice_guard import VoiceProfileStore

        st = VoiceProfileStore(Path(db_path)).learning_status()
        return bool(st.get("ready")), st
    except Exception:
        return False, {}


def speaker_is_owner_from_wav(wav_bytes: bytes, db_path: Path | str | None) -> bool:
    """True only when this exact audio verifies as the owner's voice
    (enrolled voiceprint + at/above the speaker threshold)."""
    try:
        from zimil.voice.voice_guard import VoiceProfileStore, extract_wav_features

        if not wav_bytes:
            return False
        feats = extract_wav_features(wav_bytes)
        if not feats:
            return False
        res = VoiceProfileStore(Path(db_path)).verify(feats)
        return bool(res.get("speaker_is_owner"))
    except Exception:
        return False


def speaker_is_owner_from_clip(clip: Path | str | None,
                               db_path: Path | str | None) -> bool:
    """Same check for a wav file on disk (the far ear's recorded clips)."""
    try:
        if not clip:
            return False
        data = Path(clip).read_bytes()
        return speaker_is_owner_from_wav(data, db_path)
    except Exception:
        return False


def refusal_ar(channel: str = "", *, ready: bool | None = None,
               status: dict[str, Any] | None = None) -> str:
    """The single honest refusal line for gated voice self-edits."""
    if ready is False or (status is not None and not status.get("ready")):
        st = status or {}
        mins = st.get("minutes")
        moods = st.get("covered_moods") or []
        detail = ""
        if mins is not None:
            detail = f" بصمة صوتك لسه بتتعلّم: {mins} من 120 دقيقة، ودرجات الصوت ({len(moods)}/5)."
        return ("⛔ أوامر تعديل زميل نفسه بالصوت ما بتتنفّذش غير بعد بصمة صوتك "
                "تكتمل وتتأكد إن اللي بيتكلم هو أنت فعلًا." + detail +
                " كمّل تسجيل بصمة صوتك من مكانها في زميل، أو نفّذ من حساب المالك كتابةً.")
    return ("⛔ الصوت ده مش صوت المالك — ما نفّذتش أي تعديل في زميل نفسه. "
            "كلّمني بصوتك أنت (بصمة الصوت) أو اكتب الأمر من حساب المالك.")
