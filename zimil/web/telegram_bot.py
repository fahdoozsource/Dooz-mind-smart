"""ZiMiL v2.4.2 Modular Telegram Bot Handler (`telegram_bot.py`):
- Supports text messages, REAL Telegram voice notes (`message.voice`), and structured commands:
  `/start`, `/help`, `/voice` (toggle Arabic spoken reply), `/reset`, `/plan <text>`,
  `/remind <title> | <YYYY-MM-DD>` (creates cross-channel synced reminder when owner chat matches).
- Free STT via Groq Whisper (`whisper-large-v3-turbo`), Gemini `gemini-2.5-flash` fallback.
- Optional Arabic voice reply (`sendVoice`) when `voice_reply` is enabled and `edge-tts`/TTS bytes exist.
- Hard guest isolation (`source='guest'`, zero owner tools/files/env access), 4MB cap, temp cleanup.
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import mimetypes
import os
import sqlite3
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

MAX_VOICE_BYTES = 4 * 1024 * 1024

BOT_COMMANDS = [
    {"command": "start", "description": "ترحيب وتعريف سريع بزميل"},
    {"command": "help", "description": "إزاي تستخدم النص والصوت والتذكيرات"},
    {"command": "voice", "description": "تشغيل أو إيقاف الرد الصوتي بالعربي"},
    {"command": "plan", "description": "تحويل كلام طويل لخطة عمل مرقمة"},
    {"command": "reset", "description": "بدء موضوع جديد"},
    {"command": "logo", "description": "رابط تنزيل شعار ZiMiL الرسمي"},
    {"command": "trends", "description": "رصد الترندات وما يبحث عنه الناس (فتّاش)"},
    {"command": "wake", "description": "اختبار ذكاء النداء الصارم («بقولك يا زميل» أو «بقول لك يا زميل» فقط)"},
    {"command": "ads", "description": "تجهيز حملة إعلانية كاملة (هوك+نص+فيديو+صورة)"},
    {"command": "build", "description": "قوالب بناء أولية (للمراجعة من المالك)"},
    {"command": "architect", "description": "وكيل بنّاء المخصص للمواقع والتطبيقات والألعاب والبرامج"},
    {"command": "apk", "description": "رابط تنزيل وتحديث تطبيق ZiMiL للأندرويد"},
    {"command": "know", "description": "بحث سريع في الذاكرة الموثّقة أوفلاين (0 API)"},
    {"command": "think", "description": "تفكير عميق متعدد الزوايا قبل القرار (أوفلاين + AI)"},
    {"command": "digest", "description": "ملخّص أسبوعك وذاكرتك المحلية (0 API)"},
    {"command": "study", "description": "بطاقات المراجعة الذكية والتكرار المتباعد"},
    {"command": "music", "description": "استوديو الأغاني والموسيقى (مسودة ثم إنتاج بعد موافقتك)"},
    {"command": "goals", "description": "أهم 3 أولويات ليومك من ذاكرتك المحلية"},
    {"command": "rules", "description": "عرض القواعد اللي اتعلمها ZiMiL من تصحيحاتك"},
    {"command": "theme", "description": "ألوان وهوية ZiMiL الرسمية (سماوي متوازن + لمسة مصرية)"},
    {"command": "errors", "description": "صندوق أخطاء Termux وحلولها الفورية (للمالك فقط)"},
    {"command": "tools", "description": "رادار الأدوات الموثوقة والموافقة (للمالك فقط)"},
    {"command": "security", "description": "سجل صدّ الاحتيال والاختراق (للمالك فقط)"},
    {"command": "arena", "description": "عرض رتب الوكلاء والميدان (للمالك فقط)"},
    {"command": "clean", "description": "تنظيف الملفات المؤقتة بموافقتك (للمالك فقط)"},
    {"command": "handoff", "description": "برومت نقل تفاصيل المشروع لأي محادثة جديدة (للمالك)"},
]


def _tg_api_json(token: str, method: str, payload: dict[str, Any] | None = None, timeout: int = 8) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(body)
            return {"ok": False, "error_code": exc.code, "description": str(err_json.get("description") or body)}
        except Exception:
            return {"ok": False, "error_code": exc.code, "description": body or str(exc)}


def _prefs_conn(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=5)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS tg_chat_prefs (
             chat_id TEXT PRIMARY KEY,
             voice_reply INTEGER NOT NULL DEFAULT 0,
             reset_epoch REAL NOT NULL DEFAULT 0
           )"""
    )
    return con


def get_chat_prefs(db_path: Path, chat_id: str) -> dict[str, Any]:
    with contextlib.closing(_prefs_conn(db_path)) as con:
        row = con.execute("SELECT * FROM tg_chat_prefs WHERE chat_id=?", (str(chat_id),)).fetchone()
    return {"voice_reply": bool(row["voice_reply"]) if row else False, "reset_epoch": float(row["reset_epoch"]) if row else 0.0}


def set_chat_pref(db_path: Path, chat_id: str, *, voice_reply: bool | None = None, reset: bool = False) -> dict[str, Any]:
    import time
    cur = get_chat_prefs(db_path, chat_id)
    vr = cur["voice_reply"] if voice_reply is None else bool(voice_reply)
    re_ep = time.time() if reset else cur["reset_epoch"]
    with contextlib.closing(_prefs_conn(db_path)) as con:
        con.execute(
            """INSERT INTO tg_chat_prefs (chat_id, voice_reply, reset_epoch) VALUES (?, ?, ?)
               ON CONFLICT(chat_id) DO UPDATE SET voice_reply=excluded.voice_reply, reset_epoch=excluded.reset_epoch""",
            (str(chat_id), 1 if vr else 0, re_ep),
        )
        con.commit()
    return {"voice_reply": vr, "reset_epoch": re_ep}


def handle_bot_command(text: str, chat_id: str, db_path: Path, user_id: str = "owner") -> dict[str, Any] | None:
    """Delegate Telegram slash commands into the unified cross-channel command engine."""
    from zimil.core.privacy_shield import is_owner_telegram
    from zimil.web.unified_commands import handle_unified_command
    return handle_unified_command(
        text,
        db_path=db_path,
        channel="telegram",
        user_id=str(chat_id),
        is_owner=is_owner_telegram(chat_id),
    )


def _download_voice_bytes(token: str, file_id: str, timeout: int = 12) -> tuple[bytes, str]:
    info = _tg_api_json(token, "getFile", {"file_id": file_id}, timeout=8)
    if not info.get("ok"):
        raise RuntimeError(info.get("description") or "تعذر جلب ملف الصوت من تيليجرام.")
    fpath = str((info.get("result") or {}).get("file_path") or "").lstrip("/")
    if not fpath or ".." in fpath:
        raise RuntimeError("مسار الملف غير صالح.")
    url = f"https://api.telegram.org/file/bot{token}/{fpath}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        raw = resp.read(MAX_VOICE_BYTES + 1)
    if len(raw) > MAX_VOICE_BYTES:
        raise RuntimeError("حجم الرسالة الصوتية أكبر من الحد الآمن (4MB).")
    return raw, (Path(fpath).suffix or ".ogg")


def _transcribe_groq(audio_bytes: bytes, ext: str, api_key: str) -> str:
    boundary = "----ZimilBoundary" + uuid.uuid4().hex
    mime = mimetypes.guess_type("voice" + ext)[0] or "audio/ogg"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-large-v3-turbo\r\n".encode("utf-8"),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\nar\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"voice{ext}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8") + audio_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        data=b"".join(parts),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return str(json.loads(resp.read().decode("utf-8")).get("text") or "").strip()


def _transcribe_gemini(audio_bytes: bytes, ext: str, api_key: str) -> str:
    mime = "audio/ogg" if ext in (".oga", ".ogg") else (mimetypes.guess_type("voice" + ext)[0] or "audio/ogg")
    payload = {
        "contents": [{
            "parts": [
                {"text": "فرّغ هذه الرسالة الصوتية بالعربية حرفياً بدون أي إضافة أو شرح:"},
                {"inline_data": {"mime_type": mime, "data": base64.b64encode(audio_bytes).decode("ascii")}},
            ]
        }]
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cands = data.get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts")) if cands else []
    return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()


def convert_audio_to_wav16(audio_bytes: bytes, ext: str = ".ogg") -> bytes | None:
    """Convert a Telegram voice note (ogg/opus) to 16kHz mono 16-bit WAV bytes.

    Uses the system `ffmpeg` when present (installed on the owner's Termux);
    returns None silently otherwise so passive voice learning never breaks chat.
    """
    import shutil
    import subprocess

    ff = shutil.which("ffmpeg")
    if not ff or not audio_bytes:
        return None
    try:
        proc = subprocess.run(
            [ff, "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
            input=audio_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25,
        )
        if proc.returncode == 0 and len(proc.stdout) > 2048:
            return proc.stdout
    except Exception:
        return None
    return None


def transcribe_voice_note(
    audio_bytes: bytes, ext: str = ".ogg", *, allow_cloud: bool = True
) -> tuple[str, str]:
    """Transcribe locally first; cloud fallback is controlled by allow_cloud."""
    _log = logging.getLogger(__name__)
    ext = str(ext or ".ogg").lower().strip()
    if not ext.startswith("."):
        ext = "." + ext
    if ext == ".wave":
        ext = ".wav"
    if ext not in {".ogg", ".oga", ".opus", ".webm", ".wav", ".mp3", ".m4a"}:
        ext = ".ogg"
    # Record 32h: local on-device Arabic STT FIRST (airplane mode + privacy —
    # the owner's voice never leaves the phone when a Vosk model is installed).
    try:
        from zimil.voice.offline_stt import offline_transcribe

        _txt, _how = offline_transcribe(audio_bytes, ext)
        if _txt:
            return _txt, _how
    except Exception:
        pass
    if not allow_cloud:
        return "", "offline-unavailable"
    # Record 33: multi-account key pools — a quota-exhausted key fails over
    # to the owner's next account key automatically.
    try:
        from zimil.providers.router_providers import _env_keys
    except Exception:
        _env_keys = lambda b: [(os.environ.get(b) or "").strip()]  # noqa: E731
    for groq_key in _env_keys("GROQ_API_KEY")[:3]:
        if not groq_key:
            continue
        try:
            txt = _transcribe_groq(audio_bytes, ext, groq_key)
            if txt:
                return txt, "groq-whisper"
        except Exception as exc:
            _log.warning("تفريغ الصوت (groq): %s", type(exc).__name__)
    for gem_key in _env_keys("GEMINI_API_KEY")[:3]:
        if not gem_key:
            continue
        try:
            txt = _transcribe_gemini(audio_bytes, ext, gem_key)
            if txt:
                return txt, "gemini-stt"
        except Exception as exc:
            _log.warning("تفريغ الصوت (gemini): %s", type(exc).__name__)
    return "", "none"


def send_telegram_reply(token: str, chat_id: str, text: str, reply_markup: dict | None = None) -> bool:
    if not token or not chat_id or not text:
        return False
    from zimil.core.privacy_shield import strip_telegram_markdown
    clean = strip_telegram_markdown(text)[:3800]
    payload: dict[str, Any] = {"chat_id": chat_id, "text": clean}
    if isinstance(reply_markup, dict) and reply_markup.get("inline_keyboard"):
        # e.g. a WebApp button that opens the ZiMiL page (camera+mic) inside Telegram.
        payload["reply_markup"] = reply_markup
    res = _tg_api_json(token, "sendMessage", payload, timeout=8)
    return bool(res.get("ok"))


def send_telegram_voice_bytes(
    token: str, chat_id: str, audio_bytes: bytes, filename: str = "reply.mp3", mime_type: str = "audio/mpeg"
) -> bool:
    """Send optional Arabic TTS reply as Telegram audio/voice message."""
    if not token or not chat_id or not audio_bytes:
        return False
    boundary = "----ZimilVoice" + uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8") + audio_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendAudio",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return bool(json.loads(resp.read().decode("utf-8")).get("ok"))
    except Exception:
        return False


def extract_telegram_input(msg_obj: dict[str, Any], bot_token: str) -> dict[str, Any]:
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
        audio_b64 = ""
        try:
            audio_bytes, ext = _download_voice_bytes(bot_token, str(voice["file_id"]))
            if len(audio_bytes) <= 1_500_000:
                # Kept (bounded) so the server can passively learn the owner's
                # voiceprint from real conversation — never persisted on devices.
                audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                tf.write(audio_bytes)
                tmp_path = Path(tf.name)
            transcript, stt = transcribe_voice_note(tmp_path.read_bytes(), ext=ext, allow_cloud=True)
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
                "error_reply": "وصلتني رسالتك الصوتية لكن مفيش مفتاح تفريغ صوت متاح حالياً (GROQ_API_KEY أو GEMINI_API_KEY).",
            }
        return {"ok": True, "chat_id": chat_id, "text": transcript[:600], "input_type": "voice", "stt": stt, "audio_b64": audio_b64}
    return {"ok": False, "ignored": True}
