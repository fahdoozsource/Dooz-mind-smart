"""ZiMiL v2.3.7 Modular Engine:
Permission-Gated Phone Actions, Voice/Text Intent Parser, Local Notes & Tasks.

Honest Android/Termux boundary:
- Notes & Tasks work 100% offline inside local SQLite (no OS permission needed).
- Opening apps/URLs, storage, mic, notifications, and clipboard use Termux:API
  (`pkg install termux-api` + Android Termux:API app) ONLY after one-time owner approval
  per permission scope.
- Destructive requests (delete/wipe/format) always require explicit confirmation.
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

PERMISSION_SCOPES: dict[str, dict[str, Any]] = {
    "notes_tasks": {
        "label": "الملاحظات والمهام المحلية (داخل Zimil)",
        "default": "granted",
        "binary": "",
        "setup_cmd": "مدمج بدون أي تثبيت",
        "why": "حفظ وقراءة وتعديل ملاحظاتك ومهامك أوفلاين.",
    },
    "apps_browser": {
        "label": "فتح التطبيقات والروابط والمتصفح",
        "default": "ask",
        "binary": "termux-open-url",
        "setup_cmd": "pkg install termux-api",
        "why": "فتح روابط المواقع والتطبيقات والبحث على المتصفح بأمرك.",
    },
    "storage": {
        "label": "الوصول لملفات الهاتف (قراءة وحفظ وتعديل)",
        "default": "ask",
        "binary": "termux-setup-storage",
        "setup_cmd": "termux-setup-storage",
        "why": "قراءة وحفظ الملفات داخل مجلد ~/storage/shared بعد إذنك مرة واحدة.",
    },
    "microphone": {
        "label": "الميكروفون والأوامر الصوتية",
        "default": "ask",
        "binary": "termux-speech-to-text",
        "setup_cmd": "pkg install termux-api",
        "why": "تحويل كلامك لصيغة تنفيذية مباشرة.",
    },
    "notifications": {
        "label": "الإشعارات والتذكيرات",
        "default": "ask",
        "binary": "termux-notification",
        "setup_cmd": "pkg install termux-api",
        "why": "إرسال تنبيهات للمهام والمواعيد على الهاتف.",
    },
    "clipboard": {
        "label": "الحافظة (نسخ ولصق سريع)",
        "default": "ask",
        "binary": "termux-clipboard-set",
        "setup_cmd": "pkg install termux-api",
        "why": "نسخ النصوص أو قراءتها بأمرك لتوفير وقتك.",
    },
    # Record 46 (owner): find HIS OWN device (where ZiMiL himself is
    # installed and permission was granted by that device's holder) —
    # the lawful "my phone was stolen/lost" case, on his own hardware.
    # Record 48 (owner): hands-free device control (camera / settings /
    # sound screens / torch) — one-time grant on THIS device by its holder.
    "device_control": {
        "label": "التحكم في إعدادات الجهاز والكاميرا بأوامر صوتية",
        "default": "ask",
        "binary": "am",
        "setup_cmd": "بيشتغل بمثبّت Termux الأساسي (أمر am) — من غيره بيفتح الرابط/الإعدادات يدويًا",
        "why": "فتح الكاميرا والإعدادات وشاشة الصوت والكشاف بأمرك الصوتي من أي مكان — بعد إذن مرة واحدة على الجهاز ده.",
    },
    "device_locator": {
        "label": "تحديد مكان جهازي (اللي زميل مثبت عليه بإذن صاحبه)",
        "default": "ask",
        "binary": "termux-location",
        "setup_cmd": "pkg install termux-api",
        "why": "معرفة مكان الجهاز اللي زميل شغال عليه عند فقدانه/سرقته — على أجهزتك إنت بس وبإذن مسبق مرة واحدة.",
    },
}

_APP_SHORTCUTS: list[tuple[tuple[str, ...], str, str]] = [
    (("يوتيوب", "youtube"), "YouTube", "https://www.youtube.com/"),
    (("جوجل", "google", "كروم", "chrome", "المتصفح"), "Google", "https://www.google.com/"),
    (("تليجرام", "تيليجرام", "telegram"), "Telegram", "https://web.telegram.org/"),
    (("واتساب", "واتس", "whatsapp"), "WhatsApp", "https://web.whatsapp.com/"),
    (("جيت هاب", "جيتهب", "github"), "GitHub", "https://github.com/"),
    (("خرائط", "خريطة", "maps", "ماب"), "Google Maps", "https://maps.google.com/"),
    (("جي ميل", "ايميل", "gmail"), "Gmail", "https://mail.google.com/"),
]

_DESTRUCTIVE_RE = re.compile(r"(?:\bdelete\b|\brm\b|\bformat\b|\bwipe\b|احذف|امسح|فرمت|ازالة|إزالة)", re.I)


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS phone_permissions (
                    owner_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ask',
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (owner_id, scope)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zimil_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'owner',
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS zimil_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'owner',
                    title TEXT NOT NULL,
                    due_hint TEXT NOT NULL DEFAULT '',
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
                """
            )


def list_phone_permissions(db_path: Path, owner_id: str = "owner") -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    uid = str(owner_id or "owner")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute("SELECT scope, status, updated_at FROM phone_permissions WHERE owner_id = ?", (uid,)).fetchall()
    saved = {r[0]: (r[1], int(r[2])) for r in rows}
    items: list[dict[str, Any]] = []
    for scope, meta in PERMISSION_SCOPES.items():
        status, updated_at = saved.get(scope, (meta["default"], 0))
        bin_name = meta["binary"]
        available = True if not bin_name else bool(shutil.which(bin_name))
        items.append(
            {
                "scope": scope,
                "label": meta["label"],
                "why": meta["why"],
                "status": status,
                "available": available,
                "binary": bin_name,
                "setup_cmd": meta["setup_cmd"],
                "updated_at": updated_at,
            }
        )
    return items


def get_permission_status(db_path: Path, owner_id: str, scope: str) -> str:
    if scope not in PERMISSION_SCOPES:
        return "denied"
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT status FROM phone_permissions WHERE owner_id = ? AND scope = ?",
            (str(owner_id or "owner"), scope),
        ).fetchone()
    return str(row[0]) if row else PERMISSION_SCOPES[scope]["default"]


def set_phone_permission(db_path: Path, owner_id: str, scope: str, status: str) -> dict[str, Any]:
    sc = str(scope or "").strip()
    st = str(status or "").strip().lower()
    if sc not in PERMISSION_SCOPES:
        raise ValueError("نوع الإذن غير معروف.")
    if st not in ("granted", "denied", "ask"):
        raise ValueError("حالة الإذن يجب أن تكون granted أو denied أو ask.")
    _ensure_tables(db_path)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO phone_permissions (owner_id, scope, status, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(owner_id, scope) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at
                """,
                (str(owner_id or "owner"), sc, st, now),
            )
    return {"ok": True, "scope": sc, "status": st, "permissions": list_phone_permissions(db_path, owner_id)}


def add_note(db_path: Path, owner_id: str, content: str, title: str = "") -> dict[str, Any]:
    body = str(content or "").strip()
    if not body:
        raise ValueError("اكتب محتوى الملاحظة أولاً.")
    ttl = str(title or "").strip() or body[:40]
    _ensure_tables(db_path)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO zimil_notes (owner_id, title, content, created_at) VALUES (?, ?, ?, ?)",
                (str(owner_id or "owner"), ttl[:120], body[:4000], now),
            )
            nid = int(cur.lastrowid)
    return {"id": nid, "title": ttl[:120], "content": body[:4000], "created_at": now}


def list_notes(db_path: Path, owner_id: str = "owner", query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    q = str(query or "").strip()
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM zimil_notes WHERE owner_id = ? AND (title LIKE ? OR content LIKE ?) ORDER BY id DESC LIMIT ?",
                (str(owner_id or "owner"), like, like, max(1, min(200, int(limit)))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM zimil_notes WHERE owner_id = ? ORDER BY id DESC LIMIT ?",
                (str(owner_id or "owner"), max(1, min(200, int(limit)))),
            ).fetchall()
    return [{"id": r[0], "title": r[1], "content": r[2], "created_at": r[3]} for r in rows]


def delete_note(db_path: Path, owner_id: str, note_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM zimil_notes WHERE id = ? AND owner_id = ?", (int(note_id), str(owner_id or "owner")))
            return cur.rowcount > 0


def add_task(db_path: Path, owner_id: str, title: str, due_hint: str = "") -> dict[str, Any]:
    ttl = str(title or "").strip()
    if not ttl:
        raise ValueError("اكتب اسم المهمة أولاً.")
    _ensure_tables(db_path)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO zimil_tasks (owner_id, title, due_hint, done, created_at) VALUES (?, ?, ?, 0, ?)",
                (str(owner_id or "owner"), ttl[:200], str(due_hint or "")[:80], now),
            )
            tid = int(cur.lastrowid)
    return {"id": tid, "title": ttl[:200], "due_hint": str(due_hint or "")[:80], "done": False, "created_at": now}


def list_tasks(db_path: Path, owner_id: str = "owner", limit: int = 80) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, title, due_hint, done, created_at FROM zimil_tasks WHERE owner_id = ? ORDER BY done ASC, id DESC LIMIT ?",
            (str(owner_id or "owner"), max(1, min(200, int(limit)))),
        ).fetchall()
    return [{"id": r[0], "title": r[1], "due_hint": r[2], "done": bool(r[3]), "created_at": r[4]} for r in rows]


def toggle_task(db_path: Path, owner_id: str, task_id: int, done: bool | None = None) -> dict[str, Any] | None:
    _ensure_tables(db_path)
    uid = str(owner_id or "owner")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute("SELECT id, title, due_hint, done, created_at FROM zimil_tasks WHERE id = ? AND owner_id = ?", (int(task_id), uid)).fetchone()
        if not row:
            return None
        new_done = (not bool(row[3])) if done is None else bool(done)
        with conn:
            conn.execute("UPDATE zimil_tasks SET done = ? WHERE id = ? AND owner_id = ?", (1 if new_done else 0, int(task_id), uid))
    return {"id": row[0], "title": row[1], "due_hint": row[2], "done": new_done, "created_at": row[4]}


def delete_task(db_path: Path, owner_id: str, task_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM zimil_tasks WHERE id = ? AND owner_id = ?", (int(task_id), str(owner_id or "owner")))
            return cur.rowcount > 0


def locate_my_device(db_path: Path, owner_id: str = "owner", *,
                     runner: Any = None) -> dict[str, Any]:
    """Record 46: locate THIS device (ZiMiL runs here, holder granted the
    device_locator permission once) — for the owner's own lost/stolen
    phone case. Never reaches a device ZiMiL is not installed on."""
    import shutil as _sh
    import subprocess as _sp

    status = get_permission_status(db_path, owner_id, "device_locator")
    if status != "granted":
        return {"ok": False, "stage": "needs_permission",
                "report_ar": ("الجهاز ده ما ادّاش إذن تحديد المكان لزميل بعد — من إعدادات "
                              "الأذونات في زميل فعّل «تحديد مكان جهازي» مرة واحدة على الجهاز ده، "
                              "وبعدها أقدر ألاقيهولك فورًا لو ضاع/اتسرق (على أجهزتك إنت بس).")}
    binary = _sh.which("termux-location")
    if not binary and runner is None:
        return {"ok": False, "stage": "no_binary",
                "report_ar": "أداة المكان (termux-location) مش موجودة على الجهاز — ثبّتها مرة واحدة بـ: pkg install termux-api"}
    try:
        run = runner or (lambda: _sp.run([binary, "-p", "network"], capture_output=True, text=True, timeout=30))
        res = run()
        payload = json.loads(str(getattr(res, "stdout", "") or "{}"))
    except Exception as exc:
        return {"ok": False, "stage": "failed",
                "report_ar": f"ما قدرتش أحدد المكان دلوقتي ({type(exc).__name__}) — فعّل GPS/النت على الجهاز وحاول تاني."}
    lat, lon = payload.get("latitude"), payload.get("longitude")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return {"ok": False, "stage": "no_fix",
                "report_ar": "الجهاز ما رجّعش إحداثيات دلوقتي — جرّب تاني بعد ثواني أو من مكان مفتوح."}
    return {"ok": True, "latitude": lat, "longitude": lon,
            "accuracy_m": payload.get("accuracy"),
            "maps_url": f"https://maps.google.com/?q={lat},{lon}",
            "report_ar": f"📍 الجهاز هنا: خط عرض {lat}، خط طول {lon} — افتح الخريطة: https://maps.google.com/?q={lat},{lon}"}


def _try_open_url(url: str) -> dict[str, Any]:
    if not url.startswith("https://"):
        return {"opened": False, "error": "مسموح بروابط https:// فقط للأمان."}
    opener = shutil.which("termux-open-url")
    if not opener:
        return {"opened": False, "url": url, "note": "افتح الرابط مباشرة — أو ثبّت pkg install termux-api على الهاتف."}
    try:
        subprocess.run([opener, url], timeout=5, check=False)
        return {"opened": True, "url": url}
    except Exception as exc:
        return {"opened": False, "url": url, "error": str(exc)[:120]}


def _try_am_intent(action: str, *, data: str = "", dry_run: bool = False) -> dict[str, Any]:
    """Record 48: fire an Android intent (camera/settings/sound screens)
    via Termux's `am`. Honest fallback when `am` is unavailable."""
    if dry_run:
        return {"opened": False, "dry_run": True, "action": action}
    am = shutil.which("am")
    if not am:
        return {"opened": False, "note": "أمر am مش متاح في البيئة دي — افتح الشاشة دي يدويًا من تليفونك."}
    cmd = [am, "start", "-a", action]
    if data:
        cmd += ["-d", data]
    try:
        subprocess.run(cmd, timeout=8, check=False, capture_output=True)
        return {"opened": True, "action": action}
    except Exception as exc:
        return {"opened": False, "error": str(exc)[:120]}


def _sp_run(binary: str) -> bool:
    try:
        subprocess.run([binary, str(Path.home() / "zimil_cam.jpg")], timeout=20, check=False, capture_output=True)
        return True
    except Exception:
        return False


def _need_perm_reply(scope: str, action_preview: str) -> dict[str, Any]:
    meta = PERMISSION_SCOPES[scope]
    return {
        "ok": True,
        "executed": False,
        "needs_permission": True,
        "scope": scope,
        "scope_label": meta["label"],
        "setup_cmd": meta["setup_cmd"],
        "prompt_ar": f"الطلب ده محتاج إذن «{meta['label']}» مرة واحدة بس ({meta['why']}). توافق أسمح بيه للطلبات الجاية؟",
        "pending_action": action_preview,
    }


def execute_phone_intent(db_path: Path, owner_id: str, text: str, dry_run: bool = False) -> dict[str, Any]:
    """Parse a natural Arabic/English voice/text command and execute safely with one-time permission gates."""
    raw = str(text or "").strip()
    if not raw:
        return {"ok": False, "error": "اكتب أو قل طلبك أولاً."}
    low = raw.lower()

    if _DESTRUCTIVE_RE.search(raw):
        return {
            "ok": True,
            "executed": False,
            "needs_confirmation": True,
            "message": "⚠️ الطلب ده فيه حذف/تغيير حساس — لتأمين ملفاتك لازم تأكد بنفسك من زر الحذف جوه القائمة.",
        }

    # 1) Create note
    m_note = re.match(r"^(?:اعمل|اكتب|سجل|سجّل|ضيف|حفظ|احفظ)?\s*(?:ملاحظة|ملاحظه|نوت|note)\s*[:\-]?\s*(.+)$", raw, re.I)
    if m_note:
        content = m_note.group(1).strip()
        if dry_run:
            return {"ok": True, "executed": False, "action": "add_note", "content": content}
        saved = add_note(db_path, owner_id, content)
        return {"ok": True, "executed": True, "action": "add_note", "item": saved, "message": f"✅ تم حفظ الملاحظة: {saved['title']}"}

    # 2) Create task / reminder
    m_task = re.match(r"^(?:اعمل|ضيف|أضف|سجل|سجّل|فكرني\s*(?:ب|ان)?|ذكرني\s*(?:ب)?|task|todo)\s*(?:مهمة|مهمه)?\s*[:\-]?\s*(.+)$", raw, re.I)
    if m_task and any(k in low for k in ("مهمة", "مهمه", "فكرني", "ذكرني", "task", "todo")):
        ttl = m_task.group(1).strip()
        if dry_run:
            return {"ok": True, "executed": False, "action": "add_task", "title": ttl}
        saved = add_task(db_path, owner_id, ttl)
        return {"ok": True, "executed": True, "action": "add_task", "item": saved, "message": f"✅ تم إضافة المهمة: {saved['title']}"}

    # 3) Search local notes / show tasks
    m_sn = re.match(r"^(?:ابحث|دور|فتش)\s*(?:في|فى)\s*(?:ملاحظات[يى]|الملاحظات|notes)\s*(?:عن)?\s*(.*)$", raw, re.I)
    if m_sn:
        q = m_sn.group(1).strip()
        hits = list_notes(db_path, owner_id, query=q)
        return {"ok": True, "executed": True, "action": "search_notes", "items": hits, "message": f"لقيت {len(hits)} ملاحظة مطابقة."}

    if any(k in low for k in ("وريني مهامي", "المهام", "list tasks", "show tasks")):
        tasks = list_tasks(db_path, owner_id)
        return {"ok": True, "executed": True, "action": "list_tasks", "items": tasks, "message": f"عندك {len(tasks)} مهمة حالياً."}

    # 4b) Record 48 (owner): platform searches by voice — YouTube /
    # Facebook groups / TikTok — without touching the phone.
    _platforms = [
        (("يوتيوب", "youtube"), "يوتيوب",
         lambda q: "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)),
        (("فيسبوك", "فيس بوك", "facebook"), "فيسبوك (جروبات)",
         lambda q: "https://www.facebook.com/search/groups/?q=" + urllib.parse.quote(q)),
        (("تيك توك", "تيكتوك", "tiktok"), "تيك توك",
         lambda q: "https://www.tiktok.com/search?q=" + urllib.parse.quote(q)),
    ]
    for _keys, _pname, _mk in _platforms:
        if any(k in low for k in _keys) and any(k in low for k in ("دور", "ابحث", "سرش", "هات", "شوف", "اعرض", "عن")):
            _q = re.sub(r".*?(?:عن|حول|بخصوص)\s+", "", raw, flags=re.I).strip()
            _q = re.sub(r"^(?:افتح|شغل|دور|ابحث|سرش|هات|في|على)\s+", "", _q, flags=re.I).strip()
            _q = re.sub(r"\s*(?:في|على)\s*(?:" + "|".join(_keys) + r")\s*$", "", _q, flags=re.I).strip()
            if _q:
                if get_permission_status(db_path, owner_id, "apps_browser") != "granted":
                    return _need_perm_reply("apps_browser", f"البحث في {_pname} عن: {_q}")
                _url = _mk(_q)
                _opened = {"opened": False, "url": _url} if dry_run else _try_open_url(_url)
                return {"ok": True, "executed": True, "action": "platform_search",
                        "platform": _pname, "query": _q, "url": _url, "open_result": _opened,
                        "message": f"🔎 بدوّر في {_pname} عن «{_q}» وفتحتهولك على الجهاز."}

    # 4) Web search on browser (one-time apps_browser permission!)
    m_ws = re.match(r"^(?:ابحث|دور|سرش|search)\s*(?:في\s*(?:جوجل|النت|المتصفح|google)|عن)?\s+(.+)$", raw, re.I)
    if m_ws:
        q = m_ws.group(1).strip()
        url = "https://www.google.com/search?q=" + urllib.parse.quote(q)
        if get_permission_status(db_path, owner_id, "apps_browser") != "granted":
            return _need_perm_reply("apps_browser", f"بحث في المتصفح عن: {q}")
        opened = {"opened": False, "url": url} if dry_run else _try_open_url(url)
        return {"ok": True, "executed": True, "action": "web_search", "url": url, "open_result": opened, "message": f"🔎 جاهز للبحث عن «{q}»."}

    # 4c) Record 48: sound control by voice (silent / ringtone screens) —
    # Android asks YOUR tap for the actual switch (notification policy);
    # ZiMiL opens the exact screen and stays listening to guide you.
    if any(k in low for k in ("صامت", "كتم", "اسكت التليفون", "سايلنت")) or \
            any(k in low for k in ("غير النغمه", "غير النغمة", "شغل نغمه", "شغل نغمة", "نغمات")):
        if get_permission_status(db_path, owner_id, "device_control") != "granted":
            return _need_perm_reply("device_control", "فتح إعدادات الصوت للتحكم في النغمة/الصامت")
        _res = _try_am_intent("android.settings.SOUND_SETTINGS", dry_run=dry_run)
        _silent = any(k in low for k in ("صامت", "كتم", "سايلنت"))
        return {"ok": True, "executed": True, "action": "sound_settings", "intent": _res,
                "message": ("🔇 فتحتلك إعدادات الصوت على الجهاز — اختر «صامت» من هناك بلمسة واحدة (أندرويد بيطلب لمستك أنت في الاختيار ده)، وأنا أفضل سامعك لو احتاجت حاجة."
                            if _silent else
                            "🎵 فتحتلك شاشة النغمات — جرّب النغمات واحدة واحدة، ولو قلتلي «اللي بعدها» أو «دي» هفهمك أنت وصلت لفين؛ الاختيار النهائي بلمستك أنت لحماية جهازك.")}

    # 4d) Record 48: camera / settings / torch by voice (holder's device,
    # one-time device_control grant).
    if any(k in low for k in ("افتح الكاميرا", "شغل الكاميرا", "الكاميرا")) and \
            not any(k in low for k in ("ابحث", "دور")):
        if get_permission_status(db_path, owner_id, "device_control") != "granted":
            return _need_perm_reply("device_control", "فتح الكاميرا")
        _res = _try_am_intent("android.media.action.IMAGE_CAPTURE", dry_run=dry_run)
        return {"ok": True, "executed": True, "action": "open_camera", "intent": _res,
                "message": "📷 فتحت الكاميرا على الجهاز — صوّر اللي عاوز توريني إياه وهشوفه وأحلله معاك."}
    if any(k in low for k in ("خد صورة", "خود صورة", "صورني", "التقط صورة")):
        if get_permission_status(db_path, owner_id, "device_control") != "granted":
            return _need_perm_reply("device_control", "التقاط صورة")
        _tcam = shutil.which("termux-camera-photo")
        _res = ({"opened": True, "note": "التقطت صورة وحفظتها"} if (_tcam and not dry_run and _sp_run(_tcam)) else
                _try_am_intent("android.media.action.IMAGE_CAPTURE", dry_run=dry_run))
        return {"ok": True, "executed": True, "action": "take_photo", "intent": _res,
                "message": "📸 تمام — خدت الصورة/فتحت الكاميرا. قولي بعدها «حلل الصورة» وأنا أبص عليها معاك."}
    if any(k in low for k in ("افتح الإعدادات", "افتح الاعدادات", "إعدادات التليفون")):
        if get_permission_status(db_path, owner_id, "device_control") != "granted":
            return _need_perm_reply("device_control", "فتح إعدادات الجهاز")
        _res = _try_am_intent("android.settings.SETTINGS", dry_run=dry_run)
        return {"ok": True, "executed": True, "action": "open_settings", "intent": _res,
                "message": "⚙️ فتحت إعدادات الجهاز — أنا سامعك، قولّي بتدور على إيه وأوجّهك خطوة بخطوة."}
    if any(k in low for k in ("الكشاف", "الكشافه")):
        if get_permission_status(db_path, owner_id, "device_control") != "granted":
            return _need_perm_reply("device_control", "الكشاف")
        _torch = shutil.which("termux-torch")
        if _torch and not dry_run:
            try:
                subprocess.run([_torch, "on"], timeout=5, check=False, capture_output=True)
                _res = {"opened": True}
            except Exception as exc:
                _res = {"opened": False, "error": str(exc)[:120]}
        else:
            _res = {"opened": False, "note": "أداة الكشاف (termux-torch من Termux:API) مش موجودة — ثبّت termux-api من متجر Termux."}
        return {"ok": True, "executed": True, "action": "torch", "intent": _res,
                "message": "🔦 شغّلت الكشاف. قول «اطفي الكشاف» وأنا أقفله."}
    if "اطفي الكشاف" in low or "اطفى الكشاف" in low or "اقفل الكشاف" in low:
        _torch = shutil.which("termux-torch")
        if _torch and not dry_run:
            try:
                subprocess.run([_torch, "off"], timeout=5, check=False, capture_output=True)
            except Exception:
                pass
        return {"ok": True, "executed": True, "action": "torch_off",
                "message": "🔦 قفلت الكشاف."}


    if any(k in low for k in ("افتح", "شغل", "open ")):
        for keys, name, url in _APP_SHORTCUTS:
            if any(k in low for k in keys):
                if get_permission_status(db_path, owner_id, "apps_browser") != "granted":
                    return _need_perm_reply("apps_browser", f"فتح {name}")
                opened = {"opened": False, "url": url} if dry_run else _try_open_url(url)
                return {"ok": True, "executed": True, "action": "open_app", "app": name, "url": url, "open_result": opened, "message": f"🚀 فتح {name}: {url}"}

    # 6) Save file / storage hint (one-time storage permission!)
    if any(k in low for k in ("ملفات الهاتف", "ذاكرة الهاتف", "حفظ ملف", "عدل ملف", "shared storage")):
        if get_permission_status(db_path, owner_id, "storage") != "granted":
            return _need_perm_reply("storage", "الوصول الآمن لمجلد ~/storage/shared")
        return {
            "ok": True,
            "executed": True,
            "action": "storage_ready",
            "message": "📁 إذن ملفات الهاتف مفعّل! استخدم ~/storage/shared أو ارفع الملف من زر + في Zimil.",
        }

    return {
        "ok": True,
        "executed": False,
        "action": "unmatched",
        "message": "مفهوم! لو قصدك أمر هاتف جرّب مثل: «اعمل ملاحظة ...» أو «ضيف مهمة ...» أو «افتح يوتيوب» أو «ابحث في جوجل عن ...».",
    }
