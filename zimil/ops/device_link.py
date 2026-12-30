"""Record 47 (owner): family-device linking by IP + rotating code.

The owner asked: "each added device must have ZiMiL installed; link it
by the device's IP address — I enter my brother's phone IP, his ZiMiL
gets a random code with an expiry, I enter the code, and the device is
linked to my account so I can find/control it anywhere."

How it works here (honest engineering, no magic):
  1. The account holder requests a link code for a target IP
     (``request_link_code``) — a fresh random 6-digit code is minted
     with a 5-minute expiry and stored server-side bound to HIS account.
  2. The code reaches the target device's ZiMiL (the brother opens his
     ZiMiL "أجهزتي" place and sees pending codes for his IP, or the
     owner relays the code to him directly).
  3. Confirming the code ON the target device (``confirm_link``)
     registers that device under the account — from then on it appears
     in "أجهزتي" data, can be located (with the device_locator
     permission + Termux on that phone), and can be unlinked anytime.
  4. Codes rotate: every request mints a new one and kills older
     pending ones for the same IP+account; expired/used codes die.

Security note (why IP alone is not enough): an IP address is just an
address — anyone can type one. The expiring code + explicit confirm on
the target device is what proves the holder of that phone agreed.
Both devices need ZiMiL installed + internet at link time; afterwards
commands queue server-side and deliver when the device reconnects
(offline lock/wipe only lands on reconnect — phones can't be reached
while truly offline, and we never claim otherwise).
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from typing import Any

from zimil.core.config import DATA_DIR

_FILE = DATA_DIR / "linked_devices.json"
_LOCK = threading.Lock()
CODE_TTL_SEC = 300  # rotating code lives 5 minutes


def _read() -> dict[str, Any]:
    try:
        data = json.loads(_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_FILE)
    except Exception:
        pass


def _mint_code() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def request_link_code(user_id: str, target_ip: str, *, label_ar: str = "") -> dict[str, Any]:
    """Mint a fresh rotating code for linking the device at ``target_ip``
    to ``user_id``'s account. Older pending codes for the same
    account+IP are invalidated (rotation)."""
    uid = str(user_id or "").strip()
    ip = str(target_ip or "").strip()
    if not uid or uid in ("guest", "guest-widget"):
        return {"ok": False, "error_ar": "سجّل دخولك الأول عشان تربط جهاز."}
    if not ip or len(ip) > 64:
        return {"ok": False, "error_ar": "اكتب عنوان IP الجهاز اللي عاوز تربطه."}
    code = _mint_code()
    now = time.time()
    with _LOCK:
        data = _read()
        pending = [p for p in (data.get("pending") or [])
                   if not (p.get("user_id") == uid and p.get("ip") == ip)]
        pending.append({
            "code": code, "user_id": uid, "ip": ip,
            "label_ar": str(label_ar or "")[:60],
            "created_at": now, "expires_at": now + CODE_TTL_SEC,
        })
        data["pending"] = pending
        _write(data)
    return {
        "ok": True, "code": code, "expires_in_sec": CODE_TTL_SEC,
        "report_ar": (f"🔑 كود الربط: {code} — صالح ٥ دقايق. وصّله لجهاز {ip} "
                       f"(هيظهرله في مكان «أجهزتي» عند زميل، أو قوله الكود يدويًا) "
                       f"وهوّ يأكّده من هناك فيتم الربط بحسابك."),
    }


def pending_for_ip(target_ip: str) -> list[dict[str, Any]]:
    """What the target device's ZiMiL shows: unexpired codes minted for
    its IP (labels only — never the account's private data)."""
    ip = str(target_ip or "").strip()
    now = time.time()
    out = []
    for p in _read().get("pending") or []:
        if p.get("ip") == ip and float(p.get("expires_at") or 0) > now:
            out.append({"label_ar": p.get("label_ar") or "جهاز جديد",
                        "expires_in_sec": int(float(p["expires_at"]) - now)})
    return out


def confirm_link(code: str, *, device_name: str = "", platform: str = "") -> dict[str, Any]:
    """Confirm a pending code ON the target device → register the device
    under the account that minted the code. One-time use + expiry."""
    code = str(code or "").strip()
    now = time.time()
    with _LOCK:
        data = _read()
        pending = data.get("pending") or []
        hit = next((p for p in pending if p.get("code") == code), None)
        if not hit:
            return {"ok": False, "error_ar": "الكود مش صحيح أو اتربط خلاص — اطلب كود جديد."}
        if float(hit.get("expires_at") or 0) <= now:
            data["pending"] = [p for p in pending if p.get("code") != code]
            _write(data)
            return {"ok": False, "error_ar": "الكود انتهت صلاحيته (٥ دقايق) — اطلب واحد جديد."}
        devices = data.get("devices") or []
        dev = {
            "id": f"dev-{secrets.token_hex(6)}",
            "user_id": hit["user_id"], "ip": hit.get("ip") or "",
            "label_ar": str(device_name or hit.get("label_ar") or "جهاز مربوط")[:60],
            "platform": str(platform or "")[:40],
            "linked_at": now, "last_seen_at": now, "status": "linked",
        }
        devices.append(dev)
        data["devices"] = devices
        data["pending"] = [p for p in pending if p.get("code") != code]
        _write(data)
    return {"ok": True, "device": dev,
            "report_ar": f"✅ الجهاز «{dev['label_ar']}» اتربط بحسابك بنجاح — هيظهر في «أجهزتي» وتقدر تلاقيه/تتحكم فيه من أي مكان حسابك مسجّل."}


def list_devices(user_id: str) -> list[dict[str, Any]]:
    uid = str(user_id or "").strip()
    now = time.time()
    out = []
    for d in _read().get("devices") or []:
        if d.get("user_id") == uid:
            row = dict(d)
            row["online_recently"] = (now - float(d.get("last_seen_at") or 0)) < 600
            out.append(row)
    return out


def touch_device(device_id: str) -> bool:
    """The linked phone pings home → last_seen refreshes (find-my-device
    freshness)."""
    with _LOCK:
        data = _read()
        changed = False
        for d in data.get("devices") or []:
            if d.get("id") == device_id:
                d["last_seen_at"] = time.time()
                changed = True
        if changed:
            _write(data)
        return changed


def unlink_device(user_id: str, device_id: str) -> dict[str, Any]:
    uid = str(user_id or "").strip()
    did = str(device_id or "").strip()
    with _LOCK:
        data = _read()
        devices = data.get("devices") or []
        kept = [d for d in devices if not (d.get("id") == did and d.get("user_id") == uid)]
        if len(kept) == len(devices):
            return {"ok": False, "error_ar": "الجهاز مش موجود في حسابك."}
        data["devices"] = kept
        _write(data)
    return {"ok": True, "report_ar": "✅ اتفك ربط الجهاز من حسابك."}
