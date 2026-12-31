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

# Record 51/52 (owner): the far ear accepts ONLY the two secret phrases
# at the START of the utterance — «بقولك يا زميل» (spacing variant
# «بقول لك يا زميل») and «يا زميل» — exactly like the server filter in
# zimil/voice/wake_intent.py. Every other wording (old variants deleted
# entirely, code and all) is total silence; «يا زميلي» never wakes.
_WAKE_PHRASES = ("بقولك يا زميل", "بقول لك يا زميل")  # Record 53: ONE call only


def _norm(text: str) -> str:
    # Deliberately minimal (tatweel + whitespace only): this normalized
    # text becomes the collected command buffer, so letters of the
    # owner's actual words must survive untouched (قهوة stays قهوة).
    return " ".join(str(text or "").replace("ـ", "").split()).strip().lower()


def _wake_at_start(norm_text: str, phrase: str) -> bool:
    """True when `norm_text` STARTS with `phrase` as whole words.

    Start-anchored (Record 52, owner's order): anything before the
    secret phrase = no wake. Word boundary after the phrase matters
    too: «يا زميلي» must never wake (the «ي» right after «زميل» is a
    letter, so the match is rejected) — same rule as the server
    regex `^...(?=\\s|$)` in wake_intent.py."""
    if not norm_text.startswith(phrase):
        return False
    end = len(phrase)
    after = norm_text[end] if end < len(norm_text) else ""
    return not after or not (after.isalnum() or after == "_")


def match_wake(text: str) -> bool:
    """True when the transcript STARTS with a ZiMiL secret wake call."""
    t = _norm(text)
    return any(_wake_at_start(t, p) for p in _WAKE_PHRASES)


# Record 44 (owner strict flow): the wake call is a CONVERSATION opener.
# «بقولك يا زميل» alone → ZiMiL listens and WAITS. If the owner then says
# a command, he collects it until the owner falls silent, then answers.
# If the owner says ONLY the wake call and stays silent, ZiMiL notices
# the silence and answers like someone being called: «تحت أمرك يا دووز…»
# in warm Egyptian dialect. This flow is for the owner AND all users
# (audience=all, per the owner's standing question rule).
WAKE_PHRASES_ORDERED = _WAKE_PHRASES
OWNER_NAME_AR = "دووز"
GREETING_AR = ("تحت أمرك يا دووز! اؤمرني، عايزني أعملك إيه؟ أنا جاهز على طول.. "
               "شاور بس وأنا هتشقلبلك وأمشيلك على الحيطة!")


def greeting_for(name_ar: str = "") -> str:
    """Record 45: the wake greeting calls EACH PERSON BY HIS OWN NAME —
    the owner is «دووز», every other user by the name saved for him.
    Names are never confused (strict owner rule)."""
    name = " ".join(str(name_ar or "").split())[:40]
    if not name or name in ("دووز", "DooZ", "dooz"):
        return GREETING_AR
    return (f"تحت أمرك يا {name}! اؤمرني، عايزني أعملك إيه؟ أنا جاهز على طول.. "
            "شاور بس وأنا هتشقلبلك وأمشيلك على الحيطة!")


def _wake_remainder(norm_text: str) -> tuple[str, str] | None:
    """(phrase, remainder) if the text contains a wake call, else None.

    Longest secret phrase first («بقولك يا زميل» before the «يا زميل»
    inside it), at the START of the utterance only, whole words
    («يا زميلي» never matches)."""
    for phrase in WAKE_PHRASES_ORDERED:
        if _wake_at_start(norm_text, phrase):
            rest = norm_text[len(phrase):].strip(" ،.:-—")
            return phrase, rest
    return None


class WakeFlow:
    """Pure wake→listen→silence state machine (testable without audio).

    idle --(wake only)--> awaiting --(more speech)--> collecting
    awaiting --(silence ≥ wake_timeout)--> greeting_needed (idle)
    collecting --(silence ≥ silence_end)--> command_ready (idle)
    feed() returns event dicts; tick(now) must be polled on silence."""

    def __init__(self, *, wake_timeout: float = 4.0, silence_end: float = 1.5,
                 user_name_ar: str = ""):
        self.user_name_ar = str(user_name_ar or "")
        self.wake_timeout = float(wake_timeout)
        self.silence_end = float(silence_end)
        self.state = "idle"
        self.buffer = ""
        self._wake_at = 0.0
        self._last_speech_at = 0.0

    def reset(self) -> None:
        self.state = "idle"
        self.buffer = ""

    def feed(self, text: str, now: float) -> list[dict[str, Any]]:
        t = _norm(text)
        if not t:
            return self.tick(now)
        found = _wake_remainder(t)
        if self.state == "idle":
            if not found:
                return []
            _phrase, rest = found
            if rest:
                self.state = "collecting"
                self.buffer = rest
                self._last_speech_at = now
                return [{"type": "collecting", "buffer": self.buffer}]
            self.state = "awaiting"
            self._wake_at = now
            return [{"type": "woke"}]
        if self.state == "awaiting":
            if found and not found[1]:
                self._wake_at = now  # wake repeated: keep waiting politely
                return [{"type": "woke"}]
            self.state = "collecting"
            self.buffer = found[1] if found else t
            self._last_speech_at = now
            return [{"type": "collecting", "buffer": self.buffer}]
        # collecting
        self.buffer = f"{self.buffer} {t}".strip()
        self._last_speech_at = now
        return [{"type": "collecting", "buffer": self.buffer}]

    def tick(self, now: float) -> list[dict[str, Any]]:
        if self.state == "awaiting" and now - self._wake_at >= self.wake_timeout:
            self.reset()
            return [{"type": "greeting_needed", "text": greeting_for(self.user_name_ar)}]
        if self.state == "collecting" and now - self._last_speech_at >= self.silence_end:
            cmd = self.buffer
            self.reset()
            return [{"type": "command_ready", "text": cmd}]
        return []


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


def _reply_for(app_state: Any, heard: str, voice_verified: bool | None = None) -> str:
    """Generate the far-away reply through the normal router (owner ctx).
    Falls back to a kind local line when no model answers."""
    # Record 49 (owner): commands heard from afar go through the SAME
    # unified handler as everywhere else — rules Q&A/edits, company
    # gathering («اجمعلي القبطان والمفتّش بقاعة الاجتماعات») — owner
    # context, because the far ear only runs while the owner enables it.
    try:
        from zimil.web.unified_commands import handle_unified_command

        _cmd = handle_unified_command(
            heard, db_path=app_state.memory.db_path, channel="afar-wake",
            user_id="owner", is_owner=True, voice_verified=voice_verified)
        if _cmd and _cmd.get("reply"):
            return str(_cmd["reply"])[:400]
    except Exception:
        pass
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


def _flow_events(app_state: Any, events: list[dict[str, Any]], event: dict[str, Any],
                 clips: list | None = None) -> None:
    """Record 44: act on WakeFlow events — wake-only + silence greets the
    caller by name (دووز); wake + command answers once the owner falls
    silent (he finished speaking). No voice note spam: one greeting or
    one answer per completed call."""
    for ev in events:
        if ev.get("type") == "greeting_needed":
            reply = str(ev.get("text") or GREETING_AR)
            event["wake_greeting"] = True
            event["reply"] = reply[:300]
            _push_event(event)
            _speak(reply)
            try:
                from zimil.ops.usage_watch import record_event as _rec52

                _rec52("owner", "المالك", kind="wake", detail_ar="نداء سري من بعيد + سكوت")
            except Exception:
                pass
            _notify(app_state, "👂 ناديت عليّ وسكتّ — رديت عليك", reply)
        elif ev.get("type") == "command_ready":
            heard = str(ev.get("text") or "")
            if not heard:
                continue
            # Record 53 (owner, strict): verify THIS utterance's speaker
            # from its own recorded clips — self-editing voice commands
            # (rules/settings/…) only run for the verified owner voice
            # after the full 120-minute voiceprint (unified gate).
            _verified53 = None
            try:
                from zimil.voice.selfedit_gate import speaker_is_owner_from_clip

                _db53 = app_state.memory.db_path
                _verified53 = False
                for _c53 in (clips or []):
                    if speaker_is_owner_from_clip(_c53, _db53):
                        _verified53 = True
                        break
            except Exception:
                _verified53 = None
            reply = _reply_for(app_state, heard, voice_verified=_verified53)
            event["wake_command"] = heard[:200]
            event["reply"] = reply[:300]
            _push_event(event)
            _speak(reply)
            try:
                from zimil.ops.usage_watch import record_event as _rec52b

                _rec52b("owner", "المالك", kind="wake", detail_ar=f"أمر من بعيد: {heard[:120]}")
            except Exception:
                pass
            _notify(app_state, "📡 سمعتك من بعيد يا مالك", f"سمعت: «{heard[:200]}»\nردّي: {reply}")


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
        # Record 44: the WakeFlow lives in _STATE so silence between clips
        # is observed too (wake-only → greeting; command → answer at silence).
        flow = _STATE.get("wake_flow")
        if flow is None:
            flow = WakeFlow()
            _STATE["wake_flow"] = flow
        if energy < _ENERGY_THRESHOLD:
            clip.unlink(missing_ok=True)  # silence: nothing kept — but the flow notices it
            if app_state is not None and flow.state != "idle":
                _uclips = list(_STATE.get("utterance_clips") or [])
                _flow_events(app_state, flow.tick(time.time()),
                             {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "energy": round(energy, 4),
                              "clip": clip.name, "transcript": ""}, _uclips)
                if flow.state == "idle":
                    _STATE["utterance_clips"] = []
            continue
        _prune_clips()
        transcript = _transcribe_offline(clip)
        event = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "energy": round(energy, 4),
                 "clip": clip.name, "transcript": transcript[:300]}
        _push_event(event)
        if app_state is None:
            continue
        if transcript and (flow.state != "idle" or match_wake(transcript)):
            _uclips = _STATE.setdefault("utterance_clips", [])
            _uclips.append(str(clip))  # Record 53: keep this utterance's audio for speaker verification
            _flow_events(app_state, flow.feed(transcript, time.time()), event, list(_uclips))
            if flow.state == "idle":
                _uclips.clear()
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
        _flow = _STATE.get("wake_flow")
        return {
            "enabled": bool(_STATE.get("enabled")),
            "started_at": _STATE.get("started_at", ""),
            "capabilities": capabilities(),
            "wake_flow_state": getattr(_flow, "state", "idle"),
            "wake_greeting_ar": GREETING_AR,
            "audience": "all",
            "last_events": list(_STATE.get("last_events") or []),
        }
