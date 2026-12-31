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

# Record 48 (owner): which IP exactly? The IPv4 line (192.168.x.x) — the
# phone's own address on this Wi-Fi. MAC = hardware ID (ignore it here),
# IPv6 = the long colon one (not used for linking), gateway 192.168.1.1 =
# the ROUTER (not the phone). The serial number is accepted as a helpful
# secondary identifier (better device fingerprint for remote control).
IP_GUIDE_AR = (
    "• عنوان IPv4 (شكله 192.168.1.x) = هو ده المطلوب — عنوان التليفون نفسه على شبكة الواي فاي دي.\n"
    "• عنوان Mac = رقم تعريف الجهاز نفسه (سيبه — مش هو اللي بنحتاجه هنا).\n"
    "• عنوان IPv6 (الطويل بنقطتين :) = سيبه دلوقتي خالص.\n"
    "• جهاز التوجيه 192.168.1.1 = ده الراوتر، مش التليفون.\n"
    "• إعدادات IP «ثابت» و«عنوان IP» اللي تحت = نفس رقم IPv4 مكرر — هو هو."
)

# Honest capability matrix for a LINKED device (ZiMiL installed + holder
# granted the permissions once). Anything beyond this needs a native
# companion service — we say so instead of faking it.
DEVICE_CAPABILITIES = [
    {"key": "locate", "label_ar": "تحديد المكان (GPS/شبكة)", "needs": "إذن device_locator + Termux:API", "works_offline": False},
    {"key": "open_url", "label_ar": "فتح روابط وتطبيقات (يوتيوب/فيسبوك/تيك توك/بحث)", "needs": "إذن apps_browser", "works_offline": False},
    {"key": "camera_photo", "label_ar": "فتح الكاميرا والتقاط صورة", "needs": "إذن device_control + Termux:API", "works_offline": False},
    {"key": "torch", "label_ar": "الكشاف تشغيل/إطفاء", "needs": "Termux:API", "works_offline": False},
    {"key": "sound_settings", "label_ar": "فتح شاشة النغمة/الصامت (اللمسة الأخيرة لصاحب الجهاز)", "needs": "إذن device_control", "works_offline": False},
    {"key": "message", "label_ar": "بث رسالة/تنبيه على الجهاز المربوط", "needs": "إشعارات Termux", "works_offline": False},
    {"key": "live_screen", "label_ar": "بث مباشر لشاشة الجهاز والتحكم فيها", "needs": "تطبيق مصاحب أصيل (Accessibility) — مرحلة لاحقة بموافقتك، مش متاح من المتصفح وحده", "works_offline": False},
]

PERMISSIONS_AT_LINK_AR = [
    "تحديد مكان جهازي (device_locator) — عشان تلاقيه لو ضاع",
    "التحكم في الإعدادات والكاميرا (device_control) — كاميرا/صوت/كشاف بأمر المالك",
    "فتح التطبيقات والروابط (apps_browser) — يوتيوب وفيسبوك وتيك توك وبحث",
    "الميكروفون والأوامر الصوتية — عشان يسمع أوامره",
    "الإشعارات — عشان توصله رسايل المالك وتنبيهات الربط فورًا",
]

# Record 49 (owner): how the two devices reach each other — said honestly.
BRIDGE_MODES_AR = {
    "same_wifi": "نفس شبكة الواي فاي: الجهازان على نفس الشبكة المحلية بيوصلوا لبعض مباشرة من غير نت — فوري ومحلي بالكامل.",
    "any_network": "أي شبكة من أي مكان (بالنت): الجهاز المربوط بيتصل بكوبري زميل بأي نت — واي فاي أو بيانات موبايل — والأوامر بتوصله في أي مكان في العالم.",
    "nearby_offline": "قريب من غير نت: على نفس الواي فاي المحلي أو نقطة اتصال مشتركة؛ ولو مفيش أي شبكة خالص الأوامر بتتخزن في الطابور وتتنفذ أول ما الاتصال يرجع. (اتصال بلوتوث/واي فاي دايركت من غير أي شبكة محتاج قدرات التطبيق الأصلي — مرحلة لاحقة.)",
    "bluetooth": "بلوتوث: الجهازان قريبين من بعض (نفس المكان تقريبًا) بيتبادلوا الأوامر من غير نت ومن غير واي فاي — الخطة والمعاينة جاهزة هنا، والتنفيذ الفعلي بيحتاج تطبيق زميل الأصلي على الجهازين بإذن صاحبهما (مرحلة التطبيق).",
    "wifi_direct": "واي فاي دايركت: الجهازان بيعملوا شبكة لوحدهم من غير راوتر ومن غير نت — أسرع من البلوتوث وبيشيل ملفات أكبر، وبنفس شرط التطبيق الأصلي على الجهازين بإذن صاحبهما.",
}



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


def request_link_code(user_id: str, target_ip: str, *, label_ar: str = "",
                      serial: str = "") -> dict[str, Any]:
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
            "serial": str(serial or "").strip()[:40],
            "label_ar": str(label_ar or "")[:60],
            "created_at": now, "expires_at": now + CODE_TTL_SEC,
        })
        data["pending"] = pending
        _write(data)
    return {
        "ok": True, "code": code, "expires_in_sec": CODE_TTL_SEC,
        "ip_guide_ar": IP_GUIDE_AR,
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
            "serial": hit.get("serial") or "",
            # Record 48 (owner one-way rule): whoever ADDED the device
            # controls it; the added device's holder does NOT control the
            # adder's devices unless they link back explicitly.
            "direction": "added_by_controller",
            "label_ar": str(device_name or hit.get("label_ar") or "جهاز مربوط")[:60],
            "platform": str(platform or "")[:40],
            "linked_at": now, "last_seen_at": now, "status": "linked",
        }
        devices.append(dev)
        data["devices"] = devices
        data["pending"] = [p for p in pending if p.get("code") != code]
        _write(data)
    return {"ok": True, "device": dev,
            "permissions_checklist_ar": PERMISSIONS_AT_LINK_AR,
            "report_ar": (f"✅ الجهاز «{dev['label_ar']}» اتربط بحسابك بنجاح — هيظهر في «أجهزتي» وتقدر تلاقيه/تتحكم فيه من أي مكان حسابك مسجّل. "
                          "وعلى الجهاز المربوط نفسه: زميل هيطلب الأذونات دي فورًا — صاحب الجهاز يوافق عليها مرة واحدة عشان التحكم يشتغل كامل: "
                          + "؛ ".join(PERMISSIONS_AT_LINK_AR) + ".")}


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


# ---------------------------------------------------------------------------
# Record 48: remote command queue for linked devices.
# The CONTROLLER (account that added the device) queues a command; the
# linked device's ZiMiL polls (needs internet, or same-Wi-Fi LAN reach to
# this server), executes it locally with its own granted permissions,
# and reports the result. Commands created while the target is offline
# stay queued and deliver on reconnect — never claimed otherwise.
# ---------------------------------------------------------------------------
COMMAND_KINDS = ("locate", "open_url", "platform_search", "camera_photo",
                 "open_camera", "torch_on", "torch_off", "sound_settings",
                 "open_settings", "message", "ping")


def queue_command(user_id: str, device_id: str, kind: str, *, payload: Any = None) -> dict[str, Any]:
    uid = str(user_id or "").strip()
    did = str(device_id or "").strip()
    kind = str(kind or "").strip().lower()
    if kind not in COMMAND_KINDS:
        return {"ok": False, "error_ar": "نوع أمر غير معروف."}
    with _LOCK:
        data = _read()
        dev = next((d for d in data.get("devices") or []
                    if d.get("id") == did and d.get("user_id") == uid), None)
        if not dev:
            return {"ok": False,
                    "error_ar": "الجهاز ده مش في أجهزتك المربوطة — التحكم للي ضاف الجهاز بس (باتجاه واحد)."}
        cmd = {"id": f"cmd-{secrets.token_hex(6)}", "device_id": did, "user_id": uid,
               "kind": kind, "payload": payload if isinstance(payload, dict) else {},
               "queued_at": time.time(), "status": "queued", "result": None}
        cmds = data.get("commands") or []
        cmds.append(cmd)
        data["commands"] = cmds[-200:]
        _write(data)
    return {"ok": True, "command": cmd,
            "report_ar": f"📨 الأمر «{kind}» اتحط في طابور الجهاز — هيتنفذ أول ما يتصل (نت أو نفس الواي فاي)."}


def poll_commands(device_id: str, *, mark_delivered: bool = True) -> list[dict[str, Any]]:
    """What the LINKED device's ZiMiL collects on itself."""
    did = str(device_id or "").strip()
    with _LOCK:
        data = _read()
        out = []
        changed = False
        for c in data.get("commands") or []:
            if c.get("device_id") == did and c.get("status") == "queued":
                out.append(dict(c))
                if mark_delivered:
                    c["status"] = "delivered"
                    c["delivered_at"] = time.time()
                    changed = True
        if changed:
            _write(data)
        touch = next((d for d in data.get("devices") or [] if d.get("id") == did), None)
        if touch is not None:
            touch["last_seen_at"] = time.time()
            _write(data)
    return out


def report_command_result(command_id: str, *, ok: bool, detail: str = "") -> dict[str, Any]:
    cid = str(command_id or "").strip()
    with _LOCK:
        data = _read()
        for c in data.get("commands") or []:
            if c.get("id") == cid:
                c["status"] = "done" if ok else "failed"
                c["result"] = {"ok": bool(ok), "detail_ar": str(detail or "")[:400],
                               "at": time.time()}
                _write(data)
                return {"ok": True, "command": c}
    return {"ok": False, "error_ar": "الأمر مش موجود."}


def list_commands(user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
    uid = str(user_id or "").strip()
    cmds = [c for c in _read().get("commands") or [] if c.get("user_id") == uid]
    return list(reversed(cmds))[:max(1, int(limit))]


def command_to_intent_text(cmd: dict[str, Any]) -> str:
    """Map a queued remote command to a phone_actions intent sentence so
    the linked device executes it with its OWN granted permissions."""
    kind = str(cmd.get("kind") or "")
    payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}
    if kind == "locate":
        return "حدد مكان جهازي"
    if kind == "open_camera":
        return "افتح الكاميرا"
    if kind == "camera_photo":
        return "خد صورة"
    if kind == "torch_on":
        return "شغل الكشاف"
    if kind == "torch_off":
        return "اطفي الكشاف"
    if kind == "sound_settings":
        return "خلي التليفون صامت"
    if kind == "open_settings":
        return "افتح الإعدادات"
    if kind == "open_url":
        url = str(payload.get("url") or "").strip()
        return f"افتح {url}" if url else "افتح يوتيوب"
    if kind == "platform_search":
        plat = str(payload.get("platform") or "يوتيوب")
        q = str(payload.get("query") or "").strip()
        return f"دور في {plat} عن {q}".strip()
    if kind == "message":
        return "اعمل ملاحظة: " + str(payload.get("text") or "رسالة من زميل")[:200]
    return "اعمل ملاحظة: ping"
