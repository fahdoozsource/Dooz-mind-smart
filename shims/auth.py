"""Compat shim — canonical location: zimil.ops.auth (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import auth` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.ops.auth`.
"""
import sys as _sys

from zimil.ops.auth import *  # noqa: F401,F403
from zimil.ops.auth import annotations, base64, contextlib, hashlib, hmac, json, re, secrets, sqlite3, threading, time, Path, Any, config, _AUTH_LOCK, _USERNAME_RE, _PBKDF2_ROUNDS, SESSION_TTL_SECONDS, OWNER_SESSION_TTL_SECONDS, USER_INACTIVITY_TTL_SECONDS, EMAIL_CODE_TTL_SECONDS, EMAIL_CODE_MAX_ATTEMPTS, EMAIL_CODE_COOLDOWN_SECONDS, ASSISTANT_NAMES, GUEST_SCOPES, _EMAIL_RE, SESSION_COOKIE_NAME, LOGIN_LOCKOUT_MAX_FAILURES, LOGIN_LOCKOUT_WINDOW_SECONDS, _login_failures, _login_failures_lock, _prune_failures, is_login_locked, record_login_failure, record_login_success, hash_password, verify_password, _hash_token, _hash_matches, _connect, AuthStore  # noqa: F401
from zimil.ops import auth as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
