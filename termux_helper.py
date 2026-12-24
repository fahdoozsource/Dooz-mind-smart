"""ZiMiL v2.4.2 Termux Error Explainer (`termux_helper.py`):
Turns confusing Termux / Python / Git / Telegram errors into crisp, beginner-friendly
Egyptian Arabic guidance: (1) الغلط فين؟ (2) السبب ببساطة (3) الحل خطوة بخطوة.
"""

from __future__ import annotations

_PATTERNS: list[tuple[tuple[str, ...], str, str, list[str]]] = [
    (
        ("does not resolve", "temporary failure in name resolution", "resolve host"),
        "DNS شبكة الموبايل لسه مش شايف رابط النفق المؤقت",
        "روابط trycloudflare.com الجديدة بتاخد 5–15 ثانية عشان تسمّع في DNS، أو بعض شبكات الموبايل بتعطّلها.",
        ["شغّل: dooz tg-poll (بدون نفق نهائياً وبيشتغل على أي شبكة!)", "أو استنى 15 ثانية وجرّب: dooz tg-hook"],
    ),
    (
        ("modulenotfounderror", "no module named"),
        "ملف بايثون أو مكتبة ناقصة",
        "مجلد التشغيل مش مظبوط أو آخر تحديث لسه ما اتسحبش.",
        ["شغّل: cd ~/zimil", "وبعدين: git pull origin main", "وبعدين: dooz update"],
    ),
    (
        ("address already in use", "errno 98"),
        "السيرفر شغّال بالفعل على نفس البورت (8080)",
        "في نسخة قديمة من ZiMiL لسه مفتوحة في الخلفية.",
        ["شغّل: dooz stop", "وبعدين: dooz restart"],
    ),
    (
        ("permission denied", "eacces"),
        "مفيش صلاحية تشغيل للملف",
        "السكربت محتاج علامة executable (+x) أو بتحاول تكتب برّه ~/zimil.",
        ["شغّل: chmod +x ~/zimil/scripts/*.sh ~/zimil/scripts/*.py"],
    ),
    (
        ("telegram_bot_token", "unauthorized", "401"),
        "توكن بوت تيليجرام ناقص أو اتغيّر",
        "ملف .env مفهوش TELEGRAM_BOT_TOKEN أو التوكن اتمسح من BotFather.",
        ["شغّل: dooz key set TELEGRAM_BOT_TOKEN", "وبعدين: dooz restart"],
    ),
    (
        ("unable to locate package sqlite3", "package sqlite3"),
        "في Termux اسم الحزمة sqlite مش sqlite3!",
        "مستودعات Termux بتسمي أداة SQLite باسم sqlite فقط (وكمان بايثون أصلاً فيه مكتبة sqlite3 جاهزة مدمجة من غير تثبيت!).",
        ["شغّل: pkg install -y sqlite", "وللتأكد: sqlite3 --version"],
    ),
    (
        ("no command zimil found", "zimil: command not found"),
        "اختصار zimil لسه ما اتثبتش في Termux",
        "التحديث الجديد ما اتسحبش لسه أو ما شغّلتش سكربت التثبيت عشان يعمل رابط zimil بجانب dooz.",
        ["شغّل: cd ~/zimil && git pull origin main && bash scripts/install_termux.sh", "وبعدين جرّب: zimil logo"],
    ),
    (
        ("merge conflict", "your local changes would be overwritten"),
        "في تعديل محلي متعارض مع تحديث GitHub",
        "أنت أو سكربت عدّل نفس الملف محلياً قبل git pull.",
        ["شغّل: git status (شوف الملف)", "أو لو عايز تسحب النسخة الرسمية فقط: git stash && git pull origin main"],
    ),
]


def explain_termux_error(raw_error: str) -> dict[str, object]:
    """Return simple Arabic explanation (where / why / steps) for any pasted Termux error."""
    low = str(raw_error or "").lower()
    for keys, where, why, steps in _PATTERNS:
        if any(k in low for k in keys):
            return {"ok": True, "matched": True, "where": where, "why": why, "steps": steps}
    return {
        "ok": True,
        "matched": False,
        "where": "خطأ غير معروف تلقائياً",
        "why": "محتاج نشوف السطر اللي فيه كلمة Error أو Traceback بالكامل.",
        "steps": ["انسخ آخر 10 سطور من شاشة Termux وابعتها لـ ZiMiL وهيقولك الغلط فين والحل فوراً."],
    }
