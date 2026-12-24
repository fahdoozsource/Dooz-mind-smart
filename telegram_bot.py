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
    {"command": "arena", "description": "عرض رتب الوكلاء والميدان (للمالك فقط)"},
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
    """Handle Telegram slash commands cleanly. Returns dict(reply, command) or None for normal chat."""
    s = str(text or "").strip()
    if not s.startswith("/"):
        return None
    parts = s.split(None, 1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/start":
        return {
            "command": "start",
            "reply": (
                "أهلاً بيك في ZiMiL (زميل)!\n"
                "ابعتلي أي سؤال بنص أو بفويس نوت بالعربي (حتى 4MB) وهساعدك فوراً.\n"
                "جرّب /help لمعرفة كل الأوامر السريعة."
            ),
        }
    if cmd == "/help":
        return {
            "command": "help",
            "reply": (
                "أوامر زميل السريعة:\n"
                "• اكتب أو ابعت فويس نوت: رد مباشر بالعربي.\n"
                "• /plan <كلامك>: يحوّل الكلام العشوائي لخطة عمل مرقمة بالأولوية.\n"
                "• /voice: يشغّل أو يقفل الرد الصوتي الاختياري.\n"
                "• /reset: يبدأ محادثة جديدة من الصفر.\n"
                "• /remind العنوان | 2027-01-15: يضيف تذكير متزامن للمالك."
            ),
        }
    if cmd == "/voice":
        cur = get_chat_prefs(db_path, chat_id)
        nxt = not cur["voice_reply"]
        set_chat_pref(db_path, chat_id, voice_reply=nxt)
        return {
            "command": "voice",
            "reply": "🔊 تمام، فعّلت الرد الصوتي الاختياري (لما يكون محرك الصوت متاح)." if nxt else "🔇 تمام، رجعت للرد النصي فقط.",
        }
    if cmd == "/reset":
        set_chat_pref(db_path, chat_id, reset=True)
        from greeting_engine import pick_opener
        return {"command": "reset", "reply": pick_opener(chat_id, language="ar", is_first_ever=False)}
    if cmd == "/arena":
        owner_chat = (os.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
        if not owner_chat or str(chat_id) != owner_chat:
            return {"command": "arena", "reply": "لوحة الميدان والرتب متاحة لحساب المالك فقط."}
        from agent_arena import get_arena_board
        data = get_arena_board(db_path)
        lines = ["🏆 ميدان ZiMiL — رتب الوكلاء:"]
        for b in data["board"][:14]:
            flag = " [مراقبة]" if b["probation"] else ""
            lines.append(f"{b['rank_icon']} {b['name']}: {b['points']} نقطة ({b['rank']}){flag}")
        pend = [q for q in data["tool_requests"] if q["status"] == "pending"]
        if pend:
            lines.append(f"\n🧰 طلبات أدوات منتظرة موافقتك: {len(pend)}")
        return {"command": "arena", "reply": "\n".join(lines)[:3500]}
    if cmd == "/plan":
        if not arg:
            return {"command": "plan", "reply": "اكتب كلامك بعد الأمر، مثال: /plan لازم أراجع العميل بكرة وأبعت العرض"}
        from knowledge_tools import voice_to_action_plan
        try:
            plan = voice_to_action_plan(arg)
            lines = ["✅ خطة العمل السريعة:"]
            lines.extend(f"- [{t['priority']}] {t['task']}" for t in plan["tasks"])
            if plan["dates"]:
                lines.append("📅 المواعيد المذكورة: " + "، ".join(plan["dates"]))
            if plan["missing_questions"]:
                lines.append("❓ نواقص: " + " ".join(plan["missing_questions"]))
            return {"command": "plan", "reply": "\n".join(lines)[:3500]}
        except ValueError as exc:
            return {"command": "plan", "reply": str(exc)}
    if cmd == "/remind":
        owner_chat = (os.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
        if not owner_chat or str(chat_id) != owner_chat:
            return {"command": "remind", "reply": "أمر التذكيرات الخاصة متاح لحساب المالك فقط لحماية خصوصيتك."}
        if "|" not in arg:
            return {"command": "remind", "reply": "استخدم الصيغة: /remind تجديد النت | 2027-01-15"}
        title, date_str = [x.strip() for x in arg.split("|", 1)]
        from sync_reminders import create_reminder
        try:
            it = create_reminder(db_path, user_id, title=title, due_date=date_str, source_channel="telegram")
            return {"command": "remind", "reply": f"🔔 اتحفظ وتزامن على كل القنوات: {it['title']} — {it['due_date']} (v{it['version']})"}
        except ValueError as exc:
            return {"command": "remind", "reply": str(exc)}
    return None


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


def transcribe_voice_note(audio_bytes: bytes, ext: str = ".ogg") -> tuple[str, str]:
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
    from privacy_shield import strip_telegram_markdown
    clean = strip_telegram_markdown(text)[:3800]
    res = _tg_api_json(token, "sendMessage", {"chat_id": chat_id, "text": clean}, timeout=8)
    return bool(res.get("ok"))


def send_telegram_voice_bytes(token: str, chat_id: str, audio_bytes: bytes, filename: str = "reply.mp3") -> bool:
    """Send optional Arabic TTS reply as Telegram audio/voice message."""
    if not token or not chat_id or not audio_bytes:
        return False
    boundary = "----ZimilVoice" + uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"{filename}\"\r\n"
            f"Content-Type: audio/mpeg\r\n\r\n"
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
                "error_reply": "وصلتني رسالتك الصوتية لكن مفيش مفتاح تفريغ صوت متاح حالياً (GROQ_API_KEY أو GEMINI_API_KEY).",
            }
        return {"ok": True, "chat_id": chat_id, "text": transcript[:600], "input_type": "voice", "stt": stt}
    return {"ok": False, "ignored": True}
