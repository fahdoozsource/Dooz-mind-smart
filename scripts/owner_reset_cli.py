#!/usr/bin/env python3
"""``dooz rest <username>`` / ``dooz rest <username> go`` — Record 31.

the owner directive (easy Termux words, exact spelling):
  dooz rest <كلمة التعرف> -> reset the OWNER ACCOUNT (password + sessions
                               + pending codes deleted; the account can be
                               re-registered from scratch in the ZiMiL UI)
  dooz rest <كلمة التعرف> go -> OWNER MODE reset as well: secret-phrase
                               binding + face/voice biometrics cleared, so
                               the owner re-enrolls from scratch in the
                               ZiMiL control panel.
Chats and lessons are NEVER touched (only auth/biometric tables).
Stop the server first (``dooz stop``) for a clean wipe.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zimil.core import config as config  # noqa: E402

_BIO_TABLES = (
    "face_profiles",
    "biometric_challenges",
    "face_embedder_refs",
    "email_codes",
    "auth_bio_cooldowns",
)


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    ]


def _cols(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _delete_matching(
    conn: sqlite3.Connection, table: str, values: list[str]
) -> int:
    """Delete rows whose likely key columns match any of ``values``."""
    if table not in _tables(conn):
        return 0
    cols = _cols(conn, table)
    total = 0
    for col in ("user_id", "username", "email", "key", "user_key", "identifier", "owner_id"):
        if col not in cols:
            continue
        for val in values:
            if not val:
                continue
            cur = conn.execute(f'DELETE FROM "{table}" WHERE "{col}" = ?', (val,))
            total += max(cur.rowcount, 0)
    return total


def wipe_account(db_path: Path, username: str, *, full_owner: bool = False) -> dict:
    """Wipe one account (and optionally owner-mode bindings/biometrics).

    Returns a summary dict with Arabic-ready counts. Raises LookupError when
    the username/email matches no account.
    """
    target = (username or "").strip()
    if not target:
        raise ValueError("اكتب اسم حساب المالك أو الإيميل بعد الأمر.")
    summary: dict = {
        "username": target,
        "full_owner": bool(full_owner),
        "account_deleted": False,
        "sessions_cleared": 0,
        "codes_cleared": 0,
        "failures_cleared": 0,
        "bindings_cleared": 0,
        "biometrics_cleared": 0,
    }
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    try:
        row = conn.execute(
            "SELECT id, username, email, role FROM auth_users "
            "WHERE username = ? OR email = ?",
            (target, target.lower()),
        ).fetchone()
        if not row:
            raise LookupError(target)
        user_id, uname, email, role = str(row[0]), str(row[1] or ""), str(row[2] or ""), str(row[3] or "")
        summary["found_username"] = uname
        summary["found_email"] = email
        summary["role"] = role
        keys = [user_id, uname, email, target, target.lower()]
        summary["sessions_cleared"] = _delete_matching(conn, "auth_sessions", keys)
        summary["codes_cleared"] = _delete_matching(conn, "auth_email_codes", [email, target.lower()])
        summary["failures_cleared"] = _delete_matching(conn, "auth_login_failures", keys)
        conn.execute("DELETE FROM auth_users WHERE id = ?", (user_id,))
        summary["account_deleted"] = True
        if full_owner:
            tables = _tables(conn)
            if "owner_binding" in tables:
                cur = conn.execute("DELETE FROM owner_binding")
                summary["bindings_cleared"] += max(cur.rowcount, 0)
            bio_tables = [t for t in tables if t in _BIO_TABLES or t.startswith("voice")]
            for table in bio_tables:
                cols = _cols(conn, table)
                if any(c in cols for c in ("user_id", "owner_id", "username", "email")):
                    summary["biometrics_cleared"] += _delete_matching(conn, table, keys)
                else:
                    cur = conn.execute(f'DELETE FROM "{table}"')
                    summary["biometrics_cleared"] += max(cur.rowcount, 0)
        elif role == "owner" and "owner_binding" in _tables(conn):
            # Account gone -> any binding pointing at it must go too.
            cols = _cols(conn, "owner_binding")
            if "v" in cols:
                cur = conn.execute("DELETE FROM owner_binding WHERE v = ?", (user_id,))
                summary["bindings_cleared"] += max(cur.rowcount, 0)
        conn.commit()
    finally:
        conn.close()
    return summary


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    usage = (
        "الاستخدام:\n"
        "  dooz rest <اسم-الحساب-أو-الإيميل>        ← ريست الحساب (باسورد وجلسات)\n"
        "  dooz rest <اسم-الحساب-أو-الإيميل> go     ← ريست وضع المالك كمان (كلمة التعرف + بصمة الوش والصوت)\n"
        "وقّف السيرفر الأول بـ dooz stop — الدردشات والدروس مش هتتمسح."
    )
    if not args or args[0] in ("-h", "--help", "help"):
        print(usage)
        return 2 if not args else 0
    username = args[0]
    full = len(args) > 1 and str(args[1]).lower() == "go"
    db_path = Path(config.DB_PATH)
    if not db_path.is_file():
        print(f"قاعدة البيانات مش موجودة في: {db_path}")
        return 2
    try:
        s = wipe_account(db_path, username, full_owner=full)
    except LookupError:
        print(f"مفيش حساب بالاسم أو الإيميل ده: {username}")
        return 2
    except ValueError as exc:
        print(str(exc))
        return 2
    print(f"✅ تم ريست الحساب: {s.get('found_username') or username}")
    print(f"   جلسات اتمسحت: {s['sessions_cleared']} • أكواد معلّقة: {s['codes_cleared']} • محاولات فاشلة: {s['failures_cleared']}")
    if s["bindings_cleared"]:
        print(f"   ربط وضع المالك اتمسح: {s['bindings_cleared']}")
    if full:
        print(f"   بصمات (وش/صوت) اتمسحت: {s['biometrics_cleared']}")
        print("دلوقتي شغّل dooz وادخل زميل: سجّل الحساب من جديد وبعدين اعمل إعادة تعيين وضع المالك من لوحة التحكم.")
    else:
        print("دلوقتي شغّل dooz وادخل زميل وسجّل الحساب من جديد من صفحة الدخول.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
