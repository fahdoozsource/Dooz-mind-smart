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
a 6-digit reset code is delivered OUT-OF-BAND (owner email via
SMTP env, or the owner's phone by SMS) — never shown in chat/HQ — then a
new password is set. Voice channels are UNAFFECTED: voice self-edits
still require the verified voiceprint (this gate is text-only).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_PW_FILE = DATA_DIR / "selfedit_password.json"
_STATE_FILE = DATA_DIR / "selfedit_unlocks.json"
_ROUNDS = 200_000
_PENDING_TTL = 15 * 60
_CODE_TTL = 10 * 60
_MAX_FAILS = 5
_LOCK_SECONDS = 60
_IDLE_SECONDS = 30 * 60


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        tmp.replace(path)
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
    except Exception:
        pass


def key_of(session_key: str, user_id: str = "") -> str:
    raw = str(session_key or "").strip() or f"user:{user_id or 'owner'}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def has_password() -> bool:
    return bool(_read(_PW_FILE).get("hash"))


def _hash_pw(pw: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", str(pw).encode(), salt, _ROUNDS)


def set_password(pw: str, *, current: str | None = None, via_reset: bool = False) -> dict[str, Any]:
    pw = str(pw or "")
    if len(pw) < 8:
        return {"ok": False, "error_ar": "كلمة السر لازم تكون ٨ حروف على الأقل."}
    cur = _read(_PW_FILE)
    if cur.get("hash") and not via_reset:
        if not current or not _verify_against(cur, str(current)):
            return {"ok": False, "error_ar": "غيّر كلمة السر الحالية الأول من خانة «الحالية» — أو استخدم استرجاع الكود لو نسيتها."}
    salt = secrets.token_bytes(16)
    _write(_PW_FILE, {"salt": salt.hex(), "hash": _hash_pw(pw, salt).hex(),
                      "updated_at": time.time()})
    st = _read(_STATE_FILE)
    for entry in (st.get("unlocks") or {}).values():
        entry["unlocked"] = False
    _write(_STATE_FILE, st)
    return {"ok": True, "report_ar": "🔐 كلمة سر تعديل النفس اتحفظت (مجزأة بأمان — مش نص صريح). من دلوقتي أي أمر تعديل كتابة هيطلبها مرة واحدة لكل جلسة دخول."}


def _verify_against(rec: dict[str, Any], pw: str) -> bool:
    try:
        salt = bytes.fromhex(str(rec.get("salt") or ""))
        expect = bytes.fromhex(str(rec.get("hash") or ""))
        return hmac.compare_digest(_hash_pw(pw, salt), expect)
    except Exception:
        return False


def verify_password(pw: str, key: str) -> dict[str, Any]:
    st = _read(_STATE_FILE)
    att = dict(((st.get("attempts") or {}).get(key)) or {})
    now = time.time()
    if float(att.get("lock_until") or 0) > now:
        return {"ok": False, "locked": True,
                "error_ar": "محاولات كتير غلط — الكلمة مقفولة دقيقة على ما تهدى. جرّب تاني بعد شوية."}
    rec = _read(_PW_FILE)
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
    st = _read(_STATE_FILE)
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


def _env(*names: str) -> str:
    """First non-empty env value among names (DOOZ_-prefixed and plain)."""
    for _n in names:
        _v = (os.environ.get(_n) or "").strip()
        if _v:
            return _v
    return ""


def _send_email(code: str) -> bool:
    """Gmail via SMTP (owner's App Password in env) — never in chat."""
    host = _env("DOOZ_SMTP_HOST", "SMTP_HOST")
    to = _env("OWNER_RESET_EMAIL", "DOOZ_OWNER_RESET_EMAIL")
    if not host or not to:
        return False
    try:
        import smtplib
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = "ZiMiL — كود استرجاع كلمة سر التعديل"
        msg["From"] = _env("DOOZ_SMTP_FROM", "SMTP_FROM", "DOOZ_SMTP_USER", "SMTP_USER")
        msg["To"] = to
        msg.set_content("كود استرجاع كلمة سر تعديل زميل: " + code + "\nصالح ١٠ دقائق. لو ما طلبتش ده، تجاهل الرسالة.")

        port = int(_env("DOOZ_SMTP_PORT", "SMTP_PORT") or 587)
        with smtplib.SMTP(host, port, timeout=20) as srv:
            srv.starttls()
            user = _env("DOOZ_SMTP_USER", "SMTP_USER")
            if user:
                srv.login(user, _env("DOOZ_SMTP_PASS", "SMTP_PASS"))
            srv.send_message(msg)
        return True
    except Exception:
        return False


def _send_sms(code: str) -> bool:
    """SMS to the owner's phone via Twilio env (never Telegram — Record 58)."""
    sid = _env("TWILIO_ACCOUNT_SID", "DOOZ_TWILIO_ACCOUNT_SID")
    tok = _env("TWILIO_AUTH_TOKEN", "DOOZ_TWILIO_AUTH_TOKEN")
    frm = _env("TWILIO_FROM_NUMBER", "DOOZ_TWILIO_FROM_NUMBER")
    to = _env("OWNER_PHONE", "DOOZ_OWNER_PHONE")
    if not (sid and tok and frm and to):
        return False
    try:
        import base64 as _b64
        import urllib.parse as _up

        data = _up.urlencode({"From": frm, "To": to,
                              "Body": f"ZiMiL reset code: {code} (valid 10 min)"}).encode()
        req = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data=data, method="POST",
            headers={"Authorization": "Basic " + _b64.b64encode(f"{sid}:{tok}".encode()).decode(),
                     "Content-Type": "application/x-www-form-urlencoded"})
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception:
        return False


def _send_sms_textbelt(code: str) -> bool:
    """Record 60 (owner): the FREE SMS path, tried before paid Twilio.

    Textbelt's shared public key sends one free SMS a day with no
    signup and no card (free tier is aimed at US numbers; a paid
    Textbelt key in DOOZ_TEXTBELT_API_KEY lifts the limit). Any
    failure — quota gone, network down, non-US number rejected —
    returns False so delivery falls through to Twilio and finally
    to the Termux-screen code, which always works offline.
    """
    to = _env("OWNER_PHONE", "DOOZ_OWNER_PHONE")
    if not to:
        return False
    key = _env("TEXTBELT_API_KEY", "DOOZ_TEXTBELT_API_KEY") or "textbelt"
    try:
        import urllib.parse as _up

        data = _up.urlencode({
            "phone": to,
            "message": f"ZiMiL reset code: {code} (valid 10 min)",
            "key": key,
        }).encode()
        req = urllib.request.Request("https://textbelt.com/text", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        return bool(payload.get("success"))
    except Exception:
        return False


def _deliver_code(code: str) -> str:
    """Out-of-band delivery ONLY: owner email (SMTP) or owner phone (SMS).
    Record 58 (owner): Telegram is OUT of password reset — Gmail or phone."""
    if _send_email(code):
        return "email"
    if _send_sms_textbelt(code):
        return "sms"
    if _send_sms(code):
        return "sms"
    return ""


def request_reset_code() -> dict[str, Any]:
    code = f"{secrets.randbelow(900000) + 100000}"
    st = _read(_STATE_FILE)
    st["reset_code"] = {"hash": hashlib.sha256(code.encode()).hexdigest(),
                        "expires_at": time.time() + _CODE_TTL}
    _write(_STATE_FILE, st)
    via = _deliver_code(code)
    if not via:
        st = _read(_STATE_FILE)
        st.pop("reset_code", None)
        _write(_STATE_FILE, st)
        return {"ok": False, "error_ar": ("ما قدرتش أبعت الكود: الإيميل والهاتف مش متظبطين في .env. "
                                          "ظبّط OWNER_RESET_EMAIL + إعدادات SMTP، أو OWNER_PHONE (بيتبعت SMS مجاني عن طريق Textbelt، ولو عايز Twilio المدفوع حط مفاتيحه) — "
                                          "أو الأسهل: اكتب «dooz rest edit chat» في Termux وهيطلع لك الكود على الشاشة عندك.")}
    return {"ok": True, "sent_via": via,
            "report_ar": f"📩 الكود اتبعت {'للإيميل' if via == 'email' else 'برساله لهاتفك'} — حطه في خانة الكود مع كلمة السر الجديدة (صالح ١٠ دقائق)."}


def confirm_reset(code: str, new_pw: str) -> dict[str, Any]:
    st = _read(_STATE_FILE)
    rec = dict(st.get("reset_code") or {})
    if not rec or float(rec.get("expires_at") or 0) < time.time():
        return {"ok": False, "error_ar": "الكود خلص أو مش موجود — اطلب كود جديد."}
    got = hashlib.sha256(str(code or "").strip().encode()).hexdigest()
    if not hmac.compare_digest(got, str(rec.get("hash") or "")):
        return {"ok": False, "error_ar": "الكود غلط — جرّب تاني (أو اطلب كود جديد)."}
    st.pop("reset_code", None)
    _write(_STATE_FILE, st)
    return set_password(new_pw, via_reset=True)


def status(key: str = "") -> dict[str, Any]:
    return {"ok": True, "has_password": has_password(),
            "unlocked": is_unlocked(key) if key else False,
            "report_ar": ("🔐 كلمة سر تعديل النفس متظبطة." if has_password()
                          else "🔓 لسه مفيش كلمة سر تعديل — ظبّطها من القسم ده وبعد كده أي تعديل كتابة هيطلبها مرة واحدة لكل جلسة.")}


def cli_main(argv: list[str] | None = None) -> int:
    """Record 58 (owner): easy Termux reset — `dooz rest edit chat`.

    Generates a 6-digit code, stores ONLY its hash, and prints the
    code HERE on the owner's own Termux screen (the only person who
    can see it is whoever holds the phone). The owner then enters
    code + new password in the HQ self-edit section to finish.
    """
    code = f"{secrets.randbelow(900000) + 100000}"
    st = _read(_STATE_FILE)
    st["reset_code"] = {"hash": hashlib.sha256(code.encode()).hexdigest(),
                        "expires_at": time.time() + _CODE_TTL}
    _write(_STATE_FILE, st)
    print("=" * 44)
    print("  ZiMiL — كود استرجاع كلمة سر التعديل")
    print(f"  {code}")
    print("  صالح ١٠ دقائق — حطه في «أنا وزميل» مع كلمة السر الجديدة.")
    print("=" * 44)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli_main())
