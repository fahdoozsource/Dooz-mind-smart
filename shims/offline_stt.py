"""Compat shim — canonical location: zimil.voice.offline_stt (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import offline_stt` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.voice.offline_stt`.
"""
import sys as _sys

from zimil.voice.offline_stt import *  # noqa: F401,F403
from zimil.voice.offline_stt import annotations, json, os, shutil, subprocess, tempfile, wave, Path, Any, _CACHE, _disabled, vosk_model_dir, _vosk_importable, ffmpeg_path, offline_status, _load_model, _to_wav16k, offline_transcribe  # noqa: F401
from zimil.voice import offline_stt as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
