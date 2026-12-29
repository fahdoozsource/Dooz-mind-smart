"""Compat shim — canonical location: zimil.voice.voice_guard (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import voice_guard` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.voice.voice_guard`.
"""
import sys as _sys

from zimil.voice.voice_guard import *  # noqa: F401,F403
from zimil.voice.voice_guard import annotations, contextlib, io, json, math, sqlite3, struct, threading, time, wave, Path, Any, _VOICE_LOCK, VALID_MOODS, MOOD_LABELS_AR, _connect, _norm_vec, _cosine, extract_wav_features, sanitize_features, classify_voice_state, compare_features, VoiceProfileStore  # noqa: F401
from zimil.voice import voice_guard as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
