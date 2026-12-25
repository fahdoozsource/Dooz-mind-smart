"""Owner vs User authentication backed by SQLite with PBKDF2 password hashing."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import config

_AUTH_LOCK = threading.RLock()
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
_PBKDF2_ROUNDS = 200_000
SESSION_TTL_SECONDS = 30 * 86400  # 30 days
# Record 17 (Fahd): a registered USER account inactive for a full year is wiped
# (account + chats + profile) — reinstalling later starts completely fresh.
USER_INACTIVITY_TTL_SECONDS = 365 * 86400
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


def _hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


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
                conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_users_email ON auth_users(email)")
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
                    "INSERT INTO auth_users(id, username, display_name, password_hash, role, email, last_seen_at, created_at) VALUES (?, ?, ?, ?, 'user', ?, ?, ?)",
                    (uid, uname, disp, pw_hash, addr, now, now),
                )
                conn.commit()
        return {"id": uid, "username": uname, "display_name": disp, "role": "user", "email": addr, "created_at": now}

    def list_users(self) -> list[dict[str, Any]]:
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                rows = conn.execute(
                    "SELECT id, username, display_name, role, email, last_seen_at, created_at FROM auth_users ORDER BY (role = 'owner') DESC, created_at ASC"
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
                    "SELECT id, username, display_name, password_hash, role, email, last_seen_at, created_at FROM auth_users "
                    "WHERE username = ? OR (email = ? AND email != '' AND role = 'user')",
                    (uname, uname),
                ).fetchone()
                if not row or not verify_password(password, row["password_hash"]):
                    return None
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
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (_hash_token(token), row["id"], now, now + SESSION_TTL_SECONDS),
                )
                conn.execute("UPDATE auth_users SET last_seen_at = ? WHERE id = ?", (now, row["id"]))
                conn.commit()
        user = {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "created_at": row["created_at"],
        }
        return token, user

    def create_session_for_user(self, user_id: str) -> str:
        """Issue a fresh session token for an already-created user."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        with _AUTH_LOCK:
            with contextlib.closing(_connect(self.db_path)) as conn:
                conn.execute(
                    "INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (_hash_token(token), user_id, now, now + SESSION_TTL_SECONDS),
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
                conn.execute("UPDATE auth_users SET email = ? WHERE id = ?", (addr, user_id))
                conn.commit()
        return {"ok": True, "email": addr}

    def purge_stale_users(self) -> list[str]:
        """Record 17 (Fahd's 1-year rule): wipe regular USER accounts inactive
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

    # ---- Guest / phone-restriction mode (Fahd record 17) ----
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
        p = str(phrase or "").strip()
        if len(p) < 4:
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
        p = str(phrase or "").strip()
        if len(p) < 4:
            raise ValueError("كلمة التعرف قصيرة جداً — 4 أحرف على الأقل.")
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
        return verify_password(str(phrase or ""), stored)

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
                from owner_biometrics import FaceProfileStore

                FaceProfileStore(self.db_path).wipe_owner(_oid)
            except Exception:
                pass
            try:
                from voice_guard import VoiceProfileStore

                VoiceProfileStore(self.db_path).clear_owner(_oid)
            except Exception:
                pass
        return {"ok": True}
