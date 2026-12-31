"""Record 57 (owner): TEXT self-edit password gate.

Owner's flow: text commands that EDIT ZiMiL itself (rules/lessons in
chat) ask for the self-edit password ONCE per login session. Steps:
the first such order is held, ZiMiL asks «اكتب كلمة السر», the owner
sends it, the held order executes. While the same login session
stays open it never asks again; a new session (logout / expiry /
new login) asks again. «اقفل التعديل» relocks instantly.

Storage: pbkdf2_hmac (200k rounds, random salt) — the password is
NEVER stored in plain text or logged. Unlock state is keyed by a
hash of the session token, so it dies with the session. Failed
attempts lock the key for 60s after 5 tries. Forgotten password:
a 6-digit reset code is delivered OUT-OF-BAND (owner email via
SMTP env, or owner's Telegram) — never shown in chat/HQ — then a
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
    # a fresh password relocks every session (old unlocks die)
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
    return bool((((st.get("unlocks") or {}).get(key)) or {}).get("unlocked"))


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


def _deliver_code(code: str) -> str:
    """Out-of-band delivery. Returns via-name or '' when unconfigured.
    Email: SMTP_HOST/PORT/USER/PASS/FROM + OWNER_RESET_EMAIL env.
    Telegram: TELEGRAM_BOT_TOKEN + TELEGRAM_OWNER_CHAT_ID env."""
    host = (os.environ.get("SMTP_HOST") or "").strip()
    to = (os.environ.get("OWNER_RESET_EMAIL") or "").strip()
    if host and to:
        try:
            import smtplib
            from email.message import EmailMessage

            msg = EmailMessage()
            msg["Subject"] = "ZiMiL — كود استرجاع كلمة سر التعديل"
            msg["From"] = (os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER") or "").strip()
            msg["To"] = to
            msg.set_content(f"كود استرجاع كلمة سر تعديل زميل: {code}\nصالح ١٠ دقائق. لو ما طلبتش ده، تجاهل الرسالة.")
            port = int(os.environ.get("SMTP_PORT") or 587)
            with smtplib.SMTP(host, port, timeout=20) as srv:
                srv.starttls()
                user = (os.environ.get("SMTP_USER") or "").strip()
                if user:
                    srv.login(user, (os.environ.get("SMTP_PASS") or "").strip())
                srv.send_message(msg)
            return "email"
        except Exception:
            pass
    tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (os.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
    if tok and chat:
        try:
            data = json.dumps({"chat_id": chat,
                               "text": f"🔐 كود استرجاع كلمة سر تعديل زميل: {code}\nصالح ١٠ دقائق."}).encode()
            req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage",
                                         data=data, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=20).read()
            return "telegram"
        except Exception:
            pass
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
        return {"ok": False, "error_ar": ("ما قدرتش أبعت الكود: الإيميل (SMTP) وتيليجرام المالك مش متظبطين في بيئة السيرفر. "
                                          "ظبّط OWNER_RESET_EMAIL + إعدادات SMTP (أو TELEGRAM_BOT_TOKEN + TELEGRAM_OWNER_CHAT_ID) وبعدين اطلب الكود تاني.")}
    return {"ok": True, "sent_via": via,
            "report_ar": f"📩 الكود اتبعت {'للإيميل' if via == 'email' else 'على تيليجرام'} — حطه في خانة الكود مع كلمة السر الجديدة (صالح ١٠ دقائق)."}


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
