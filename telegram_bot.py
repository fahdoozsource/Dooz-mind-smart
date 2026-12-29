"""Compat shim — canonical location: zimil.web.telegram_bot (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import telegram_bot` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.web.telegram_bot`.
"""
import sys as _sys

from zimil.web.telegram_bot import *  # noqa: F401,F403
from zimil.web.telegram_bot import annotations, base64, contextlib, json, logging, mimetypes, os, sqlite3, tempfile, urllib, uuid, Path, Any, MAX_VOICE_BYTES, BOT_COMMANDS, _tg_api_json, _prefs_conn, get_chat_prefs, set_chat_pref, handle_bot_command, _download_voice_bytes, _transcribe_groq, _transcribe_gemini, convert_audio_to_wav16, transcribe_voice_note, send_telegram_reply, send_telegram_voice_bytes, extract_telegram_input  # noqa: F401
from zimil.web import telegram_bot as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
