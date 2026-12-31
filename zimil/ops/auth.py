"""Owner vs User authentication backed by SQLite with PBKDF2 password hashing."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core import config

_AUTH_LOCK = threading.RLock()
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
_PBKDF2_ROUNDS = 200_000
SESSION_TTL_SECONDS = 30 * 86400  # 30 days
OWNER_SESSION_TTL_SECONDS = 6 * 3600  # record 25: owner power sessions are short-lived
# Record 17 (the owner): a registered USER account inactive for a full year is wiped
# (account + chats + profile) — reinstalling later starts completely fresh.
USER_INACTIVITY_TTL_SECONDS = 365 * 86400
# Record 18 (the owner): self-service email accounts — a user registers himself
# with email + password, proves ownership with a 6-digit email code, and can
# reset a forgotten password by the same channel. Codes are hashed, live
# 10 minutes, allow 3 tries, and resend at most once a minute.
EMAIL_CODE_TTL_SECONDS = 600
EMAIL_CODE_MAX_ATTEMPTS = 3
EMAIL_CODE_COOLDOWN_SECONDS = 60
# Batch 4 (record 22 + the owner's spelling confirmation 26-12-2026): per-account
# assistant display name. Default «زميل»; the account owner may pick «ZiMiL»
# once (stored in auth_users.assistant_name, NULL until chosen).
ASSISTANT_NAMES = ("ZiMiL", "ZiMiLK DoOoZ")  # the owner: base name ZiMiL; second choice ZiMiLK DoOoZ
GUEST_SCOPES = ("chat", "voice", "memory", "tools", "pages")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_COOKIE_NAME = "dooz_session"

# --- Temporary login lockout (brute-force protection, in-memory, auto-cleaning) ---
LOGIN_LOCKOUT_MAX_FAILURES = 5
LOGIN_LOCKOUT_WINDOW_SECONDS = 300.0  # 5 minutes
_login_failures: dict[str, list[float]] = {}
_login_failures_lock = threading.Lock()


def _prune_failures(key: str, now: float) -> list[float]:
    """Return live failure timestamps for key (older than the window are dropped)."""
    stamps = [t for t in _login_failures.get(key, []) if now - t < LOGIN_LOCKOUT_WINDOW_SECONDS]
    if stamps:
        _login_failures[key] = stamps
    else:
        _login_failures.pop(key, None)
    return stamps


def is_login_locked(key: str) -> bool:
    """True when `key` reached LOGIN_LOCKOUT_MAX_FAILURES inside the window."""
    with _login_failures_lock:
        return len(_prune_failures(key, time.time())) >= LOGIN_LOCKOUT_MAX_FAILURES


def record_login_failure(key: str) -> None:
    """Count one failed attempt for `key` (username or ip:...)."""
    now = time.time()
    with _login_failures_lock:
        stamps = _prune_failures(key, now)
        stamps.append(now)
        _login_failures[key] = stamps


def record_login_success(key: str) -> None:
    """Clear the failure counter after a successful login."""
    with _login_failures_lock:
        _login_failures.pop(key, None)


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    raw = (password or "").encode("utf-8")
    if len(password or "") < 6:
        raise ValueError("كلمة المرور يجب أن تكون 6 أحرف على الأقل.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw, salt, _PBKDF2_ROUNDS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2 hash using constant-time comparison."""
    try:
        scheme, rounds_s, salt_b64, dk_b64 = (stored_hash or "").split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        rounds = int(rounds_s)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
    except Exception as exc:
        import logging
        logging.getLogger(__name__).debug("verify_password: malformed stored hash (%s)", type(exc).__name__)
        return False
    actual = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, rounds)
    return hmac.compare_digest(actual, expected)


def _normalize_passphrase(phrase: str) -> str:
    """Record 36: the recognition phrase is normalized (NFC + strip) BOTH
    when set and when verified. Previously setting stripped whitespace but
    verifying did not, so a trailing space from a phone keyboard locked the
    owner out forever with "كلمة التعرف غير صحيحة"."""
    import unicodedata

    return unicodedata.normalize("NFC", str(phrase or "")).strip()


def _hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _hash_matches(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a or ""), str(b or ""))


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


class AuthStore:
    """Manages owner/user accounts and server-side hashed session tokens."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or config.DB_PATH
        self._init_db()

    def _init_db(self) -> None:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_users (
                        id TEXT PRIMARY KEY,
                        username TEXT UNIQUE NOT NULL,
                        display_name TEXT NOT NULL DEFAULT '',
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('owner', 'user')),
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES auth_users(id) ON DELETE CASCADE
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_exp ON auth_sessions(expires_at)")
                # Record 17 migrations: per-user email (restore identity across
                # devices) + last activity (1-year inactivity purge). Additive only.
                cols = {r[1] for r in conn.execute("PRAGMA table_info(auth_users)").fetchall()}
                if "email" not in cols:
                    conn.execute("ALTER TABLE auth_users ADD COLUMN email TEXT NOT NULL DEFAULT ''")
                if "last_seen_at" not in cols:
                    conn.execute("ALTER TABLE auth_users ADD COLUMN last_seen_at REAL NOT NULL DEFAULT 0")
                    conn.execute("UPDATE auth_users SET last_seen_at = created_at WHERE last_seen_at = 0")
                if "email_verified" not in cols:
                    conn.execute("ALTER TABLE auth_users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
                    conn.execute("UPDATE auth_users SET email_verified = 1 WHERE email != ''")
                if "assistant_name" not in cols:
                    # Batch 4: per-account assistant display name (NULL = not
                    # chosen yet; «زميل» is shown until the one-time choice).
                    conn.execute("ALTER TABLE auth_users ADD COLUMN assistant_name TEXT")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_users_email ON auth_users(email)")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_email_codes (
                        email TEXT NOT NULL,
                        purpose TEXT NOT NULL,
                        code_hash TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        attempts INTEGER NOT NULL DEFAULT 0,
                        last_sent_at REAL NOT NULL,
                        PRIMARY KEY(email, purpose)
                    )
                    """
                )
                # Persistent brute-force state (record 24): login lockouts and
                # biometric cooldowns survive server restarts — in-memory
                # counters reset on every restart, which attackers could force.
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_login_failures (
                        key TEXT PRIMARY KEY,
                        stamps TEXT NOT NULL DEFAULT '[]'
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_bio_cooldowns (
                        key TEXT PRIMARY KEY,
                        until_ts REAL NOT NULL DEFAULT 0
                    )
                    """
                )
                conn.commit()

    def has_owner(self) -> bool:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT 1 FROM auth_users WHERE role = 'owner' LIMIT 1").fetchone()
                return row is not None

    def _normalize_username(self, username: str) -> str:
        clean = (username or "").strip().lower()
        if not _USERNAME_RE.match(clean):
            raise ValueError("اسم المستخدم يجب أن يكون 3 إلى 32 حرفاً إنجليزياً أو رقماً (بدون مسافات).")
        return clean

    def setup_owner(self, username: str, password: str, display_name: str = "") -> dict[str, Any]:
        """Create the single owner account (only allowed when no owner exists yet)."""
        uname = self._normalize_username(username)
        disp = (display_name or uname).strip()[:60]
        pw_hash = hash_password(password)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                existing = conn.execute("SELECT 1 FROM auth_users WHERE role = 'owner' LIMIT 1").fetchone()
                if existing:
                    raise PermissionError("حساب المالك موجود بالفعل.")
                uid = f"u_{secrets.token_hex(8)}"
                now = time.time()
                conn.execute(
                    "INSERT INTO auth_users(id, username, display_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, 'owner', ?)",
                    (uid, uname, disp, pw_hash, now),
                )
                conn.commit()
        return {"id": uid, "username": uname, "display_name": disp, "role": "owner", "created_at": now}

    def _normalize_email(self, email: str) -> str:
        addr = (email or "").strip().lower()
        if addr and not _EMAIL_RE.match(addr):
            raise ValueError("صيغة الإيميل غير صحيحة.")
        return addr

    def create_user(self, username: str, password: str, display_name: str = "", role: str = "user", email: str = "") -> dict[str, Any]:
        """Create a regular user account (owner privilege required at handler layer)."""
        if role not in ("user",):
            raise ValueError("يمكن إضافة حسابات مستخدمين عاديين فقط (حساب المالك واحد).")
        uname = self._normalize_username(username)
        addr = self._normalize_email(email)
        disp = (display_name or uname).strip()[:60]
        pw_hash = hash_password(password)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                if conn.execute("SELECT 1 FROM auth_users WHERE username = ?", (uname,)).fetchone():
                    raise ValueError("اسم المستخدم مستخدم بالفعل.")
                if addr and conn.execute("SELECT 1 FROM auth_users WHERE email = ? AND email != ''", (addr,)).fetchone():
                    raise ValueError("الإيميل ده مسجل في حساب تاني بالفعل.")
                uid = f"u_{secrets.token_hex(8)}"
                now = time.time()
                conn.execute(
                    "INSERT INTO auth_users(id, username, display_name, password_hash, role, email, email_verified, last_seen_at, created_at) VALUES (?, ?, ?, ?, 'user', ?, 1, ?, ?)",
                    (uid, uname, disp, pw_hash, addr, now, now),
                )
                conn.commit()
        return {"id": uid, "username": uname, "display_name": disp, "role": "user", "email": addr, "email_verified": True, "created_at": now}

    def list_users(self) -> list[dict[str, Any]]:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id, username, display_name, role, email, email_verified, last_seen_at, created_at FROM auth_users ORDER BY (role = 'owner') DESC, created_at ASC"
                ).fetchall()
        return [dict(r) for r in rows]

    def delete_user(self, user_id: str) -> bool:
        """Delete a regular user account (owner account cannot be deleted here)."""
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))
                cur = conn.execute("DELETE FROM auth_users WHERE id = ? AND role != 'owner'", (user_id,))
                conn.commit()
                return cur.rowcount > 0

    def update_owner(
        self,
        owner_id: str,
        current_password: str,
        new_username: str = "",
        new_password: str = "",
        new_display_name: str = "",
    ) -> dict[str, Any]:
        """Update the owner account credentials after verifying the current password."""
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, username, display_name, password_hash, role, created_at FROM auth_users WHERE id = ? AND role = 'owner'",
                    (owner_id,),
                ).fetchone()
                if not row:
                    raise PermissionError("حساب المالك غير موجود.")
                if not verify_password(current_password, row["password_hash"]):
                    raise PermissionError("كلمة المرور الحالية غير صحيحة.")
                uname = row["username"]
                if (new_username or "").strip():
                    uname = self._normalize_username(new_username)
                    clash = conn.execute(
                        "SELECT 1 FROM auth_users WHERE username = ? AND id != ?",
                        (uname, owner_id),
                    ).fetchone()
                    if clash:
                        raise ValueError("اسم المستخدم هذا مستخدم لحساب آخر بالفعل.")
                pw_hash = row["password_hash"]
                if new_password:
                    pw_hash = hash_password(new_password)
                disp = row["display_name"]
                if (new_display_name or "").strip():
                    disp = new_display_name.strip()[:60]
                elif (new_username or "").strip() and row["display_name"] == row["username"]:
                    disp = uname
                conn.execute(
                    "UPDATE auth_users SET username = ?, display_name = ?, password_hash = ? WHERE id = ?",
                    (uname, disp, pw_hash, owner_id),
                )
                # Revoke old sessions after credential change (caller issues a fresh session).
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (owner_id,))
                conn.commit()
                return {
                    "id": row["id"],
                    "username": uname,
                    "display_name": disp,
                    "role": "owner",
                    "created_at": row["created_at"],
                }

    def authenticate(self, username: str, password: str) -> tuple[str, dict[str, Any]] | None:
        """Verify credentials and issue a new opaque session token (only hash stored).

        Record 17: the login name may be the username OR the account email
        (regular users only — the owner keeps username/passphrase login), so a
        user who changed phones just types his email and his server-side data
        (chats/profile) is restored on the new device.
        """
        uname = (username or "").strip().lower()
        if not uname or not password:
            return None
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, username, display_name, password_hash, role, email, email_verified, last_seen_at, created_at FROM auth_users "
                    "WHERE username = ? OR (email = ? AND email != '' AND role = 'user')",
                    (uname, uname),
                ).fetchone()
                if not row or not verify_password(password, row["password_hash"]):
                    return None
                # Record 31: an email account stays locked until its inbox
                # code is verified — no silent unconfirmed logins, ever.
                if row["role"] == "user" and (row["email"] or "") and not row["email_verified"]:
                    raise ValueError("EMAIL_UNVERIFIED")
                now = time.time()
                # One-year inactivity: the account (and, via the startup sweep,
                # its chats/profile) is wiped — reinstalling starts fresh.
                if (
                    row["role"] == "user"
                    and float(row["last_seen_at"] or 0) > 0
                    and float(row["last_seen_at"]) < now - USER_INACTIVITY_TTL_SECONDS
                ):
                    conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (row["id"],))
                    conn.execute("DELETE FROM auth_users WHERE id = ?", (row["id"],))
                    conn.commit()
                    return None
                token = secrets.token_urlsafe(32)
                conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now,))
                _ttl = OWNER_SESSION_TTL_SECONDS if row["role"] == "owner" else SESSION_TTL_SECONDS
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (_hash_token(token), row["id"], now, now + _ttl),
                )
                conn.execute("UPDATE auth_users SET last_seen_at = ? WHERE id = ?", (now, row["id"]))
                conn.commit()
        user = {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "email": row["email"] or "",
            "email_verified": bool(row["email_verified"]),
            "created_at": row["created_at"],
        }
        return token, user

    # ── Record 18: self-service email accounts (register / verify / reset) ──
    def create_self_user(self, email: str, password: str) -> dict[str, Any]:
        """Register a regular account from the email itself (the owner: «المستخدم
        نفسه يكتب إيميله» — the owner does not create accounts one by one).
        The email becomes the username; the account starts unverified until
        the emailed code is confirmed. If SMTP is not configured, the account
        remains pending and login is rejected until email verification succeeds.
        """
        addr = self._normalize_email(email)
        if not addr:
            raise ValueError("اكتب إيميلك الأول.")
        pw_hash = hash_password(password)
        disp = addr.split("@", 1)[0][:60] or addr[:60]
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                if conn.execute("SELECT 1 FROM auth_users WHERE email = ?", (addr,)).fetchone():
                    raise ValueError("الإيميل ده مسجل بالفعل — جرّب تسجيل الدخول.")
                if conn.execute("SELECT 1 FROM auth_users WHERE username = ?", (addr,)).fetchone():
                    raise ValueError("الإيميل ده مسجل بالفعل — جرّب تسجيل الدخول.")
                conn.execute("DELETE FROM auth_email_codes WHERE email = ?", (addr,))
                uid = f"u_{secrets.token_hex(8)}"
                now = time.time()
                conn.execute(
                    "INSERT INTO auth_users(id, username, display_name, password_hash, role, email, email_verified, last_seen_at, created_at) VALUES (?, ?, ?, ?, 'user', ?, 0, ?, ?)",
                    (uid, addr, disp, pw_hash, addr, now, now),
                )
                conn.commit()
        return {"id": uid, "username": addr, "display_name": disp, "role": "user", "email": addr, "email_verified": False, "created_at": now}

    def assistant_name(self, user_id: str) -> str:
        """Assistant display name for this account («زميل» shown until the
        owner picks once — batch 4). Never raises: unknown/garbage falls
        back to the default so status payloads stay safe."""
        uid = str(user_id or "")
        if not uid:
            return ASSISTANT_NAMES[0]
        try:
            with _AUTH_LOCK:
                with contextlib.closing(_connect(self.db_path)) as conn:
                    row = conn.execute(
                        "SELECT assistant_name FROM auth_users WHERE id = ?", (uid,)
                    ).fetchone()
        except Exception:
            return ASSISTANT_NAMES[0]
        name = str(row["assistant_name"] or "") if row else ""
        return name if name in ASSISTANT_NAMES else ASSISTANT_NAMES[0]

    def set_assistant_name(self, user_id: str, name: str) -> str:
        """Store the per-account assistant-name choice (the owner record 25).

        Rule: the base name («ZiMiL») is a soft choice — it may later be
        upgraded, exactly once, to the second name («ZiMiLK DoOoZ»). The
        second name is FINAL: once chosen it can never be changed (only a
        deleted-and-recreated account can pick again).
        """
        chosen = str(name or "").strip()
        if chosen not in ASSISTANT_NAMES:
            raise ValueError(
                f"اسم المساعد لازم يكون «{ASSISTANT_NAMES[0]}» أو «{ASSISTANT_NAMES[1]}»."
            )
        base, final = ASSISTANT_NAMES[0], ASSISTANT_NAMES[1]
        uid = str(user_id or "")
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT assistant_name FROM auth_users WHERE id = ?", (uid,)
                ).fetchone()
                if not row:
                    raise ValueError("الحساب مش موجود.")
                current = str(row["assistant_name"] or "")
                if current == final:
                    raise ValueError("«ZiMiLK DoOoZ» اسم نهائي لهذا الحساب — ما يتغيرش أبداً.")
                if current == base and chosen == base:
                    return base  # re-picking the base name is a harmless no-op
                if current == base and chosen != final:
                    raise ValueError("اسم المساعد اتحدد من قبل لهذا الحساب.")
                conn.execute("UPDATE auth_users SET assistant_name = ? WHERE id = ?", (chosen, uid))
                conn.commit()
        return chosen

    # --- Persistent login lockout + biometric cooldown (record 24) ---
    # Same semantics as the module-level in-memory helpers, but stored in
    # SQLite so a server restart cannot reset an attacker's counters.

    def _lockout_stamps(self, conn: Any, key: str, now: float) -> list[float]:
        row = conn.execute(
            "SELECT stamps FROM auth_login_failures WHERE key = ?", (key,)
        ).fetchone()
        stamps: list[float] = []
        if row:
            try:
                raw = json.loads(str(row["stamps"] or "[]"))
                if isinstance(raw, list):
                    stamps = [float(t) for t in raw if now - float(t) < LOGIN_LOCKOUT_WINDOW_SECONDS]
            except Exception:
                stamps = []
        if stamps:
            conn.execute(
                "INSERT OR REPLACE INTO auth_login_failures(key, stamps) VALUES(?, ?)",
                (key, json.dumps(stamps)),
            )
        elif row:
            conn.execute("DELETE FROM auth_login_failures WHERE key = ?", (key,))
        conn.commit()
        return stamps

    def login_locked(self, key: str, max_failures: int = LOGIN_LOCKOUT_MAX_FAILURES) -> bool:
        k = str(key or "")
        if not k:
            return False
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                return len(self._lockout_stamps(conn, k, time.time())) >= int(max_failures)

    def record_login_failure(self, key: str) -> None:
        k = str(key or "")
        if not k:
            return
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                now = time.time()
                stamps = self._lockout_stamps(conn, k, now)
                stamps.append(now)
                conn.execute(
                    "INSERT OR REPLACE INTO auth_login_failures(key, stamps) VALUES(?, ?)",
                    (k, json.dumps(stamps)),
                )
                conn.commit()

    def record_login_success(self, key: str) -> None:
        k = str(key or "")
        if not k:
            return
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM auth_login_failures WHERE key = ?", (k,))
                conn.commit()

    def bio_cooldown_until(self, key: str) -> float:
        k = str(key or "")
        if not k:
            return 0.0
        try:
            with _AUTH_LOCK:
                with contextlib.closing(_connect(self.db_path)) as conn:
                    row = conn.execute(
                        "SELECT until_ts FROM auth_bio_cooldowns WHERE key = ?", (k,)
                    ).fetchone()
            return float(row["until_ts"]) if row else 0.0
        except Exception:
            return 0.0

    def set_bio_cooldown(self, key: str, seconds: float = 60.0) -> float:
        k = str(key or "")
        if not k:
            return 0.0
        until = time.time() + max(0.0, float(seconds))
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO auth_bio_cooldowns(key, until_ts) VALUES(?, ?)",
                    (k, until),
                )
                conn.commit()
        return until

    def user_by_email(self, email: str) -> dict[str, Any] | None:
        addr = (email or "").strip().lower()
        if not addr:
            return None
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                        "SELECT id, username, display_name, role, email, email_verified, last_seen_at, created_at, assistant_name FROM auth_users WHERE email = ?",
                    (addr,),
                ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _email_code_hash(addr: str, purpose: str, code: str) -> str:
        """Store a salted, deliberately expensive hash for a six-digit code."""
        salt = secrets.token_bytes(16)
        payload = f"{addr}:{purpose}:{code}".encode("utf-8")
        digest = hashlib.pbkdf2_hmac("sha256", payload, salt, _PBKDF2_ROUNDS)
        salt_b64 = base64.b64encode(salt).decode("ascii")
        digest_b64 = base64.b64encode(digest).decode("ascii")
        return f"pbkdf2_email_sha256${_PBKDF2_ROUNDS}${salt_b64}${digest_b64}"

    @staticmethod
    def _email_code_matches(addr: str, purpose: str, code: str, stored_hash: str) -> bool:
        """Verify current PBKDF2 codes and accept unexpired legacy SHA-256 rows once."""
        try:
            scheme, rounds_s, salt_b64, digest_b64 = str(stored_hash or "").split("$", 3)
            if scheme == "pbkdf2_email_sha256":
                rounds = int(rounds_s)
                if rounds != _PBKDF2_ROUNDS:
                    return False
                salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
                expected = base64.b64decode(digest_b64.encode("ascii"), validate=True)
                if len(salt) != 16 or len(expected) != 32:
                    return False
                payload = f"{addr}:{purpose}:{code}".encode("utf-8")
                actual = hashlib.pbkdf2_hmac("sha256", payload, salt, rounds)
                return hmac.compare_digest(actual, expected)
        except Exception:
            pass
        # Backward compatibility for a code issued just before an upgrade.
        legacy = hashlib.sha256(f"{addr}:{purpose}:{code}".encode("utf-8")).hexdigest()
        return _hash_matches(legacy, stored_hash)

    def issue_email_code(self, email: str, purpose: str) -> str:
        """Generate a fresh 6-digit code (purpose: register/reset). The caller
        is responsible for DELIVERING it (SMTP) — it is never returned to a
        client. Raises ValueError during the 60s resend cooldown."""
        if purpose not in ("register", "reset"):
            raise ValueError("purpose غير معروف")
        addr = self._normalize_email(email)
        if not addr:
            raise ValueError("اكتب إيميلك الأول.")
        code = f"{secrets.randbelow(1000000):06d}"
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                prev = conn.execute(
                    "SELECT last_sent_at FROM auth_email_codes WHERE email = ? AND purpose = ?",
                    (addr, purpose),
                ).fetchone()
                if prev and now - float(prev["last_sent_at"]) < EMAIL_CODE_COOLDOWN_SECONDS:
                    wait = int(EMAIL_CODE_COOLDOWN_SECONDS - (now - float(prev["last_sent_at"])))
                    raise ValueError(f"استنى {wait} ثانية قبل طلب كود جديد.")
                conn.execute(
                    "INSERT OR REPLACE INTO auth_email_codes(email, purpose, code_hash, expires_at, attempts, last_sent_at) VALUES (?, ?, ?, ?, 0, ?)",
                    (addr, purpose, self._email_code_hash(addr, purpose, code), now + EMAIL_CODE_TTL_SECONDS, now),
                )
                conn.commit()
        return code

    def verify_email_code(self, email: str, code: str, purpose: str) -> bool:
        """Single-use code check: 3 wrong tries or 10 minutes kill the code."""
        addr = (email or "").strip().lower()
        clean = (code or "").strip()
        if not addr or len(clean) != 6:
            return False
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT code_hash, expires_at, attempts FROM auth_email_codes WHERE email = ? AND purpose = ?",
                    (addr, purpose),
                ).fetchone()
                if not row:
                    return False
                if float(row["expires_at"]) < now or int(row["attempts"]) >= EMAIL_CODE_MAX_ATTEMPTS:
                    conn.execute("DELETE FROM auth_email_codes WHERE email = ? AND purpose = ?", (addr, purpose))
                    conn.commit()
                    return False
                if self._email_code_matches(addr, purpose, clean, row["code_hash"]):
                    conn.execute("DELETE FROM auth_email_codes WHERE email = ? AND purpose = ?", (addr, purpose))
                    conn.commit()
                    return True
                conn.execute(
                    "UPDATE auth_email_codes SET attempts = attempts + 1 WHERE email = ? AND purpose = ?",
                    (addr, purpose),
                )
                conn.commit()
        return False

    def confirm_user_email(self, email: str) -> dict[str, Any] | None:
        addr = (email or "").strip().lower()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("UPDATE auth_users SET email_verified = 1 WHERE email = ?", (addr,))
                conn.commit()
        return self.user_by_email(addr)

    def reset_user_password_by_code(self, email: str, code: str, new_password: str) -> bool:
        """Password reset proven by the emailed code (also marks the email
        verified — receiving the code proves ownership of the inbox)."""
        addr = (email or "").strip().lower()
        pw_hash = hash_password(new_password)  # validates length BEFORE consuming the code
        if not self.verify_email_code(addr, code, "reset"):
            return False
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE auth_users SET password_hash = ?, email_verified = 1 WHERE email = ?",
                    (pw_hash, addr),
                )
                if cur.rowcount > 0:
                    # A password reset is a credential-recovery boundary:
                    # revoke every existing session for this account atomically.
                    conn.execute(
                        "DELETE FROM auth_sessions WHERE user_id = (SELECT id FROM auth_users WHERE email = ?)",
                        (addr,),
                    )
                conn.commit()
                return cur.rowcount > 0

    def create_session_for_user(self, user_id: str, ttl_seconds: float = SESSION_TTL_SECONDS) -> str:
        """Issue a fresh session token for an already-created user."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (_hash_token(token), user_id, now, now + float(ttl_seconds)),
                )
                conn.commit()
        return token

    def get_session_user(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        th = _hash_token(token)
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    """
                    SELECT u.id, u.username, u.display_name, u.role, u.email, u.last_seen_at, u.created_at, s.expires_at
                    FROM auth_sessions s
                    JOIN auth_users u ON u.id = s.user_id
                    WHERE s.token_hash = ?
                    """,
                    (th,),
                ).fetchone()
                if not row:
                    return None
                if float(row["expires_at"]) < now:
                    conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (th,))
                    conn.commit()
                    return None
                # Throttled activity touch (feeds the 1-year inactivity purge).
                if float(row["last_seen_at"] or 0) < now - 3600:
                    conn.execute("UPDATE auth_users SET last_seen_at = ? WHERE id = ?", (now, row["id"]))
                    conn.commit()
        return {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "created_at": row["created_at"],
        }

    def revoke_session(self, token: str) -> None:
        if not token:
            return
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_hash_token(token),))
                conn.commit()

    def set_user_email_checked(self, user_id: str, current_password: str, email: str) -> dict[str, Any]:
        """Record 17: a regular user attaches/updates his account email after
        verifying his current password — this email becomes his cross-device
        restore identity (login by email on a new phone brings his data back).
        """
        addr = self._normalize_email(email)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, password_hash, role FROM auth_users WHERE id = ? AND role = 'user'",
                    (user_id,),
                ).fetchone()
                if not row:
                    raise PermissionError("حساب المستخدم غير موجود.")
                if not verify_password(current_password, row["password_hash"]):
                    raise PermissionError("كلمة المرور الحالية غير صحيحة.")
                if addr and conn.execute(
                    "SELECT 1 FROM auth_users WHERE email = ? AND email != '' AND id != ?", (addr, user_id)
                ).fetchone():
                    raise ValueError("الإيميل ده مسجل في حساب تاني بالفعل.")
                conn.execute("UPDATE auth_users SET email = ?, email_verified = 1 WHERE id = ?", (addr, user_id))
                conn.commit()
        return {"ok": True, "email": addr}

    def purge_stale_users(self) -> list[str]:
        """Record 17 (the owner's 1-year rule): wipe regular USER accounts inactive
        for over a year (auth rows here; chats/profile swept by the caller).
        The owner account is NEVER purged. Returns the purged user ids."""
        cutoff = time.time() - USER_INACTIVITY_TTL_SECONDS
        purged: list[str] = []
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id FROM auth_users WHERE role = 'user' AND last_seen_at > 0 AND last_seen_at < ?",
                    (cutoff,),
                ).fetchall()
                for r in rows:
                    uid = str(r["id"])
                    conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (uid,))
                    conn.execute("DELETE FROM auth_users WHERE id = ?", (uid,))
                    purged.append(uid)
                conn.commit()
        return purged

    # ---- Guest / phone-restriction mode (the owner record 17) ----
    def get_guest_mode(self) -> dict[str, Any]:
        raw = self._binding_get("guest_mode").strip()
        if not raw:
            return {"enabled": False, "allowed": ["chat"], "device_fp": ""}
        try:
            import json as _json

            data = _json.loads(raw)
            if isinstance(data, dict):
                allowed = [s for s in (data.get("allowed") or []) if str(s) in GUEST_SCOPES]
                return {
                    "enabled": bool(data.get("enabled")),
                    "allowed": allowed,
                    "device_fp": str(data.get("device_fp") or ""),
                }
        except Exception:
            pass
        return {"enabled": False, "allowed": ["chat"], "device_fp": ""}

    def set_guest_mode(self, enabled: bool, allowed: Any = None, device_fp: str = "") -> dict[str, Any]:
        import json as _json

        cur = self.get_guest_mode()
        if allowed is None:
            allowed_list = cur["allowed"]
        else:
            allowed_list = []
            for s in allowed or []:
                s = str(s)
                if s in GUEST_SCOPES and s not in allowed_list:
                    allowed_list.append(s)
        payload = {
            "enabled": bool(enabled),
            "allowed": allowed_list,
            "device_fp": str(device_fp or "") if enabled else "",
        }
        self._binding_set("guest_mode", _json.dumps(payload, ensure_ascii=False))
        return payload

    # ---- Owner device binding + recognition phrase (owner account on every device) ----
    def _binding_get(self, k: str) -> str:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS owner_binding (k TEXT PRIMARY KEY, v TEXT NOT NULL)"
                )
                conn.commit()
                row = conn.execute("SELECT v FROM owner_binding WHERE k = ?", (k,)).fetchone()
                return str(row[0]) if row else ""

    def _binding_set(self, k: str, v: str) -> None:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS owner_binding (k TEXT PRIMARY KEY, v TEXT NOT NULL)"
                )
                conn.execute(
                    "INSERT INTO owner_binding(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                    (k, v),
                )
                conn.commit()

    def has_owner_passphrase(self) -> bool:
        return bool(self._binding_get("phrase_hash"))

    def set_owner_passphrase(self, phrase: str) -> bool:
        p = _normalize_passphrase(phrase)
        if len(p) < 6:
            return False
        self._binding_set("phrase_hash", hash_password(p))
        return True

    def set_owner_passphrase_checked(self, owner_id: str, current_password: str, phrase: str) -> dict[str, Any]:
        """Set the recognition phrase after verifying the owner's current password."""
        with _AUTH_LOCK:
            row = None
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, password_hash FROM auth_users WHERE id = ? AND role = 'owner'",
                    (owner_id,),
                ).fetchone()
            if not row:
                raise PermissionError("حساب المالك غير موجود.")
            if not verify_password(str(current_password or ""), row["password_hash"]):
                raise PermissionError("كلمة المرور الحالية غير صحيحة.")
        p = _normalize_passphrase(phrase)
        if len(p) < 6:
            raise ValueError("كلمة التعرف قصيرة جداً — ٦ أحرف على الأقل.")
        self._binding_set("phrase_hash", hash_password(p))
        return {"ok": True}

    def set_recovery_email_checked(self, owner_id: str, current_password: str, email: str) -> dict[str, Any]:
        """Store the owner's recovery Gmail after verifying the current password.

        Used ONLY as a reset channel (a short-lived code is mailed there); the
        address itself lives in the server-side owner_binding table, never on devices.
        """
        import re as _re

        addr = str(email or "").strip().lower()
        if not _re.match(r"^[^@\s]{3,}@[^@\s]{3,}\.[^@\s]{2,}$", addr):
            raise ValueError("صيغة الإيميل غير صحيحة.")
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT password_hash FROM auth_users WHERE id = ? AND role = 'owner'", (owner_id,)
                ).fetchone()
            if not row:
                raise PermissionError("حساب المالك غير موجود.")
            if not verify_password(str(current_password or ""), row["password_hash"]):
                raise PermissionError("كلمة المرور الحالية غير صحيحة.")
        self._binding_set("recovery_email", addr)
        return {"ok": True, "email": addr}

    def recovery_email(self) -> str:
        return self._binding_get("recovery_email").strip().lower()

    def verify_owner_passphrase(self, phrase: str) -> bool:
        stored = self._binding_get("phrase_hash")
        if not stored:
            return False
        return verify_password(_normalize_passphrase(phrase), stored)

    def bind_owner_device(self, fp: str) -> None:
        if fp:
            self._binding_set("device_fp", str(fp))

    def owner_device_fp(self) -> str:
        return self._binding_get("device_fp")

    def unbind_owner_device(self) -> None:
        self._binding_set("device_fp", "")

    def get_owner(self) -> dict[str, Any] | None:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, username, display_name, role, created_at FROM auth_users WHERE role = 'owner' LIMIT 1"
                ).fetchone()
        return dict(row) if row else None

    def reset_owner_account(self) -> dict[str, Any]:
        """Wipe the owner account + its sessions + device/passphrase bindings (regular users kept).

        Biometric references (face vectors, voice samples, open challenges) are
        wiped too — everything owner-related lives only on this server and dies
        with the account; a fresh owner starts with a clean biometric slate.
        """
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute("SELECT id FROM auth_users WHERE role = 'owner' LIMIT 1").fetchone()
                if not row:
                    return {"ok": False, "error": "لا يوجد حساب مالك لمسحه."}
                owner_id = str(row["id"])
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (row["id"],))
                conn.execute("DELETE FROM auth_users WHERE id = ?", (row["id"],))
                conn.execute("CREATE TABLE IF NOT EXISTS owner_binding (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
                conn.execute("DELETE FROM owner_binding")
                conn.commit()
        for _oid in {owner_id, "owner"}:
            try:
                from zimil.voice.owner_biometrics import FaceProfileStore

                FaceProfileStore(self.db_path).wipe_owner(_oid)
            except Exception:
                pass
            try:
                from zimil.voice.voice_guard import VoiceProfileStore

                VoiceProfileStore(self.db_path).clear_owner(_oid)
            except Exception:
                pass
        return {"ok": True}
