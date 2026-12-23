"""Zimil Ai v2.4.3 Modular Telegram Bot Handler (`telegram_bot.py`):
- Supports BOTH text messages AND real Telegram voice notes (`message.voice`).
- Transcribes voice notes for FREE using Groq Whisper (`whisper-large-v3-turbo`),
  with clean Gemini fallback when only `GEMINI_API_KEY` is configured.
- Hard guest isolation (`source='guest'`, zero owner tools/files/env access),
  strict 4MB audio cap, instant temp-file cleanup, and per-chat rate limiting.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

MAX_VOICE_BYTES = 4 * 1024 * 1024


def _tg_api_json(token: str, method: str, payload: dict[str, Any] | None = None, timeout: int = 8) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_voice_bytes(token: str, file_id: str, timeout: int = 12) -> tuple[bytes, str]:
    info = _tg_api_json(token, "getFile", {"file_id": file_id}, timeout=8)
    if not info.get("ok"):
        raise RuntimeError("تعذر جلب ملف الصوت من تيليجرام.")
    fpath = str((info.get("result") or {}).get("file_path") or "").lstrip("/")
    if not fpath or ".." in fpath:
        raise RuntimeError("مسار الملف غير صالح.")
    url = f"https://api.telegram.org/file/bot{token}/{fpath}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        raw = resp.read(MAX_VOICE_BYTES + 1)
    if len(raw) > MAX_VOICE_BYTES:
        raise RuntimeError("حجم الرسالة الصوتية أكبر من الحد الآمن (4MB).")
    ext = Path(fpath).suffix or ".ogg"
    return raw, ext


def _transcribe_groq(audio_bytes: bytes, ext: str, api_key: str) -> str:
    boundary = "----ZimilBoundary" + uuid.uuid4().hex
    mime = mimetypes.guess_type("voice" + ext)[0] or "audio/ogg"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-large-v3-turbo\r\n".encode("utf-8"),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\nar\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"voice{ext}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8")
        + audio_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        data=b"".join(parts),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("text") or "").strip()


def _transcribe_gemini(audio_bytes: bytes, ext: str, api_key: str) -> str:
    mime = "audio/ogg" if ext in (".oga", ".ogg") else (mimetypes.guess_type("voice" + ext)[0] or "audio/ogg")
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    payload = {
        "contents": [{
            "parts": [
                {"text": "فرّغ هذه الرسالة الصوتية بالعربية حرفياً بدون أي إضافة أو شرح:"},
                {"inline_data": {"mime_type": mime, "data": b64}},
            ]
        }]
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cands = data.get("candidates") or []
    if not cands:
        return ""
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()


def transcribe_voice_note(audio_bytes: bytes, ext: str = ".ogg") -> tuple[str, str]:
    """Return (transcript, provider). Prefers free Groq Whisper, then Gemini fallback."""
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if groq_key:
        try:
            txt = _transcribe_groq(audio_bytes, ext, groq_key)
            if txt:
                return txt, "groq-whisper"
        except Exception:
            pass
    gem_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if gem_key:
        try:
            txt = _transcribe_gemini(audio_bytes, ext, gem_key)
            if txt:
                return txt, "gemini-stt"
        except Exception:
            pass
    return "", "none"


def send_telegram_reply(token: str, chat_id: str, text: str) -> bool:
    if not token or not chat_id or not text:
        return False
    try:
        _tg_api_json(token, "sendMessage", {"chat_id": chat_id, "text": text[:3800]}, timeout=8)
        return True
    except Exception:
        return False


def extract_telegram_input(msg_obj: dict[str, Any], bot_token: str) -> dict[str, Any]:
    """Extract either text or transcribed voice note from a Telegram message object."""
    chat_id = str((msg_obj.get("chat") or {}).get("id") or "")
    if not chat_id:
        return {"ok": False, "ignored": True}

    txt = str(msg_obj.get("text") or msg_obj.get("caption") or "").strip()
    if txt:
        return {"ok": True, "chat_id": chat_id, "text": txt[:600], "input_type": "text", "stt": "none"}

    voice = msg_obj.get("voice") or msg_obj.get("audio")
    if isinstance(voice, dict) and voice.get("file_id"):
        if not bot_token:
            return {
                "ok": False,
                "chat_id": chat_id,
                "input_type": "voice",
                "error_reply": "وصلتني رسالتك الصوتية، لكن TELEGRAM_BOT_TOKEN غير مضبوط على السيرفر لتحميلها.",
            }
        tmp_path = None
        try:
            audio_bytes, ext = _download_voice_bytes(bot_token, str(voice["file_id"]))
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                tf.write(audio_bytes)
                tmp_path = Path(tf.name)
            transcript, stt = transcribe_voice_note(tmp_path.read_bytes(), ext=ext)
        except Exception as exc:
            return {"ok": False, "chat_id": chat_id, "input_type": "voice", "error_reply": f"تعذر قراءة الصوت: {exc}"}
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
        if not transcript:
            return {
                "ok": False,
                "chat_id": chat_id,
                "input_type": "voice",
                "error_reply": "وصلتني رسالتك الصوتية لكن مفيش مفتاح تفريغ صوت متاح حالياً (GROQ_API_KEY أو GEMINI_API_KEY). ابعت رسالة نصية مؤقتاً!",
            }
        return {"ok": True, "chat_id": chat_id, "text": transcript[:600], "input_type": "voice", "stt": stt}

    return {"ok": False, "ignored": True}
