"""Compat shim — canonical location: zimil.voice.owner_biometrics (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import owner_biometrics` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.voice.owner_biometrics`.
"""
import sys as _sys

from zimil.voice.owner_biometrics import *  # noqa: F401,F403
from zimil.voice.owner_biometrics import annotations, contextlib, hashlib, json, math, secrets, sqlite3, threading, time, Path, Any, _BIO_LOCK, FACE_THRESHOLD, FRAME_MIN_SCORE, FACE_EMBEDDING_THRESHOLD, MOTION_MIN, CHALLENGE_TTL_SECONDS, MAX_FAILURES, EMAIL_CODE_TTL_SECONDS, EMAIL_CODE_COOLDOWN_SECONDS, VALID_ACTIONS, _connect, _hash_token, sanitize_frame_full, sanitize_frame, _sanitize_pixels, _cosine, _regional_score, frame_motion, FaceProfileStore  # noqa: F401
from zimil.voice import owner_biometrics as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
