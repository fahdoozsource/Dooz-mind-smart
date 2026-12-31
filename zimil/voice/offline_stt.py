"""Record 32h: offline Arabic speech-to-text on the phone itself (Vosk).

The owner asked for dictation that keeps working in airplane mode and never
sends his voice to a cloud service ("مفيش حد هيعرف هوا بيقول ايه"). This
module runs Vosk's Arabic model locally (Termux): audio bytes in, text out,
nothing leaves the device. It is deliberately honest:

- `offline_status()` reports exactly what is missing (vosk package, model
  directory, ffmpeg) with the install hints — never fakes availability.
- `offline_transcribe()` returns ("", "none") when anything is missing; callers
  decide explicitly whether to allow a cloud STT fallback.

Setup on the phone (one-time, needs internet once):
    pip install vosk
    # download the Arabic model (~50MB) and point ZIMIL_VOSK_MODEL at it:
    #   https://alphacephei.com/vosk/models  ->  vosk-model-ar-0.42
    pkg install -y ffmpeg   # converts ogg/webm voice notes to wav
Kill switch: ZIMIL_OFFLINE_STT=0.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

_CACHE: dict[str, Any] = {"model": None, "path": ""}


def _disabled() -> bool:
    return (os.environ.get("ZIMIL_OFFLINE_STT") or "").strip() == "0"


def vosk_model_dir() -> Path:
    env = (os.environ.get("ZIMIL_VOSK_MODEL") or "").strip()
    if env:
        return Path(env).expanduser()
    here = Path(__file__).resolve().parents[2]
    candidates = [
        here / "models" / "vosk-ar",
        Path.home() / "zimil-models" / "vosk-model-ar-0.42",
        Path.home() / "zimil-models" / "vosk-model-ar",
    ]
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[0]


def _vosk_importable() -> bool:
    try:
        import vosk  # noqa: F401

        return True
    except Exception:
        return False


def ffmpeg_path() -> str:
    return shutil.which("ffmpeg") or ""


def offline_status() -> dict[str, Any]:
    model_dir = vosk_model_dir()
    has_model = model_dir.is_dir() and any(model_dir.glob("graph/*")) if model_dir.is_dir() else False
    has_vosk = _vosk_importable()
    has_ffmpeg = bool(ffmpeg_path())
    available = bool(has_model and has_vosk and not _disabled())
    hints: list[str] = []
    if _disabled():
        hints.append("الكتابة الصوتية المحلية متوقفة (ZIMIL_OFFLINE_STT=0).")
    if not has_vosk:
        hints.append("ثبّت الحزمة: pip install vosk")
    if not has_model:
        hints.append(
            "نزّل نموذج العربية من alphacephei.com/vosk/models (vosk-model-ar-0.42) "
            f"وضعه في {model_dir} أو عيّن ZIMIL_VOSK_MODEL لمساره."
        )
    if not has_ffmpeg:
        hints.append("ثبّت ffmpeg لتحويل ملاحظات تيليجرام الصوتية: pkg install -y ffmpeg (ملفات WAV تعمل بدونها).")
    return {
        "available": available,
        "vosk_package": has_vosk,
        "model_dir": str(model_dir),
        "model_present": has_model,
        "ffmpeg": has_ffmpeg,
        "hint": " ".join(hints) if hints else "الكتابة الصوتية المحلية جاهزة — صوتك لا يغادر الجهاز.",
    }


def _load_model(model_dir: Path):
    key = str(model_dir)
    if _CACHE.get("path") == key and _CACHE.get("model") is not None:
        return _CACHE["model"]
    from vosk import Model

    model = Model(str(model_dir))
    _CACHE["model"] = model
    _CACHE["path"] = key
    return model


def _to_wav16k(audio_bytes: bytes, ext: str) -> bytes | None:
    ext = (ext or "").lower().lstrip(".")
    if ext == "wave":
        ext = "wav"
    if ext not in {"ogg", "oga", "opus", "webm", "wav", "mp3", "m4a"}:
        ext = "ogg"
    if ext == "wav" and audio_bytes[:4] == b"RIFF":
        return audio_bytes
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return None
    suffix = f".{ext}" if ext else ".ogg"
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / ("in" + suffix)
        dst = Path(td) / "out.wav"
        src.write_bytes(audio_bytes)
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-i", str(src), "-ar", "16000", "-ac", "1", "-f", "wav", str(dst)],
            capture_output=True,
            timeout=120,
        )
        if proc.returncode != 0 or not dst.exists():
            return None
        return dst.read_bytes()


def offline_transcribe(audio_bytes: bytes, ext: str = ".ogg") -> tuple[str, str]:
    """Transcribe locally. Returns (text, "vosk-offline") or ("", "none")."""
    if _disabled() or not audio_bytes:
        return "", "none"
    status = offline_status()
    if not (status["model_present"] and status["vosk_package"]):
        return "", "none"
    wav_bytes = _to_wav16k(audio_bytes, ext)
    if not wav_bytes:
        return "", "none"
    try:
        from vosk import KaldiRecognizer

        model = _load_model(Path(str(status["model_dir"])))
        rec = KaldiRecognizer(model, 16000)
        import io

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            if wf.getframerate() != 16000 or wf.getnchannels() != 1:
                return "", "none"
            parts: list[str] = []
            while True:
                chunk = wf.readframes(4000)
                if not chunk:
                    break
                if rec.AcceptWaveform(chunk):
                    try:
                        txt = (json.loads(rec.Result()) or {}).get("text") or ""
                    except Exception:
                        txt = ""
                    if txt.strip():
                        parts.append(txt.strip())
            try:
                txt = (json.loads(rec.FinalResult()) or {}).get("text") or ""
            except Exception:
                txt = ""
            if txt.strip():
                parts.append(txt.strip())
        text = " ".join(parts).strip()
        return (text, "vosk-offline") if text else ("", "none")
    except Exception:
        return "", "none"
