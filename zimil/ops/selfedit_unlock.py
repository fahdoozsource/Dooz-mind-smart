"""Record 57 (owner): TEXT self-edit password gate.

Text edits to ZiMiL rules/lessons require the self-edit password once per
app opening and auto-lock after 30 idle minutes. The first protected order
is held until the owner verifies; «اقفل التعديل» relocks instantly.

Storage uses PBKDF2-HMAC-SHA256 (200k rounds, random salt). Passwords are
never stored in plain text or logged. Unlock state is keyed by a hash of
the session token. Five failed attempts trigger a 60-second lockout.
Forgotten passwords are reset only from local Termux with
`dooz rest edit chat`, which prompts twice with hidden input and invalidates
all old unlock sessions. There is no email, SMS, or web reset path.
Voice self-edits remain gated by the verified owner voiceprint.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import getpass
import shutil
import subprocess
import sys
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
                entry.pop("pending_command", None)
                entry.pop("pending_ts", None)
        st["attempts"] = {}
        # Lock all sessions and discard pending edits first. If the password
        # write then fails, the old password remains valid but no stale
        # session or queued write can survive the attempted reset.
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
    try:
        record = _read(_PW_FILE)
        configured = bool(record.get("hash"))
        corrupt = False
    except (OSError, ValueError):
        configured = _PW_FILE.exists()
        corrupt = configured
    report = (
        "⚠️ ملف كلمة سر تعديل النفس تالف أو غير متاح؛ أوقف السيرفر ثم نفّذ dooz rest edit chat في Termux."
        if corrupt else
        ("🔐 كلمة سر تعديل النفس متظبطة." if configured
         else "🔓 لم تُنشأ كلمة سر تعديل النفس بعد؛ أوقف السيرفر ثم نفّذ dooz rest edit chat في Termux.")
    )
    return {"ok": True, "has_password": configured,
            "unlocked": is_unlocked(key) if key else False,
            "report_ar": report}


def _server_running(proc_root: Path = Path("/proc")) -> bool:
    """Fail closed unless the local web server is confirmed stopped."""
    pgrep = shutil.which("pgrep")
    if pgrep:
        try:
            result = subprocess.run(
                [pgrep, "-f", "[w]eb_app.py"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            if result.returncode == 0:
                return True
            if result.returncode == 1:
                return False
            return True
        except (OSError, subprocess.TimeoutExpired):
            return True
    if not proc_root.is_dir():
        return True
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ")
            except FileNotFoundError:
                continue
            except OSError:
                return True
            if b"web_app.py" in cmdline and b"selfedit_unlock.py" not in cmdline:
                return True
        return False
    except OSError:
        return True


def cli_main(
    argv: list[str] | None = None,
    *,
    server_running_fn: Any = None,
    input_fn: Any = None,
    getpass_fn: Any = None,
    tty_check_fn: Any = None,
) -> int:
    """Local Termux-only reset; require a stopped server and explicit confirmation."""
    if argv:
        print("الاستخدام: dooz rest edit chat")
        return 2
    server_check = server_running_fn or _server_running
    ask = input_fn or input
    hidden = getpass_fn or getpass.getpass
    tty_check = tty_check_fn or sys.stdin.isatty
    if not tty_check():
        print("[ERR] افتح جلسة Termux تفاعلية؛ لن تُقرأ كلمة السر من pipe أو سجل.")
        return 2
    if server_check():
        print("[ERR] أوقف زميل أولاً بالأمر: dooz stop — لم تتغير كلمة السر.")
        return 2
    try:
        if ask("للتأكيد على إعادة ضبط كلمة سر تعديل النفس اكتب OWNER: ").strip() != "OWNER":
            print("[STOP] تم الإلغاء؛ لم تتغير كلمة السر.")
            return 1
        first = hidden("كلمة سر تعديل زميل الجديدة (٨ أحرف على الأقل): ")
        second = hidden("أعد كتابة كلمة السر للتأكيد: ")
    except (EOFError, KeyboardInterrupt):
        print("\n[STOP] تم إلغاء إعادة الضبط؛ لم تتغير كلمة السر.")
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
