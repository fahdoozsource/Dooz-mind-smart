"""Record 55 (owner): ZiMiL BUILDS NEW voices — never imitates a
specific real person. A blended voice is a named RECIPE: base
ZiMiL voices (male/female presets) combined with pitch/tempo/style
and a persona, stored as an original voice the owner grows over
time (each gender included) and usable for characters in the video
pipeline. Every generated line in ZiMiL content then comes from a
voice ZiMiL built — new, owned, not copied, not similar-by-design
to any real individual.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "voice_blends.json"

BASE_VOICES: dict[str, dict[str, Any]] = {
    "charon": {"gender": "ذكر", "tone_ar": "عميق وهادي"},
    "puck": {"gender": "ذكر", "tone_ar": "خفيف ومرح"},
    "fenrir": {"gender": "ذكر", "tone_ar": "قوي وحازم"},
    "orus": {"gender": "ذكر", "tone_ar": "دافئ ومتزن"},
    "kore": {"gender": "أنثى", "tone_ar": "ناعم وواضح"},
    "aoede": {"gender": "أنثى", "tone_ar": "دافئ وغنائي"},
    "zephyr": {"gender": "أنثى", "tone_ar": "خفيف وسريع"},
    "leda": {"gender": "أنثى", "tone_ar": "رقيق وهادي"},
    "autonoe": {"gender": "أنثى", "tone_ar": "واضح ومتزن"},
}


def _read() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def create_blend(name_ar: str, gender_ar: str, base_voices: list[str],
                 persona_ar: str = "", pitch: int = 0, tempo: float = 1.0) -> dict[str, Any]:
    name = str(name_ar or "").strip()
    if not name:
        return {"ok": False, "error_ar": "اسم الصوت الجديد إيه؟"}
    gender = str(gender_ar or "").strip()
    if gender not in ("ذكر", "أنثى"):
        # infer from bases when possible
        genders = {BASE_VOICES[b]["gender"] for b in (base_voices or []) if b in BASE_VOICES}
        gender = genders.pop() if len(genders) == 1 else "ذكر"
    bases = [b for b in (base_voices or []) if b in BASE_VOICES]
    if not bases:
        pool = [k for k, v in BASE_VOICES.items() if v["gender"] == gender]
        bases = pool[:2] if pool else list(BASE_VOICES)[:2]
    try:
        pitch_v = max(-6, min(6, int(pitch)))
    except Exception:
        pitch_v = 0
    try:
        tempo_v = max(0.7, min(1.4, float(tempo)))
    except Exception:
        tempo_v = 1.0
    st = _read()
    blends = dict(st.get("blends") or {})
    blends[name] = {"gender": gender, "bases": bases, "pitch": pitch_v,
                    "tempo": tempo_v, "persona_ar": str(persona_ar or "").strip()[:300],
                    "created_at": time.time()}
    st["blends"] = blends
    _write(st)
    recipe = blends[name]
    lines = [f"🎙️ اتبنى صوت جديد: «{name}» ({gender}) — أصوات زميل الأصلية مبنية، مش تقليد لحد.",
             f"• التركيبة: {' + '.join(bases)} | نبرة: {pitch_v:+d} | سرعة: {tempo_v}",
             f"• الشخصية: {recipe['persona_ar'] or '—'}",
             "• جاهز للربط بشخصيات خط الفيديو (اكتبه في خانة صوت الشخصية)."]
    return {"ok": True, "voice": recipe, "report_ar": "\n".join(lines)}


def suggest_bases(gender_ar: str, mood_ar: str = "") -> list[str]:
    gender = str(gender_ar or "")
    pool = [k for k, v in BASE_VOICES.items() if v["gender"] == gender] or list(BASE_VOICES)
    mood = str(mood_ar or "")
    if any(w in mood for w in ("مرح", "خفيف", "كوميدي")):
        order = ("puck", "zephyr", "charon", "kore")
    elif any(w in mood for w in ("قوي", "حازم", "شرير")):
        order = ("fenrir", "charon", "orus", "leda")
    elif any(w in mood for w in ("هادي", "حكيم", "دافئ")):
        order = ("orus", "leda", "charon", "aoede")
    else:
        order = tuple(pool)
    return [b for b in order if b in pool][:3] or pool[:2]


def list_blends() -> dict[str, Any]:
    st = _read()
    blends = st.get("blends") or {}
    lines = [f"🎙️ أصوات زميل المبنية لنفسه ({len(blends)}):"]
    if not blends:
        lines.append("• لسه مفيش — اصنع أول صوت: «اصنع صوت جديد: الاسم | النوع | الشخصية».")
    for name, b in blends.items():
        lines.append(f"• «{name}» ({b.get('gender')}): {'+'.join(b.get('bases') or [])} — {b.get('persona_ar') or 'بلا شخصية'}")
    return {"ok": True, "blends": blends, "report_ar": "\n".join(lines)}


def voice_for_character(character_name: str, voice_ar: str) -> dict[str, Any]:
    """Link a blended voice to a video-pipeline character (by name)."""
    blends = (_read().get("blends") or {})
    v = str(voice_ar or "").strip()
    if v and v not in blends:
        return {"ok": False, "error_ar": f"«{v}» مش صوت مبني معروف — اصنعه الأول."}
    try:
        from zimil.ops.video_pipeline import _read as _vp_read, _write as _vp_write

        st = _vp_read()
        chars = dict(st.get("characters") or {})
        cur = dict(chars.get(character_name) or {})
        if not cur:
            return {"ok": False, "error_ar": f"الشخصية «{character_name}» مش مسجلة في مرجع الشخصيات."}
        cur["voice_ar"] = v or cur.get("voice_ar", "")
        cur["voice_blend"] = v or None
        chars[character_name] = cur
        st["characters"] = chars
        _vp_write(st)
        return {"ok": True, "report_ar": f"🎭 «{character_name}» بقى صوته: «{v}» (صوت زميل المبني)."}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أربط الصوت ({str(exc)[:160]})"}
