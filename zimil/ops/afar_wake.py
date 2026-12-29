"""Record 42 (owner): السماع من بعيد — ZiMiL hears the owner from afar.

Honest operating picture (explained to the owner, never oversold):
- The SERVER must be running (Termux open/alive on the same phone) — the
  server process is the always-on ear; the phone screen can be OFF and the
  owner can be across the room.
- Internet is NOT needed to hear the call or for local/demo replies; it is
  only needed when the answer itself comes from a cloud model.
- Hearing WORDS offline needs an offline speech recognizer: Vosk (+model,
  env ZIMIL_VOSK_MODEL) or a whisper CLI. Without one, the ear still
  detects speech bursts by energy, saves the clip, and notifies — it just
  cannot transcribe. Speaking back uses termux-tts-speak when present
  (plus a normal notification carrying the reply text either way).

The listener is OFF by default (privacy/battery) and only runs while the
owner enables «📡 سماع من بعيد». Everything is guarded: missing tools
degrade to an honest capability report instead of errors.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_CLIPS_DIR = DATA_DIR / "wake_clips"
_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "enabled": False,
    "thread": None,
    "app_state": None,
    "last_events": [],
    "started_at": "",
}
_ENERGY_THRESHOLD = 0.012  # RMS: anything clearly audible
_CLIP_SECONDS = 3
_KEEP_CLIPS = 20

_WAKE_PHRASES = ("يا زميل", "رد يا زميل", "بقولك يا زميل", "بقول لك يا زميل", "يا زميل رد")


def _norm(text: str) -> str:
    return " ".join(str(text or "").replace("ـ", "").split()).strip().lower()


def match_wake(text: str) -> bool:
    """True when the transcript contains a ZiMiL wake call."""
    t = _norm(text)
    return any(p in t for p in _WAKE_PHRASES)


def capabilities() -> dict[str, Any]:
    vosk_pkg = False
    try:
        import importlib.util

        vosk_pkg = importlib.util.find_spec("vosk") is not None
    except Exception:
        vosk_pkg = False
    vosk_model = str(os.environ.get("ZIMIL_VOSK_MODEL") or "").strip()
    vosk_model_ok = bool(vosk_model and Path(vosk_model).exists())
    whisper_cli = shutil.which("whisper") or shutil.which("whisper-cpp")
    return {
        "termux_microphone_record": bool(shutil.which("termux-microphone-record")),
        "termux_tts_speak": bool(shutil.which("termux-tts-speak")),
        "vosk_package": vosk_pkg,
        "vosk_model": vosk_model_ok,
        "offline_transcription": bool((vosk_pkg and vosk_model_ok) or whisper_cli),
        "whisper_cli": bool(whisper_cli),
        "notes_ar": [
            "السيرفر لازم يكون شغال (Termux حي على نفس الجهاز) — هو الأذن الدائمة، والشاشة تقدر تكون مقفولة.",
            "النت مش لازم عشان يسمع النداء ويرد محليًا؛ النت لازم بس عشان رد سحابي.",
            "سماع الكلام وتحويله نص أونلاين محتاج تعرف صوتي أُوفلاين (Vosk + موديله أو whisper) — من غيره بيكتشف الصوت وبيحفظ المقطع ويبلّغك.",
        ],
    }


def wav_energy(path: Path) -> float:
    """RMS energy of a wav file (0.0 when unreadable)."""
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            width = wf.getsampwidth()
            channels = wf.getnchannels()
    except Exception:
        return 0.0
    if not frames or width < 1:
        return 0.0
    import array as _array

    samples = _array.array("h")
    usable = len(frames) - (len(frames) % 2)
    try:
        samples.frombytes(frames[:usable])
    except Exception:
        return 0.0
    if channels > 1 and len(samples) >= channels:
        samples = samples[::channels]
    if not samples:
        return 0.0
    total = 0
    for s in samples:
        total += int(s) * int(s)
    return (total / len(samples)) ** 0.5 / 32768.0


def _transcribe_offline(clip: Path) -> str:
    """Best-effort offline transcription (Vosk with the owner's model, else
    whisper CLI). Returns '' honestly when no recognizer is available."""
    model_dir = str(os.environ.get("ZIMIL_VOSK_MODEL") or "").strip()
    if model_dir and Path(model_dir).exists():
        try:
            import json as _json

            import vosk as _vosk  # type: ignore

            _vosk.SetLogLevel(-1)
            model = _vosk.Model(model_dir)
            with wave.open(str(clip), "rb") as wf:
                rec = _vosk.KaldiRecognizer(model, wf.getframerate())
                words: list[str] = []
                while True:
                    chunk = wf.readframes(4000)
                    if not chunk:
                        break
                    if rec.AcceptWaveform(chunk):
                        words.append(str(_json.loads(rec.Result()).get("text") or ""))
                words.append(str(_json.loads(rec.FinalResult()).get("text") or ""))
            return " ".join(words).strip()
        except Exception:
            pass
    whisper = shutil.which("whisper")
    if whisper:
        try:
            out = subprocess.run(
                [whisper, str(clip), "--output_format", "txt", "--output_dir", str(clip.parent),
                 "--model", "tiny", "--language", "ar", "--fp16", "False"],
                capture_output=True, text=True, timeout=60,
            )
            txt_file = clip.with_suffix(".txt")
            if out.returncode == 0 and txt_file.exists():
                text = txt_file.read_text(encoding="utf-8", errors="ignore").strip()
                txt_file.unlink(missing_ok=True)
                return text
        except Exception:
            pass
    return ""


def _speak(text: str) -> bool:
    tts = shutil.which("termux-tts-speak")
    if not tts or not str(text or "").strip():
        return False
    try:
        subprocess.run([tts, str(text)[:300]], capture_output=True, text=True, timeout=20)
        return True
    except Exception:
        return False


def _reply_for(app_state: Any, heard: str) -> str:
    """Generate the far-away reply through the normal router (owner ctx).
    Falls back to a kind local line when no model answers."""
    prompt = (
        f"المالك ناداك من بعيد (الموبايل مقفول وهو بعيد عنك) وقال: «{heard}». "
        "رد عليه بصوت ودود في جملة أو جملتين قصيرتين كأنك سامعه جنبك."
    )
    try:
        ctx = app_state.tool_context(
            allow_write=False, chat_id="afar-wake", user_id="owner",
            user_role="owner", assistant_name="زميل",
        )
        res = app_state.router.generate([{"role": "user", "content": prompt}], prompt, ctx, allow_cache=True)
        reply = str((res or {}).get("reply") or "").strip()
        if reply:
            return reply[:400]
    except Exception:
        pass
    return "أنا سامعك يا مالك، موجود جنبك — قولي طلبك وهرد عليك على طول."


def _notify(app_state: Any, title: str, body: str, *, kind: str = "wake") -> None:
    try:
        app_state.notify.create(title=title, body=str(body)[:1200], kind=kind,
                                chat_id="owner-wake", action_url="#btn-live-voice-open")
    except Exception:
        pass


def _push_event(event: dict[str, Any]) -> None:
    with _LOCK:
        _STATE["last_events"] = ([event] + list(_STATE.get("last_events") or []))[:10]


def _prune_clips() -> None:
    try:
        clips = sorted(_CLIPS_DIR.glob("clip-*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in clips[_KEEP_CLIPS:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass


def _record_clip() -> Path | None:
    recorder = shutil.which("termux-microphone-record")
    if not recorder:
        return None
    try:
        _CLIPS_DIR.mkdir(parents=True, exist_ok=True)
        tag = time.strftime("%H%M%S") + "-" + hashlib.sha256(str(time.time()).encode()).hexdigest()[:4]
        clip = _CLIPS_DIR / f"clip-{tag}.wav"
        subprocess.run(
            [recorder, "-f", str(clip), "-d", str(_CLIP_SECONDS)],
            capture_output=True, text=True, timeout=_CLIP_SECONDS + 8,
        )
        return clip if clip.exists() and clip.stat().st_size > 1000 else None
    except Exception:
        return None


def _loop() -> None:
    while True:
        with _LOCK:
            if not _STATE.get("enabled"):
                return
            app_state = _STATE.get("app_state")
        clip = _record_clip()
        time.sleep(0.4)
        if clip is None:
            time.sleep(1.5)
            continue
        try:
            energy = wav_energy(clip)
        except Exception:
            energy = 0.0
        if energy < _ENERGY_THRESHOLD:
            clip.unlink(missing_ok=True)  # silence: nothing kept, nothing said
            continue
        _prune_clips()
        transcript = _transcribe_offline(clip)
        event = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "energy": round(energy, 4),
                 "clip": clip.name, "transcript": transcript[:300]}
        _push_event(event)
        if app_state is None:
            continue
        if transcript and match_wake(transcript):
            reply = _reply_for(app_state, transcript)
            event["wake_match"] = True
            event["reply"] = reply[:300]
            _push_event(event)
            _speak(reply)
            _notify(app_state, "📡 سمعتك من بعيد يا مالك", f"سمعت: «{transcript[:200]}»\nردّي: {reply}")
        elif transcript:
            _notify(app_state, "📡 سمعت صوت من بعيد", f"المقطع اتحفظ ({clip.name}) — النص: «{transcript[:200]}»")
        else:
            _notify(app_state, "📡 سمعت صوت من بعيد", f"في صوت اتسمع واتحفظ ({clip.name}) — من غير تعرف صوتي أُوفلاين مقدرتش أحوّله نص. افتحه من مجلد wake_clips واسمعه.")


def set_enabled(enabled: bool, *, app_state: Any = None) -> bool:
    with _LOCK:
        if app_state is not None:
            _STATE["app_state"] = app_state
        if enabled and not _STATE.get("enabled"):
            _STATE["enabled"] = True
            _STATE["started_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            thread = threading.Thread(target=_loop, daemon=True, name="afar-wake")
            _STATE["thread"] = thread
            thread.start()
        elif not enabled:
            _STATE["enabled"] = False
        return bool(_STATE.get("enabled"))


def status() -> dict[str, Any]:
    with _LOCK:
        return {
            "enabled": bool(_STATE.get("enabled")),
            "started_at": _STATE.get("started_at", ""),
            "capabilities": capabilities(),
            "last_events": list(_STATE.get("last_events") or []),
        }
