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
SESSION_TTL_SECONDS = 30 * 86400
OWNER_SESSION_TTL_SECONDS = 6 * 3600
USER_INACTIVITY_TTL_SECONDS = 365 * 86400
EMAIL_CODE_TTL_SECONDS = 600
EMAIL_CODE_MAX_ATTEMPTS = 3
EMAIL_CODE_COOLDOWN_SECONDS = 60
ASSISTANT_NAMES = ("ZiMiL", "ZiMiLK DoOoZ")
VOICE_TRAINING_CONSENT_VERSION = "terms-2027-01-02"
TERMS_VERSION = "terms-2027-01-02"
GUEST_SCOPES = ("chat", "voice", "memory", "tools", "pages")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_COOKIE_NAME = "dooz_session"

LOGIN_LOCKOUT_MAX_FAILURES = 5
LOGIN_LOCKOUT_WINDOW_SECONDS = 300.0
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
    """Verify a bounded PBKDF2 hash; reject malformed or attacker-sized parameters."""
    try:
        scheme, rounds_s, salt_b64, dk_b64 = (stored_hash or "").split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        rounds = int(rounds_s)
        # Current hashes use 200k rounds. Keep a generous migration range while
        # preventing corrupted DB values from causing unbounded CPU work.
        if not 100_000 <= rounds <= 2_000_000:
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
        expected = base64.b64decode(dk_b64.encode("ascii"), validate=True)
        if len(salt) != 16 or len(expected) != hashlib.sha256().digest_size:
            return False
    except Exception as exc:
        import logging
        logging.getLogger(__name__).debug("verify_password: malformed stored hash (%s)", type(exc).__name__)
        return False
    try:
        actual = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, rounds)
    except (TypeError, ValueError, OverflowError):
        return False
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
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_voice_training_consents (
                        id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        granted INTEGER NOT NULL CHECK(granted IN (0, 1)),
                        policy_version TEXT NOT NULL,
                        source TEXT NOT NULL DEFAULT 'account',
                        created_at REAL NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES auth_users(id) ON DELETE CASCADE
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_terms_acceptances (
                        id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        terms_version TEXT NOT NULL,
                        accepted_at REAL NOT NULL,
                        source TEXT NOT NULL DEFAULT 'registration',
                        FOREIGN KEY(user_id) REFERENCES auth_users(id) ON DELETE CASCADE
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_terms_acceptance_user "
                    "ON auth_terms_acceptances(user_id, accepted_at DESC)"
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_registration_tickets (
                        email TEXT PRIMARY KEY,
                        ticket_hash TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_auth_registration_tickets_exp "
                    "ON auth_registration_tickets(expires_at)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_voice_consent_user_created "
                    "ON auth_voice_training_consents(user_id, created_at DESC)"
                )
                conn.commit()

    def voice_training_consent_status(self, user_id: str) -> dict[str, Any]:
        uid = str(user_id or "").strip()
        if not uid:
            return {"granted": False, "recorded": False, "policy_version": ""}
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT granted, policy_version, source, created_at "
                    "FROM auth_voice_training_consents WHERE user_id = ? "
                    "ORDER BY created_at DESC, id DESC LIMIT 1",
                    (uid,),
                ).fetchone()
        if not row:
            return {"granted": False, "recorded": False, "policy_version": ""}
        return {
            "granted": bool(row["granted"]),
            "recorded": True,
            "policy_version": str(row["policy_version"] or ""),
            "source": str(row["source"] or ""),
            "updated_at": float(row["created_at"] or 0),
        }

    def terms_acceptance_status(self, user_id: str) -> dict[str, Any]:
        uid = str(user_id or "").strip()
        if not uid:
            return {"accepted": False, "terms_version": "", "accepted_at": 0.0}
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT terms_version, accepted_at, source FROM auth_terms_acceptances "
                    "WHERE user_id = ? ORDER BY accepted_at DESC, id DESC LIMIT 1",
                    (uid,),
                ).fetchone()
        if not row:
            return {"accepted": False, "terms_version": "", "accepted_at": 0.0}
        return {
            "accepted": True,
            "terms_version": str(row["terms_version"] or ""),
            "accepted_at": float(row["accepted_at"] or 0),
            "source": str(row["source"] or ""),
        }

    def set_voice_training_consent(
        self, user_id: str, granted: bool, *, source: str = "account"
    ) -> dict[str, Any]:
        if not isinstance(granted, bool):
            raise ValueError("اختيار موافقة تدريب الصوت لازم يكون نعم أو لا.")
        uid = str(user_id or "").strip()
        if not uid:
            raise ValueError("الحساب غير معروف.")
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                user = conn.execute(
                    "SELECT id FROM auth_users WHERE id = ?", (uid,)
                ).fetchone()
                if not user:
                    raise ValueError("الحساب غير موجود.")
                conn.execute(
                    "INSERT INTO auth_voice_training_consents"
                    "(id, user_id, granted, policy_version, source, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (secrets.token_hex(16), uid, int(granted),
                     VOICE_TRAINING_CONSENT_VERSION, str(source or "account")[:40], now),
                )
                conn.commit()
        return self.voice_training_consent_status(uid)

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

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        """Return safe account metadata only; never expose password hashes."""
        uid = str(user_id or "").strip()
        if not uid:
            return None
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, username, display_name, role, email, email_verified, "
                    "last_seen_at, created_at, assistant_name "
                    "FROM auth_users WHERE id = ?",
                    (uid,),
                ).fetchone()
        return dict(row) if row else None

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
        new_display_name: str = "",
    ) -> dict[str, Any]:
        """Update the owner profile after verifying the current password.

        Owner password changes are intentionally handled only by the local
        Termux recovery command, never by this profile-update method.
        """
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
                disp = row["display_name"]
                if (new_display_name or "").strip():
                    disp = new_display_name.strip()[:60]
                elif (new_username or "").strip() and row["display_name"] == row["username"]:
                    disp = uname
                conn.execute(
                    "UPDATE auth_users SET username = ?, display_name = ? WHERE id = ?",
                    (uname, disp, owner_id),
                )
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
                if row["role"] == "user" and (row["email"] or "") and not row["email_verified"]:
                    raise ValueError("EMAIL_UNVERIFIED")
                now = time.time()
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

    def create_self_user(
        self, email: str, password: str, *,
        voice_training_consent: bool | None = None,
    ) -> dict[str, Any]:
        """Register a regular account from the email itself (the owner: «المستخدم
        نفسه يكتب إيميله» — the owner does not create accounts one by one).
        The email becomes the username; the account starts UNverified until
        the emailed code is confirmed. Login and password reset are blocked
        until the address is verified; without configured SMTP, the account
        remains pending until an administrator or supported flow verifies it.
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
                if voice_training_consent is not None:
                    if not isinstance(voice_training_consent, bool):
                        raise ValueError("اختيار موافقة تدريب الصوت غير صالح.")
                    conn.execute(
                        "INSERT INTO auth_voice_training_consents"
                        "(id, user_id, granted, policy_version, source, created_at) "
                        "VALUES (?, ?, ?, ?, 'registration', ?)",
                        (secrets.token_hex(16), uid, int(voice_training_consent),
                         VOICE_TRAINING_CONSENT_VERSION, now),
                    )
                conn.commit()
        return {"id": uid, "username": addr, "display_name": disp, "role": "user", "email": addr, "email_verified": False, "created_at": now}

    def begin_self_registration(self, email: str) -> str:
        """Validate an email for a new account without creating the account."""
        addr = self._normalize_email(email)
        if not addr:
            raise ValueError("اكتب إيميلك الأول.")
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                if conn.execute(
                    "SELECT 1 FROM auth_users WHERE email = ? OR username = ?",
                    (addr, addr),
                ).fetchone():
                    raise ValueError("الإيميل ده مسجل بالفعل — جرّب تسجيل الدخول.")
                conn.execute(
                    "DELETE FROM auth_registration_tickets WHERE expires_at <= ?",
                    (time.time(),),
                )
                conn.commit()
        return addr

    def verify_self_registration_email(self, email: str, code: str) -> str | None:
        """Verify a pending registration email and issue a one-use completion ticket."""
        addr = self.begin_self_registration(email)
        if not self.verify_email_code(addr, code, "register"):
            return None
        ticket = secrets.token_urlsafe(32)
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO auth_registration_tickets(email, ticket_hash, expires_at, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (addr, _hash_token(ticket), now + EMAIL_CODE_TTL_SECONDS, now),
                )
                conn.execute(
                    "DELETE FROM auth_email_codes WHERE email = ? AND purpose = 'register'",
                    (addr,),
                )
                conn.commit()
        return ticket

    def complete_self_registration(
        self, email: str, password: str, registration_ticket: str,
        display_name: str = "", accept_terms: bool = False
    ) -> dict[str, Any]:
        """Create an account only after email verification and required terms acceptance."""
        addr = self._normalize_email(email)
        ticket = str(registration_ticket or "").strip()
        if not addr or not ticket:
            raise ValueError("أكد بريدك الإلكتروني الأول قبل إنشاء الحساب.")
        if accept_terms is not True:
            raise ValueError("لازم توافق على شروط الاستخدام كاملة علشان تكمل التسجيل.")
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                pending = conn.execute(
                    "SELECT ticket_hash, expires_at FROM auth_registration_tickets WHERE email = ?",
                    (addr,),
                ).fetchone()
        if (
            not pending
            or float(pending["expires_at"] or 0) <= now
            or not _hash_matches(str(pending["ticket_hash"] or ""), _hash_token(ticket))
        ):
            raise ValueError("انتهت صلاحية تأكيد البريد — اطلب كود تأكيد جديد.")
        # Only a valid, short-lived email-verification ticket may trigger
        # the expensive password hash operation.
        pw_hash = hash_password(password)
        disp = " ".join(str(display_name or "").split())[:60] or addr.split("@", 1)[0][:60] or addr[:60]
        uid = f"u_{secrets.token_hex(8)}"
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                pending = conn.execute(
                    "SELECT ticket_hash, expires_at FROM auth_registration_tickets WHERE email = ?",
                    (addr,),
                ).fetchone()
                if (
                    not pending
                    or float(pending["expires_at"] or 0) <= now
                    or not _hash_matches(str(pending["ticket_hash"] or ""), _hash_token(ticket))
                ):
                    conn.rollback()
                    raise ValueError("انتهت صلاحية تأكيد البريد — اطلب كود تأكيد جديد.")
                if conn.execute(
                    "SELECT 1 FROM auth_users WHERE email = ? OR username = ?",
                    (addr, addr),
                ).fetchone():
                    conn.execute("DELETE FROM auth_registration_tickets WHERE email = ?", (addr,))
                    conn.commit()
                    raise ValueError("الإيميل ده مسجل بالفعل — جرّب تسجيل الدخول.")
                conn.execute(
                    "INSERT INTO auth_users(id, username, display_name, password_hash, role, email, email_verified, last_seen_at, created_at) "
                    "VALUES (?, ?, ?, ?, 'user', ?, 1, ?, ?)",
                    (uid, addr, disp, pw_hash, addr, now, now),
                )
                conn.execute(
                    "INSERT INTO auth_voice_training_consents"
                    "(id, user_id, granted, policy_version, source, created_at) "
                    "VALUES (?, ?, 1, ?, 'registration-terms', ?)",
                    (secrets.token_hex(16), uid, VOICE_TRAINING_CONSENT_VERSION, now),
                )
                conn.execute(
                    "INSERT INTO auth_terms_acceptances"
                    "(id, user_id, terms_version, accepted_at, source) "
                    "VALUES (?, ?, ?, ?, 'registration')",
                    (secrets.token_hex(16), uid, TERMS_VERSION, now),
                )
                conn.execute("DELETE FROM auth_registration_tickets WHERE email = ?", (addr,))
                conn.execute(
                    "DELETE FROM auth_email_codes WHERE email = ? AND purpose = 'register'",
                    (addr,),
                )
                conn.commit()
        return {
            "id": uid, "username": addr, "display_name": disp, "role": "user",
            "email": addr, "email_verified": True, "created_at": now,
        }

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
                    return base
                if current == base and chosen != final:
                    raise ValueError("اسم المساعد اتحدد من قبل لهذا الحساب.")
                conn.execute("UPDATE auth_users SET assistant_name = ? WHERE id = ?", (chosen, uid))
                conn.commit()
        return chosen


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
        return stamps

    def login_locked(self, key: str, max_failures: int = LOGIN_LOCKOUT_MAX_FAILURES) -> bool:
        k = str(key or "")
        if not k:
            return False
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                locked = len(self._lockout_stamps(conn, k, time.time())) >= int(max_failures)
                conn.commit()
                return locked

    def record_login_failure(self, key: str) -> None:
        k = str(key or "")
        if not k:
            return
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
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
        """Verify PBKDF2 codes and accept unexpired legacy SHA-256 rows once."""
        try:
            scheme, rounds_s, salt_b64, digest_b64 = str(stored_hash or "").split("$", 3)
            if scheme == "pbkdf2_email_sha256":
                rounds = int(rounds_s)
                if rounds != _PBKDF2_ROUNDS:
                    return False
                salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
                expected = base64.b64decode(digest_b64.encode("ascii"), validate=True)
                if len(salt) != 16 or len(expected) != hashlib.sha256().digest_size:
                    return False
                payload = f"{addr}:{purpose}:{code}".encode("utf-8")
                actual = hashlib.pbkdf2_hmac("sha256", payload, salt, rounds)
                return hmac.compare_digest(actual, expected)
        except Exception:
            pass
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
        if purpose == "reset":
            account = self.user_by_email(addr)
            if not account or str(account.get("role") or "") != "user":
                raise ValueError(
                    "استرداد كلمة مرور المالك محلياً من Termux فقط؛ كود البريد متاح لحسابات المستخدمين العاديين."
                )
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
        """Reset a regular user's password by email code; owner is Termux-only."""
        addr = (email or "").strip().lower()
        if not addr:
            return False
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, role FROM auth_users WHERE email = ?", (addr,)
                ).fetchone()
                if not row or str(row["role"] or "") != "user":
                    return False
        pw_hash = hash_password(new_password)
        if not self.verify_email_code(addr, code, "reset"):
            return False
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                cur = conn.execute(
                    "UPDATE auth_users SET password_hash = ?, email_verified = 1 WHERE email = ? AND role = 'user'",
                    (pw_hash, addr),
                )
                if cur.rowcount > 0:
                    # A password reset is a credential-compromise recovery event:
                    # invalidate every existing device/session before returning.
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

    def revoke_user_sessions(self, user_id: str) -> int:
        """Revoke every active session for one regular user; owner sessions are protected."""
        uid = str(user_id or "").strip()
        if not uid:
            raise ValueError("معرّف المستخدم غير صالح.")
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT role FROM auth_users WHERE id = ?", (uid,)
                ).fetchone()
                if not row or str(row["role"] or "") != "user":
                    raise ValueError("المستخدم غير موجود أو لا يمكن إلغاء جلسات هذا الحساب.")
                cur = conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (uid,))
                conn.commit()
                return int(cur.rowcount or 0)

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

    def _set_owner_passphrase(self, phrase: str) -> bool:
        p = _normalize_passphrase(phrase)
        if len(p) < 6:
            return False
        self._binding_set("phrase_hash", hash_password(p))
        return True

    def set_owner_passphrase_local(self, phrase: str) -> dict[str, Any]:
        """Set the owner's recognition phrase from the trusted local Termux console."""
        p = _normalize_passphrase(phrase)
        if len(p) < 6:
            raise ValueError("كلمة التعرف قصيرة جداً — ٦ أحرف على الأقل.")
        owner = self.get_owner()
        if not owner:
            raise LookupError("لا يوجد حساب مالك لإعداد كلمة التعرف.")
        phrase_hash = hash_password(p)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS owner_binding (k TEXT PRIMARY KEY, v TEXT NOT NULL)"
                )
                conn.execute(
                    "INSERT INTO owner_binding(k, v) VALUES('phrase_hash', ?) "
                    "ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                    (phrase_hash,),
                )
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (str(owner["id"]),))
                conn.execute("DELETE FROM auth_login_failures WHERE key = 'phrase:owner'")
                conn.commit()
        return {"ok": True, "username": str(owner["username"])}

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

    def reset_owner_password_local(self, new_password: str) -> dict[str, Any]:
        """Reset the owner's password from the trusted local Termux console.

        Local OS access is the recovery factor; no password or reset token is
        accepted over the web/Telegram API. All existing sessions are revoked.
        """
        pw_hash = hash_password(new_password)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT id, username FROM auth_users WHERE role = 'owner' LIMIT 1"
                ).fetchone()
                if not row:
                    raise LookupError("لا يوجد حساب مالك — أنشئه أول مرة من الجهاز المحلي.")
                owner_id = str(row["id"])
                conn.execute(
                    "UPDATE auth_users SET password_hash = ? WHERE id = ? AND role = 'owner'",
                    (pw_hash, owner_id),
                )
                conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (owner_id,))
                conn.execute(
                    "DELETE FROM auth_login_failures WHERE key = ?",
                    ("user:" + str(row["username"] or "").strip().lower(),),
                )
                conn.commit()
        return {"ok": True, "owner_id": owner_id, "username": str(row["username"])}

    def _clear_owner_mode_state(self, conn: sqlite3.Connection, owner_id: str) -> None:
        """Clear every owner recognition store inside the caller's transaction."""
        candidates = {str(owner_id), "owner"}
        conn.execute(
            "CREATE TABLE IF NOT EXISTS owner_binding (k TEXT PRIMARY KEY, v TEXT NOT NULL)"
        )
        conn.execute(
            "UPDATE owner_binding SET v = '' "
            "WHERE k IN ('phrase_hash', 'device_fp', 'recovery_email')"
        )
        conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (str(owner_id),))
        conn.execute("DELETE FROM auth_login_failures WHERE key = 'phrase:owner'")
        for candidate in candidates:
            conn.execute("DELETE FROM face_profiles WHERE owner_id = ?", (candidate,))
            conn.execute("DELETE FROM face_embedder_refs WHERE owner_id = ?", (candidate,))
            conn.execute("DELETE FROM biometric_challenges WHERE owner_id = ?", (candidate,))
            conn.execute("DELETE FROM email_codes WHERE owner_id = ?", (candidate,))
            conn.execute("DELETE FROM voice_profiles WHERE owner_id = ?", (candidate,))
            conn.execute("DELETE FROM voice_settings WHERE owner_id = ?", (candidate,))

    def reset_owner_credentials_local(self, new_password: str) -> dict[str, Any]:
        """Atomically reset owner password and all owner-mode credentials locally."""
        pw_hash = hash_password(new_password)
        owner = self.get_owner()
        if not owner:
            raise LookupError("لا يوجد حساب مالك لإعادة ضبط بياناته.")
        owner_id = str(owner["id"])

        from zimil.voice.owner_biometrics import FaceProfileStore
        from zimil.voice.voice_guard import VoiceProfileStore

        FaceProfileStore(self.db_path)
        VoiceProfileStore(self.db_path)
        username_key = "user:" + str(owner["username"] or "").strip().lower()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "UPDATE auth_users SET password_hash = ? WHERE id = ? AND role = 'owner'",
                    (pw_hash, owner_id),
                )
                conn.execute(
                    "DELETE FROM auth_login_failures WHERE key = ?",
                    (username_key,),
                )
                self._clear_owner_mode_state(conn, owner_id)
                conn.commit()
        return {"ok": True, "owner_id": owner_id, "username": str(owner["username"])}

    def reset_owner_mode_local(self) -> dict[str, Any]:
        """Atomically clear owner recognition/device data while preserving the account.

        Initialize biometric schemas first, then clear every owner-mode store
        in one SQLite transaction. A failure in any delete rolls back the
        phrase, sessions, face and voice changes together.
        """
        owner = self.get_owner()
        if not owner:
            raise LookupError("لا يوجد حساب مالك لإعادة ضبط وضعه.")
        owner_id = str(owner["id"])

        from zimil.voice.owner_biometrics import FaceProfileStore
        from zimil.voice.voice_guard import VoiceProfileStore

        FaceProfileStore(self.db_path)
        VoiceProfileStore(self.db_path)
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                self._clear_owner_mode_state(conn, owner_id)
                conn.commit()
        return {"ok": True, "username": str(owner["username"])}

