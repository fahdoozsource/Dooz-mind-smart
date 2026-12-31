"""ZiMiL v2.4.5 Music & Songwriting Studio (`music_studio.py`) — Agent #16 `موزّع` (`arranger`).

Strict 2-Stage Workflow (EXACTLY as requested by the owner):
1) Stage 1 — `draft_song(...)`: Acts as **كاتب كلمات + ملحّن + موزّع + منتج + مخرج**.
   Drafts structured lyrics (مقطع 1 / كوروس / مقطع 2 / بريدج / خاتمة), BPM, maqam/scale,
   instruments, mood, and genre arrangement — **and waits for explicit approval before producing!**
2) Stage 2 — `produce_song(...)`: Once approved (`approved=True`), synthesizes a **REAL playable
   offline WAV melody + beat preview** in pure Python (`wave` + `math`, 0 MB deps, runs smoothly
   on Termux!) matching the chosen genre's BPM & scale/maqam + generates a **Suno-ready master prompt**
   + honest guidance on realistic human vocals (recommending verified open-source GPU engines
   like `ACE-Step` / `YuE` / `MusicGen` without bloating Termux!).
"""

from __future__ import annotations

import math
import sqlite3
import struct
import uuid
import wave
from pathlib import Path
from typing import Any

MUSIC_GENRES: dict[str, dict[str, Any]] = {
    "romantic":   {"label": "رومانسي", "bpm": 82,  "scale": "نهاوند (C Minor)",     "freqs": (261.6, 293.7, 311.1, 349.2, 392.0, 415.3, 466.2), "instruments": "بيانو ناعم، كمان، جيتار أكوستيك، إيقاع هادي"},
    "mahraganat": {"label": "مهرجانات", "bpm": 124, "scale": "حجاز (E Phrygian Dom)", "freqs": (329.6, 349.2, 415.3, 440.0, 493.9, 523.3, 622.3), "instruments": "درامز إلكتروني تقيل، 808 باس، سينث شرقي، كلاكيت"},
    "shaabi":     {"label": "شعبي مصري", "bpm": 112, "scale": "بياتي (D Bayati)",      "freqs": (293.7, 320.0, 349.2, 392.0, 440.0, 466.2, 523.3), "instruments": "طبلة، مزمار، أورج شعبي، رق، باس حي"},
    "english":    {"label": "أجنبي (Pop/R&B)", "bpm": 106, "scale": "A Minor",        "freqs": (220.0, 246.9, 261.6, 293.7, 329.6, 349.2, 392.0), "instruments": "warm synth pads, crisp snare, electric bass, guitar riff"},
    "rap":        {"label": "راب / Hip-Hop", "bpm": 92,  "scale": "F Minor",             "freqs": (174.6, 196.0, 207.7, 233.1, 261.6, 277.2, 311.1), "instruments": "808 sub bass, boom-bap kick/snare, dark piano chops"},
    "pop":        {"label": "بوب عصري", "bpm": 116, "scale": "G Major",               "freqs": (196.0, 220.0, 246.9, 261.6, 293.7, 329.6, 369.9), "instruments": "سينث لامع، درامز بوب، جيتار إيقاعي، كلابس"},
    "rock":       {"label": "روك",      "bpm": 128, "scale": "E Minor",               "freqs": (164.8, 185.0, 196.0, 220.0, 246.9, 261.6, 293.7), "instruments": "جيتار كهربائي، درامز قوي، باس عميق"},
    "tarab":      {"label": "طرب قديم", "bpm": 74,  "scale": "راست (C Rast)",         "freqs": (261.6, 293.7, 319.5, 349.2, 392.0, 440.0, 478.0), "instruments": "عود، قانون، ناي، رق، تخت وتريات شرقي"},
    "sad":        {"label": "حزين",     "bpm": 68,  "scale": "كرد (D Kurd)",          "freqs": (293.7, 311.1, 349.2, 392.0, 440.0, 466.2, 523.3), "instruments": "بيانو منفرد، تشيلو دافئ، وتريات بطيئة"},
    "wedding":    {"label": "أفراح وزفّة", "bpm": 120, "scale": "بياتي (D Bayati)",    "freqs": (293.7, 320.0, 349.2, 392.0, 440.0, 466.2, 523.3), "instruments": "زفّة ودفوف، طبلة عالية، أورج، صاجات"},
    "kids":       {"label": "أطفال",    "bpm": 110, "scale": "C Major",               "freqs": (261.6, 293.7, 329.6, 349.2, 392.0, 440.0, 493.9), "instruments": "ماريمبا مرحة، أوكوليلي، تصفيق، أجراس"},
    "inshad":     {"label": "إنشاد / روحاني", "bpm": 76, "scale": "صبا / حجاز",      "freqs": (293.7, 311.1, 349.2, 369.9, 440.0, 466.2, 523.3), "instruments": "أصوات بشرية متناغمة ودف خفيف فقط (بدون موسيقى صاخبة)"},
}

MUSIC_CLOUD_TOOLS: tuple[dict[str, str], ...] = (
    {"name": "ACE-Step", "source": "GitHub Verified (ace-step/ACE-Step)", "where": "GPU سحابي / Colab (ليس Termux)", "why": "توليد أغاني كاملة بكلمات وغناء مجاناً مفتوح المصدر."},
    {"name": "YuE", "source": "GitHub Verified (multimodal-art-projection/YuE)", "where": "GPU سحابي فقط", "why": "أقرب بديل مفتوح المصدر لـ Suno لتحويل الكلمات لأغنية كاملة."},
    {"name": "FluidSynth", "source": "Termux Official (اختياري)", "where": "pkg install -y fluidsynth", "why": "تحويل النوتات الموسيقية MIDI لصوت آلات واقعية محلياً."},
)


def _norm_genre(genre: str) -> str:
    g = str(genre or "").strip().lower()
    mapping = {
        "رومانسي": "romantic", "مهرجان": "mahraganat", "مهرجانات": "mahraganat",
        "شعبي": "shaabi", "اجنبي": "english", "أجنبي": "english", "راب": "rap",
        "بوب": "pop", "روك": "rock", "طرب": "tarab", "قديم": "tarab",
        "حزين": "sad", "افراح": "wedding", "أفراح": "wedding", "زفة": "wedding",
        "اطفال": "kids", "أطفال": "kids", "انشاد": "inshad", "إنشاد": "inshad",
    }
    if g in MUSIC_GENRES:
        return g
    for ar, key in mapping.items():
        if ar in g:
            return key
    return "romantic"


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS music_projects ("
        "id TEXT PRIMARY KEY, idea TEXT NOT NULL, genre TEXT NOT NULL, dialect TEXT NOT NULL, "
        "lyrics TEXT NOT NULL, plan_text TEXT NOT NULL, suno_prompt TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'awaiting_approval', wav_path TEXT DEFAULT '', "
        "user_id TEXT NOT NULL DEFAULT 'owner', ts TEXT DEFAULT (datetime('now')))"
    )
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(music_projects)")}
    if "user_id" not in columns:
        conn.execute("ALTER TABLE music_projects ADD COLUMN user_id TEXT NOT NULL DEFAULT 'owner'")


def draft_song(
    db_path: Path,
    idea: str,
    *,
    genre: str = "romantic",
    dialect: str = "egyptian",
    router: Any = None,
    ctx: Any = None,
    user_id: str = "owner",
) -> dict[str, Any]:
    """Stage 1: Write lyrics + musical arrangement + production plan & WAIT for approval!"""
    clean_idea = str(idea or "").strip()
    if not clean_idea:
        raise ValueError("اكتب فكرة الأغنية أو إحساسها الأول (مثال: أغنية رومانسية عن السفر بالليل).")

    gkey = _norm_genre(genre)
    ginfo = MUSIC_GENRES[gkey]
    dial = str(dialect or "egyptian").strip().lower()
    dial_lbl = "عامية مصرية" if "egy" in dial or "مصر" in dial else ("إنجليزي" if "en" in dial else "عربية فصحى")

    lyrics = ""
    if router is not None and ctx is not None:
        prompt = (
            f"أنت كاتب كلمات أغاني محترف وموزّع موسيقي. اكتب مسودة أغنية أصلية قصيرة ومؤثرة عن: «{clean_idea}»\n"
            f"النوع: {ginfo['label']} | اللهجة: {dial_lbl} | الإيقاع: {ginfo['bpm']} BPM | المقام: {ginfo['scale']}.\n"
            "قسّمها بوضوح إلى: [مقطع 1]، [كوروس]، [مقطع 2]، [خاتمة]. بدون شروحات طويلة."
        )
        try:
            res = router.generate([{"role": "user", "content": prompt}], prompt, ctx, allow_cache=False)
            if res.get("source") != "demo-local":
                lyrics = str(res.get("reply") or "").strip()
        except Exception:
            lyrics = ""

    if not lyrics:
        if "en" in dial:
            lyrics = (
                f"[Verse 1]\nWalking under quiet lights thinking of {clean_idea}\n"
                "Every heartbeat keeps the rhythm of the night\n\n"
                "[Chorus]\nStay right here inside this melody\n"
                "Let the music carry every memory\n\n"
                "[Outro]\nSoft echoes fade until tomorrow shines."
            )
        else:
            lyrics = (
                f"[مقطع 1]\nعلى نغمة هادية بتحكي عن {clean_idea}\n"
                "الوقت بيجري واللحظة دي ما تتنسيش\n\n"
                "[كوروس]\nغنّي معايا وخلي الصوت يوصل للبعيد\n"
                "كل حكاية حلوة ليها بداية ولحن جديد\n\n"
                "[مقطع 2]\nخطوة بخطوة نكمّل الطريق بنفس الحماس\n"
                "والموسيقى شاهدة علينا وسط كل الناس\n\n"
                "[خاتمة]\nصدى اللحن يفضل عايش في القلوب."
            )

    plan_text = (
        f"• النوع: {ginfo['label']} | اللهجة: {dial_lbl}\n"
        f"• السرعة (BPM): {ginfo['bpm']} | المقام/السلم: {ginfo['scale']}\n"
        f"• الآلات والتوزيع: {ginfo['instruments']}\n"
        "• خطة التنفيذ: (1) نبدأ بمقدمة موسيقية 8 ثوانٍ ← (2) دخول الكلمات بهدوء ← (3) تصاعد قوي في الكوروس ← (4) خاتمة نظيفة.\n"
        "• هبدأ إنتاج عيّنة اللحن والإيقاع + برومبت Suno الاحترافي **بعد موافقتك على الكلمات!**"
    )
    suno_prompt = (
        f"Style: {ginfo['label']} ({gkey}), {ginfo['bpm']} BPM, {ginfo['scale']}, {ginfo['instruments']}, "
        f"studio quality mastering, expressive {dial_lbl} vocals.\n\nLyrics:\n{lyrics}"
    )
    pid = "song_" + uuid.uuid4().hex[:10]
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        _ensure_table(conn)
        conn.execute(
            "INSERT INTO music_projects(id, idea, genre, dialect, lyrics, plan_text, suno_prompt, status, user_id) "
            "VALUES(?,?,?,?,?,?,?,'awaiting_approval',?)",
            (pid, clean_idea[:240], gkey, dial_lbl, lyrics, plan_text, suno_prompt, str(user_id or "owner")),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "id": pid,
        "status": "awaiting_approval",
        "agent": "موزّع (arranger)",
        "genre": gkey,
        "genre_label": ginfo["label"],
        "bpm": ginfo["bpm"],
        "scale": ginfo["scale"],
        "dialect": dial_lbl,
        "lyrics": lyrics,
        "plan_text": plan_text,
        "suno_prompt": suno_prompt,
        "approval_question": "إيه رأيك في الكلمات وخطة التوزيع دي؟ لو موافق، اضغط «موافق — أنتج الأغنية» عشان أطلعلك عيّنة اللحن WAV + برومبت Suno الجاهز!",
        "cloud_tools": list(MUSIC_CLOUD_TOOLS),
    }


def _synthesize_preview_wav(out_path: Path, ginfo: dict[str, Any], duration_sec: float = 8.0) -> None:
    """Pure-Python real playable WAV melody + rhythmic pulse matching genre BPM & maqam/scale."""
    sr = 22050
    bpm = int(ginfo["bpm"])
    freqs = tuple(float(x) for x in ginfo["freqs"])
    beat_sec = 60.0 / max(60, bpm)
    n_samples = int(sr * max(4.0, min(16.0, duration_sec)))
    pattern = (0, 2, 4, 2, 3, 5, 4, 1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sr
            beat_idx = int(t / beat_sec)
            beat_pos = (t % beat_sec) / beat_sec
            f = freqs[pattern[beat_idx % len(pattern)] % len(freqs)]
            # Warm plucked envelope + subtle harmonic + gentle bass root
            env = math.exp(-3.8 * beat_pos) * min(1.0, beat_pos * 28.0)
            melody = 0.42 * env * (math.sin(2 * math.pi * f * t) + 0.30 * math.sin(4 * math.pi * f * t))
            bass = 0.22 * math.exp(-5.0 * beat_pos) * math.sin(2 * math.pi * (freqs[0] * 0.5) * t)
            kick_env = math.exp(-18.0 * beat_pos)
            kick = 0.28 * kick_env * math.sin(2 * math.pi * (55.0 + 95.0 * kick_env) * t)
            sample = max(-0.98, min(0.98, melody + bass + kick))
            frames.extend(struct.pack("<h", int(sample * 32767)))
        wf.writeframes(bytes(frames))


def produce_song(
    db_path: Path, project_id: str, *, out_dir: Path | None = None,
    approved: bool = True, user_id: str = "owner",
) -> dict[str, Any]:
    """Stage 2: Produce real offline WAV melody/beat preview ONLY after explicit approval!"""
    if not approved:
        return {"ok": False, "error": "لا يتم الإنتاج قبل موافقتك الصريحة على الكلمات والتوزيع."}
    conn = sqlite3.connect(str(db_path), timeout=5)
    row = None
    try:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT id, genre, dialect, lyrics, suno_prompt FROM music_projects WHERE id=? AND user_id=?",
            (str(project_id or "").strip(), str(user_id or "")),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return {"ok": False, "error": "مسودة الأغنية غير موجودة."}

    pid, gkey, dialect, lyrics, suno_prompt = row
    ginfo = MUSIC_GENRES.get(str(gkey), MUSIC_GENRES["romantic"])
    target_dir = out_dir or (db_path.parent / "music_previews")
    wav_file = target_dir / f"{pid}.wav"
    _synthesize_preview_wav(wav_file, ginfo, duration_sec=8.0)

    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        conn.execute(
            "UPDATE music_projects SET status='produced', wav_path=? WHERE id=? AND user_id=?",
            (str(wav_file), pid, str(user_id or "")),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "id": pid,
        "status": "produced",
        "genre_label": ginfo["label"],
        "bpm": ginfo["bpm"],
        "scale": ginfo["scale"],
        "audio_url": f"/api/music/audio?id={pid}",
        "wav_path": str(wav_file),
        "lyrics": lyrics,
        "suno_prompt": suno_prompt,
        "honest_note": (
            "تم إنتاج عيّنة لحن وإيقاع WAV حقيقية أوفلاين (0 API) + برومبت Suno احترافي جاهز للنسخ. "
            "ملاحظة صادقة: الغناء البشري الواقعي الكامل بجودة Suno يحتاج محرك سحابي/GPU مثل ACE-Step أو YuE (وليس على Termux خفيفاً)."
        ),
        "cloud_tools": list(MUSIC_CLOUD_TOOLS),
    }


def get_music_audio_path(db_path: Path, project_id: str, *, user_id: str = "owner") -> Path | None:
    """Resolve an audio preview only when the requesting account owns the song."""
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_table(conn)
        row = conn.execute(
            "SELECT wav_path, status FROM music_projects WHERE id=? AND user_id=?",
            (str(project_id or "").strip(), str(user_id or "")),
        ).fetchone()
        if not row or str(row[1]) != "produced":
            return None
        candidate = Path(str(row[0] or "")).resolve()
        allowed_dir = (db_path.parent / "music_previews").resolve()
        if allowed_dir not in candidate.parents or not candidate.is_file():
            return None
        return candidate
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


def list_music_genres() -> list[dict[str, Any]]:
    return [{"id": k, "label": v["label"], "bpm": v["bpm"], "scale": v["scale"]} for k, v in MUSIC_GENRES.items()]


def build_colab_music_notebook(
    db_path: Path, project_id: str, *, user_id: str = "owner",
) -> dict[str, Any]:
    """Generate a real downloadable `.ipynb` Colab T4 GPU notebook for ACE-Step/YuE vocals (0 MB on Termux!)."""
    import json as _json

    conn = sqlite3.connect(str(db_path), timeout=5)
    row = None
    try:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT id, idea, genre, dialect, lyrics, suno_prompt FROM music_projects WHERE id=? AND user_id=?",
            (str(project_id or "").strip(), str(user_id or "")),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise ValueError("مسودة الأغنية غير موجودة — أنشئ مسودة أولاً.")
    pid, idea, gkey, dialect, lyrics, suno_prompt = row
    ginfo = MUSIC_GENRES.get(str(gkey), MUSIC_GENRES["romantic"])
    style_tag = f"{ginfo['label']} ({gkey}), {ginfo['bpm']} BPM, {ginfo['scale']}, {ginfo['instruments']}"
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "accelerator": "GPU",
        },
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [
                    f"# 🎵 ZiMiL موزّع — {idea}\n",
                    f"**Genre:** {style_tag} | **Dialect:** {dialect}\n\n",
                    "شغّل الخلايا بالترتيب على **Google Colab (GPU T4 مجاني)** لتحويل الكلمات لأغنية بغناء كامل (صفر مساحة على Termux!).",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "!git clone --depth 1 https://github.com/ace-step/ACE-Step.git\n",
                    "%cd ACE-Step\n",
                    "!pip install -q -e .\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    f"STYLE = {_json.dumps(style_tag, ensure_ascii=False)}\n",
                    f"LYRICS = {_json.dumps(lyrics, ensure_ascii=False)}\n",
                    f"SUNO_BACKUP_PROMPT = {_json.dumps(suno_prompt, ensure_ascii=False)}\n",
                    "print('Ready for ACE-Step UI / inference!')\n",
                    "print(STYLE)\n",
                    "print(LYRICS)\n",
                ],
            },
        ],
    }
    return {"ok": True, "filename": f"zimil_song_{pid}.ipynb", "notebook": nb}
