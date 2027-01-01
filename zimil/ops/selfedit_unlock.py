"""Record 57 (owner): TEXT self-edit password gate.

Owner's flow: text commands that EDIT ZiMiL itself (rules/lessons in
chat) ask for the self-edit password ONCE per app opening (Record 58), auto-locking after 30 idle minutes. Steps:
the first such order is held, ZiMiL asks «اكتب كلمة السر», the owner
sends it, the held order executes. While that opening stays alive it never asks again;
closing/reopening the app (new opening id) asks again. «اقفل التعديل» relocks instantly.

Storage: pbkdf2_hmac (200k rounds, random salt) — the password is
NEVER stored in plain text or logged. Unlock state is keyed by a
hash of the session token, so it dies with the session. Failed
attempts lock the key for 60s after 5 tries. Forgotten password:
a 6-digit reset code is delivered to the owner's recovery email via
SMTP when configured, or generated locally by `dooz rest edit chat`
and printed on the owner's Termux screen. The owner enters the code
with the new password in HQ. Voice channels are UNAFFECTED: voice
self-edits still require the verified voiceprint (this gate is text-only).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import getpass
import tempfile
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_PW_FILE = DATA_DIR / "selfedit_password.json"
_STATE_FILE = DATA_DIR / "selfedit_unlocks.json"
_ROUNDS = 200_000
_PENDING_TTL = 15 * 60
_MAX_FAILS = 5
_LOCK_SECONDS = 60
_IDLE_SECONDS = 30 * 60


def _read(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise OSError(f"تعذّرت قراءة ملف حماية تعديل النفس ({type(exc).__name__}).") from exc
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("ملف حماية تعديل النفس تالف؛ استخدم أمر Termux المحلي لإعادة ضبطه.") from exc
    if not isinstance(value, dict):
        raise ValueError("تنسيق ملف حماية تعديل النفس غير صالح.")
    return value


def _write(path: Path, data: dict[str, Any]) -> None:
    """Durably replace private state; never report success after a silent write failure."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=1))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    finally:
        tmp.unlink(missing_ok=True)


def key_of(session_key: str, user_id: str = "") -> str:
    raw = str(session_key or "").strip() or f"user:{user_id or 'owner'}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def has_password() -> bool:
    try:
        return bool(_read(_PW_FILE).get("hash")) or _PW_FILE.exists()
    except (OSError, ValueError):
        return _PW_FILE.exists()


def _hash_pw(pw: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", str(pw).encode(), salt, _ROUNDS)


def set_password(pw: str, *, current: str | None = None, via_reset: bool = False) -> dict[str, Any]:
    pw = str(pw or "")
    if len(pw) < 8:
        return {"ok": False, "error_ar": "كلمة السر لازم تكون ٨ حروف على الأقل."}
    try:
        try:
            cur = _read(_PW_FILE)
        except (OSError, ValueError):
            if not via_reset:
                return {"ok": False, "error_ar": "ملف كلمة السر تالف؛ استخدم أمر Termux المحلي لإعادة ضبطه."}
            cur = {}
        if _PW_FILE.exists() and not cur.get("hash") and not via_reset:
            return {"ok": False, "error_ar": "ملف كلمة السر تالف؛ استخدم أمر Termux المحلي لإعادة ضبطه."}
        if cur.get("hash") and not via_reset:
            if not current or not _verify_against(cur, str(current)):
                return {"ok": False, "error_ar": "غيّر كلمة السر الحالية الأول من Termux إذا نسيتها، أو أدخل الحالية لتغييرها."}
        salt = os.urandom(16)
        try:
            st = _read(_STATE_FILE)
        except (OSError, ValueError):
            if not via_reset:
                return {"ok": False, "error_ar": "ملف جلسات تعديل النفس تالف؛ استخدم أمر Termux المحلي لإعادة ضبطه."}
            st = {}
        for entry in (st.get("unlocks") or {}).values():
            if isinstance(entry, dict):
                entry["unlocked"] = False
        # Lock all sessions first. If the password write then fails, the old
        # password remains valid but no stale session stays unlocked.
        _write(_STATE_FILE, st)
        _write(_PW_FILE, {"salt": salt.hex(), "hash": _hash_pw(pw, salt).hex(),
                          "updated_at": time.time()})
    except (OSError, ValueError) as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أحفظ كلمة السر بأمان ({type(exc).__name__}). لم يتم تأكيد التغيير."}
    return {"ok": True, "report_ar": "🔐 كلمة سر تعديل النفس اتحفظت محلياً، واتقفلت كل جلسات التعديل القديمة. افتح التعديل بكلمة السر الجديدة."}


def _verify_against(rec: dict[str, Any], pw: str) -> bool:
    try:
        salt = bytes.fromhex(str(rec.get("salt") or ""))
        expect = bytes.fromhex(str(rec.get("hash") or ""))
        return hmac.compare_digest(_hash_pw(pw, salt), expect)
    except Exception:
        return False


def verify_password(pw: str, key: str) -> dict[str, Any]:
    try:
        st = _read(_STATE_FILE)
        rec = _read(_PW_FILE)
    except (OSError, ValueError):
        return {"ok": False, "error_ar": "ملف حماية تعديل النفس تالف أو غير متاح؛ استخدم أمر Termux المحلي لإعادة ضبطه."}
    att = dict(((st.get("attempts") or {}).get(key)) or {})
    now = time.time()
    if float(att.get("lock_until") or 0) > now:
        return {"ok": False, "locked": True,
                "error_ar": "محاولات كتير غلط — الكلمة مقفولة دقيقة على ما تهدى. جرّب تاني بعد شوية."}
    ok = bool(rec.get("hash")) and _verify_against(rec, str(pw or ""))
    attempts = dict(st.get("attempts") or {})
    if ok:
        attempts[key] = {"fails": 0, "lock_until": 0}
        unlocks = dict(st.get("unlocks") or {})
        cur = dict(unlocks.get(key) or {})
        cur["unlocked"] = True
        cur["unlocked_at"] = now
        cur["expires_at"] = now + _IDLE_SECONDS
        unlocks[key] = cur
        st["attempts"] = attempts
        st["unlocks"] = unlocks
        _write(_STATE_FILE, st)
        return {"ok": True}
    fails = int(att.get("fails") or 0) + 1
    att = {"fails": fails, "lock_until": now + _LOCK_SECONDS if fails >= _MAX_FAILS else 0}
    if fails >= _MAX_FAILS:
        att["fails"] = 0
    attempts[key] = att
    st["attempts"] = attempts
    _write(_STATE_FILE, st)
    return {"ok": False, "error_ar": "كلمة السر غلط — جرّب تاني."}


def is_unlocked(key: str) -> bool:
    try:
        st = _read(_STATE_FILE)
    except (OSError, ValueError):
        return False
    entry = ((st.get("unlocks") or {}).get(key)) or {}
    if not entry.get("unlocked"):
        return False
    exp = float(entry.get("expires_at") or 0)
    if exp and exp < time.time():
        entry["unlocked"] = False
        unlocks = dict(st.get("unlocks") or {})
        unlocks[key] = entry
        st["unlocks"] = unlocks
        _write(_STATE_FILE, st)
        return False
    return True


def touch(key: str) -> None:
    """Record 58 (owner): activity refreshes the 30-minute idle lock."""
    st = _read(_STATE_FILE)
    unlocks = dict(st.get("unlocks") or {})
    cur = dict(unlocks.get(key) or {})
    if cur.get("unlocked"):
        cur["expires_at"] = time.time() + _IDLE_SECONDS
        unlocks[key] = cur
        st["unlocks"] = unlocks
        _write(_STATE_FILE, st)


def lock(key: str) -> dict[str, Any]:
    st = _read(_STATE_FILE)
    unlocks = dict(st.get("unlocks") or {})
    cur = dict(unlocks.get(key) or {})
    cur["unlocked"] = False
    cur.pop("pending_command", None)
    cur.pop("pending_ts", None)
    unlocks[key] = cur
    st["unlocks"] = unlocks
    _write(_STATE_FILE, st)
    return {"ok": True, "report_ar": "🔒 اتقفل تعديل النفس بالكتابة. أول أمر تعديل جاي هيطلب كلمة السر تاني."}


def set_pending(key: str, command_text: str) -> None:
    st = _read(_STATE_FILE)
    unlocks = dict(st.get("unlocks") or {})
    cur = dict(unlocks.get(key) or {})
    cur["pending_command"] = str(command_text or "")[:2000]
    cur["pending_ts"] = time.time()
    unlocks[key] = cur
    st["unlocks"] = unlocks
    _write(_STATE_FILE, st)


def pop_pending(key: str) -> str:
    st = _read(_STATE_FILE)
    unlocks = dict(st.get("unlocks") or {})
    cur = dict(unlocks.get(key) or {})
    cmd = str(cur.pop("pending_command", "") or "")
    ts = float(cur.pop("pending_ts", 0) or 0)
    unlocks[key] = cur
    st["unlocks"] = unlocks
    _write(_STATE_FILE, st)
    if cmd and ts and (time.time() - ts) <= _PENDING_TTL:
        return cmd
    return ""


def request_reset_code() -> dict[str, Any]:
    """Deprecated web/email reset path: intentionally disabled."""
    return {
        "ok": False,
        "error_ar": "استعادة كلمة سر تعديل زميل تتم من Termux فقط: dooz rest edit chat. لا يوجد استرجاع بالبريد أو من الويب.",
    }


def confirm_reset(code: str, new_pw: str) -> dict[str, Any]:
    """Deprecated code submission endpoint: intentionally disabled."""
    return {
        "ok": False,
        "error_ar": "إدخال كود استعادة كلمة سر تعديل زميل من الويب متوقف؛ استخدم dooz rest edit chat داخل Termux.",
    }


def status(key: str = "") -> dict[str, Any]:
    return {"ok": True, "has_password": has_password(),
            "unlocked": is_unlocked(key) if key else False,
            "report_ar": ("🔐 كلمة سر تعديل النفس متظبطة." if has_password()
                          else "🔓 لسه مفيش كلمة سر تعديل — ظبّطها من القسم ده وبعد كده أي تعديل كتابة هيطلبها مرة واحدة لكل جلسة.")}


def cli_main(argv: list[str] | None = None) -> int:
    """Local Termux-only reset: enter and confirm a new password with hidden input."""
    if argv:
        print("الاستخدام: dooz rest edit chat")
        return 2
    try:
        first = getpass.getpass("كلمة سر تعديل زميل الجديدة (٨ أحرف على الأقل): ")
        second = getpass.getpass("أعد كتابة كلمة السر للتأكيد: ")
    except (EOFError, KeyboardInterrupt):
        print("\\n[STOP] تم إلغاء إعادة الضبط؛ لم تتغير كلمة السر.")
        return 2
    if not hmac.compare_digest(first, second):
        print("[ERR] كلمتا السر غير متطابقتين؛ لم يتم تغيير أي شيء.")
        return 2
    result = set_password(first, via_reset=True)
    if not result.get("ok"):
        print("[ERR] " + str(result.get("error_ar") or "تعذّر حفظ كلمة السر."))
        return 2
    print("[OK] " + str(result.get("report_ar") or "تم تغيير كلمة السر محلياً."))
    return 0

if __name__ == "__main__":
    raise SystemExit(cli_main())
