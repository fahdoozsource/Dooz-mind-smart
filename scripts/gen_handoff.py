#!/usr/bin/env python3
"""Generate an always-fresh, secret-free `HANDOFF_PROMPT.md` from live ZiMiL repo state.

So if Fahd opens a brand-new conversation (Arena or anywhere else), pasting `HANDOFF_PROMPT.md`
gives the next assistant 100% accurate project details without breaking a single rule or file.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _git_info() -> tuple[str, str]:
    try:
        br = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
        sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
        return br, sha
    except Exception:
        return "arena/b2e7a0ed-dooz-mind-smart", "unknown"


def _env_key_names() -> list[str]:
    env_ex = ROOT / ".env.example"
    if not env_ex.is_file():
        return []
    names: list[str] = []
    for line in env_ex.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*([A-Z][A-Z0-9_]+)\s*=", line)
        if m:
            names.append(m.group(1))
    return names


def _api_routes() -> list[str]:
    routes: set[str] = set()
    for fname in ("v260_routes.py", "v250_routes.py", "web_routes_hub.py", "web_app.py"):
        p = ROOT / fname
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8")
        for m in re.finditer(r'path\s*==\s*"(/api/[^"]+)"', txt):
            routes.add(m.group(1))
    return sorted(routes)


# File-by-file notes: what each living file is for + who may touch it (v2.4.8 FILE_NOTES).
FILE_NOTES: list[tuple[str, str]] = [
    ("agent.py", "وكيل CLI محلي — تنفيذ أوامر شيل بحماية: denylist + رفض محارف الحقن + shlex/shell=False + تأكيد يدوي."),
    ("agents.py", "سجل الـ16 وكيلاً الرسمي (AGENT_ROSTER) + توزيع المهام — المصدر الوحيد لعدد الوكلاء وأسمائهم."),
    ("logic_brain.py", "منطق الاستدلال والتحقق من التعارضات المنطقية."),
    ("decision_lab.py", "مصفوفة/سجل القرارات مع التراجع (undo) وتسجيل الأسباب."),
    ("knowledge_tools.py", "أدوات المعرفة: بحث/استرجاع/تدقيق الدرس الموثّق."),
    ("sync_reminders.py", "مزامنة التذكيرات بين القنوات (تقويم ICS + تنبيهات)."),
    ("provider_health.py", "صحة المزودات الحية + مؤشرات مثل telegram_secret_set + تسجيل الاستدعاءات."),
    ("self_eval.py", "التقييم الذاتي لجودة الردود وشارة الثقة."),
    ("smart_router.py", "توجيه سريع للموديل المناسب حسب نوع الطلب."),
    ("memory_linker.py", "ربط الدروس والذكريات ببعضها (رسوم معرفة)."),
    ("memory_fts.py", "بحث نصي كامل FTS5 داخل SQLite (صفر API)."),
    ("cross_verify.py", "تحقق مزدوج من المعلومات قبل التسليم."),
    ("study_coach.py", "كوتش المذاكرة وبطاقات المراجعة."),
    ("music_studio.py", "استوديو الأغاني مرحلتين (موزّع #16): مسودة ← موافقة ← إنتاج + Colab .ipynb."),
    ("goal_radar.py", "أولويات اليوم والأهداف اليومية."),
    ("accuracy_guard.py", "مقياس صدق المعلومات + قواعد التصحيح الدائمة (dooz rules)."),
    ("privacy_shield.py", "درع الخصوصية: عزل غير المالك + تنظيف الردود + كشف تسريب الأسرار — لا يُفكّك أبداً."),
    ("security_sentinel.py", "سجل صدّ الاحتيال والهندسة الاجتماعية والاختبارات الأمنية."),
    ("conversation_memory.py", "ذاكرة المحادثة المؤقتة + تأكيدات الأفعال المؤجلة."),
    ("deep_thinker.py", "وضع التفكير المتأني متعدد الجولات."),
    ("offline_vault.py", "ڤولت الإجابات المؤكدة أوفلاين (JSONL) + ملخصات ما قبل الحذف — يُقرأ ولا يُهمل."),
    ("termux_helper.py", "شرح أخطاء Termux بالعربية (الغلط/السبب/الحل) + صندوق الأخطاء."),
    ("greeting_engine.py", "محرك الترحيب: ترحيب واحد فقط في أول رسالة/بعد /reset — بلا تكرار."),
    ("agent_arena.py", "أداء الوكلاء: ترتيب، مكافآت، عقوبات، 3 محاولات ثم إحالة لـ HR أفندي."),
    ("quota_guard.py", "حدود الاستخدام اليومية + التنظيف بمرحلتين (معاينة ← إذن ← حفظ ملخص ← حذف)."),
    ("unified_commands.py", "طبقة الأوامر الموحّدة لكل القنوات (/help /wake /plan …) — أي ميزة جديدة تمر من هنا."),
    ("wake_intent.py", "فلتر النداء الصارم: «رد يا زميل» (أو «رد يازميل») و«بقول لك يا زميل» (أو «بقولك يا زميل») فقط — كل ما عداهما يُتجاهَل بما فيها «يا زميل رد» القديمة."),
    ("trend_radar.py", "رصد الترندات ونية البحث (فتّاش) — وضع أوفلاين آمن."),
    ("tools_radar.py", "رادار الأدوات المجانية الاستباقي بموافقة صريحة فقط."),
    ("ad_studio.py", "استوديو الحملات الإعلانية الكاملة."),
    ("knowledge_autopilot.py", "الدمج التلقائي للدروس عند >= 90% وصفر تعارضات فقط + إخلاء المسؤولية."),
    ("builder_studio.py", "🔒 مقفول تماماً — ممنوع تعديل أو حذفه! ذكّر فهد بمراجعته في كل رد حتى يقرّر."),
    ("builder_architect.py", "مولّد المعمارية والمخططات للبناء (بنّاء #15)."),
    ("apk_updater.py", "فحص أحدث إصدار APK + روابط التنزيل والبناء."),
    ("v241_toolkit.py", "أدوات مساعدة لإصدارات 2.4.x (حسابات وتحديثات سريعة)."),
    ("router_memory.py", "الذاكرة والراوتر: جلسات، دروس، توجيه الموديلات، عزل guest، سجل القرارات — ملف ضخم حساس."),
    ("router_text_utils.py", "دوال نصية مساعدة للراوتر (تنظيف/تصنيف)."),
    ("router_providers.py", "تعريفات مزودات الراوتر وسلالم الفشل."),
    ("zimil_suite.py", "الفحوصات الدورية: audit/leaderboard/playbooks/regression."),
    ("analyze_me.py", "صفحة «حلّلني» — تحليل الشخصية/السلوك غير الطبي (مرايا #10)."),
    ("coaches_hub.py", "مركز الكوتشات: عادات، مقابلات، شريك — غير طبي دائماً."),
    ("shared_brain.py", "العقل المشترك: مشاركة الدروس المؤكدة بين المستخدمين مع مراجعة."),
    ("goal_hub.py", "محرك الأهداف: تقسيم الهدف على الـ16 وكيلاً + إيقاف عند الخطوات الحساسة."),
    ("phone_actions.py", "أفعال الهاتف: فتح روابط/نوافذ آمنة (https فقط) + ملاحظات."),
    ("voice_guard.py", "بصمة الصوت وقفل «اسمع صوتي أنا بس» + خصائص الصوت."),
    ("providers_extra.py", "مزودات إضافية مجانية (Cloudflare/Mistral/Cohere/بحث الويب/رادار النماذج)."),
    ("system_directive.txt", "الموجّه الداخلي للوكيل (16 وكيلاً) — يُقرأ في كل تشغيل؛ عدّله بحذر شديد مع تحديث العدد فوراً."),
    ("web_app.py", "الخادم الرئيسي stdlib HTTP + كل المسارات + المصادقة (قفل دخول 429) + قفل webhook (fail-closed)."),
    ("web_routes_hub.py", "طبقة توجيه Hub: يمرر إلى v250 ثم v260 (سلسلة boolean-return)."),
    ("v250_routes.py", "مسارات إصدار 2.5/2.6 + تمرير لـ v260."),
    ("v260_routes.py", "أحدث المسارات (wake/check, trends, security …)."),
    ("telegram_bot.py", "بوت تيليجرام: استقبال، أوامر، تفريغ صوت، مع خصوصية صارمة."),
    ("auth.py", "مصادقة المالك/المستخدم: PBKDF2-200k + جلسات SQLite + قفل مؤقت بعد 5 محاولات فاشلة."),
    ("backup.py", "نسخ احترافي محلي + Google Drive + استعادة آمنة (المالك فقط)."),
    ("privacy_packs.py", "حزم خصوصية وتنظيف متقدمة."),
    ("config.py", "الإعدادات: APP_VERSION + BRAND_THEME (#339ec9) + المسارات — حدّث الإصدار هنا أولاً."),
    ("tools/", "أدوات الشل الآمنة: قراءة/كتابة محجوبة + فحص GitHub + بحث الويب + حماية الأسرار."),
    ("ui/", "الواجهة: index/hub/analyze-me/coaches/logic-lab + الأيقونات 🔒 icon-192/icon-512 ممنوع استبدالها."),
    ("scripts/", "سكربتات Termux: dooz.sh (CLI) + start/stop/restart + gen_handoff + zimil_tree + tg_poll + dooz_key."),
    (".github/workflows/ci.yml", "فحص تلقائي عند كل push/PR: py_compile + bash -n + node --check + zimil_tree + unittest."),
    (".github/workflows/build-apk.yml", "بناء APK عند تاج v*-apk ونشره في Releases."),
    ("Dockerfile + .dockerignore", "نشر Docker: ينسخ كل *.py و tools/ui/scripts — لا تُحذف أسطر الـ COPY."),
    ("tests/", "83+ اختباراً: test_zimil_v2 (الأساسي) + web/auth/tools/router + test_v248_hardening."),
    ("HANDOFF_PROMPT.md", "🔒 مولَّد بالكامل عبر gen_handoff.py — ممنوع التعديل اليدوي أبداً (سبب تعارض git pull)."),
    ("HANDOFF.md", "أرشيف تاريخي v2.0.0 فقط — المرجع الحي هو HANDOFF_PROMPT.md."),
    ("README.md", "للجمهور فقط: مميزات وأوامر عامة ورابط APK — صفر أسماء ملفات داخلية أو أسرار."),
]


def build_handoff_markdown() -> str:
    import agents
    import config
    from scripts import zimil_tree

    branch, sha = _git_info()
    agent_lines = [
        f"{i}. **{a['name']}** (`{a['id']}`) — {a['role']}"
        for i, a in enumerate(agents.AGENT_ROSTER, 1)
    ]

    groups_lines: list[str] = []
    for title, _col, names in zimil_tree.GROUPS:
        existing = [n for n in names if (ROOT / n).exists()]
        if existing:
            groups_lines.append(f"- **{title}:** " + ", ".join(f"`{n}`" for n in existing))

    file_notes_lines = [f"- `{name}` — {note}" for name, note in FILE_NOTES]

    routes = _api_routes()
    key_names = _env_key_names()

    lines = [
        f"# HANDOFF PROMPT — {config.APP_NAME} v{config.APP_VERSION} (محدّث تلقائياً)",
        "",
        "> انسخ هذا الملف بالكامل في بداية أي محادثة جديدة حتى يكمل المساعد فوراً بنفس الدقة دون كسر أي قاعدة أو ملف.",
        "> **ملاحظة أمان:** هذا الملف **خالي تماماً من أي أسرار أو توكنات أو IDs شخصية** — يحتوي فقط على أسماء المتغيرات.",
        "",
        "## 1) هوية المشروع وحالة الريبو",
        f"- **المشروع:** `fahdoozsource/Dooz-mind-smart` — الاسم الرسمي الدقيق: **`{config.APP_NAME}`** (زميل)",
        f"- **الإصدار الحالي:** **`v{config.APP_VERSION}`**",
        f"- **الفرع الحالي:** `{branch}` (آخر commit: `{sha}`)",
        "- **مجلد التشغيل في Termux:** `~/zimil` (الاختصارات: **`zimil`** و **`dooz`**)",
        "- **بوت تيليجرام:** `@Zimildoozbot` (`https://t.me/Zimildoozbot`) — ID المالك محفوظ محلياً فقط في `.env` تحت `TELEGRAM_OWNER_CHAT_ID` (لا يُكتب أبداً في الكود أو Git!).",
        "- **مشروع منفصل (لا يُخلط مع كود التشغيل):** `Dooz Fix Phone` (فقط تكامل FAQ خارجي عبر Cloudflare Worker).",
        "",
        "## 2) القواعد الصارمة الدائمة (20 قاعدة — لا تُكسر أبداً)",
        "1. **لا دمج تلقائي إلى `main`** — PR للمراجعة فقط وانتظر موافقة فهد.",
        "2. **الترقيم الصارم:** `+0.0.1` فقط حتى `9` ثم الأوسط (`2.4.7 → 2.4.8 → 2.4.9 → 2.5.0`).",
        "3. **الاسم الرسمي الدقيق:** **`ZiMiL`**.",
        "4. **مزامنة كل القنوات** (`unified_commands.py`: ويب + تيليجرام + Hub + API + APK + `zimil`/`dooz`).",
        "5. **الخصوصية الصارمة** (`privacy_shield.py`) وعزل `guest` في `router_memory.py`.",
        "6. **`README.md` للجمهور فقط** (صفر `.py` / `HANDOFF_PROMPT.md` / أسرار).",
        "7. **فلتر النداء الصارم:** **«رد يا زميل»** و**«بقول لك يا زميل»** (`بقولك يا زميل` / `رد يازميل`) **فقط** — وكل ما عداهما يُتجاهَل (بما فيها **«يا زميل رد»** الصيغة القديمة و«يا زميلي» و«إيه يا زميلي» و«يا زميل» لوحدها)!",
        "8. **الهوية البصرية:** `#339ec9` متوازن + لمسة علم مصر الهادئة + الحفاظ على `ui/icon-192.png` و`ui/icon-512.png` + المجسّم الهولوجرامي بدون صندوق + `/hub` بـ 4 تبويبات فقط + `arena-clean` + `⌘` + إخفاء العناصر المثبّتة.",
        "9. **الفيديو المباشر المستمر `<video>`** داخل الصوت الحي (+ الصدق حول `30fps WebRTC`).",
        "10. **استوديو الأغاني على مرحلتين** (`موزّع` #16) + Colab T4 `.ipynb`.",
        "11. **`knowledge_autopilot.py`** دمج تلقائي عند **`>= 90%`** وصفر تعارضات فقط + `accuracy_guard.py` + إخلاء المسؤولية غير الطبي وغير القانوني.",
        "12. **أسلوب الصديق** (ترحيب مرة واحدة في أول رسالة/بعد `/reset`) وعربية واضحة.",
        "13. **التنظيف الآمن بمرحلتين** (`quota_guard.py`) + حفظ ملخص في `offline_vault.py`.",
        "14. **Termux:** `~/zimil`، CLI إنجليزي LTR، أوامر مدمجة بـ `&&` (وافصل التفاعلي)، حزمة **`sqlite`** وليس `sqlite3`، وشرح الأخطاء (1) الغلط (2) السبب (3) الحل.",
        "15. **رادار الأدوات المجانية** الاستباقي بموافقة صريحة فقط (نصف Termux / نصف `/tools`).",
        "16. **الممنوعات:** `Oracle Cloud`, `PyTorch`, `Playwright`, `ollama`, `Render`, `Koyeb`, `HF_TOKEN`, `remotion-dev/remotion`, `pip install rank-bm25`.",
        "17. **`cloudflared` + `Termux:Boot`**، رابط بوت تيليجرام `https://t.me/Zimildoozbot`، الكاميرا/المايك/الصوت اختيارية، قيد الضغطة الواحدة لـ Android APK، صفر أسرار في Git أو `HANDOFF_PROMPT.md`، `scripts/zimil_tree.py` = **0 `[OTHER]`**.",
        "18. **الفحص الإلزامي قبل كل push** (`py_compile`, `bash -n`, `node --check`, `zimil_tree.py`, `gen_handoff.py`, `unittest -W error::ResourceWarning`).",
        "19. **مقفول تماماً:** **ممنوع تعديل أو حذف `builder_studio.py`** — ذكّر فهد بها في **كل رد**!",
        "20. **تحديث إلزامي لـ `HANDOFF_PROMPT.md` بعد كل تعديل (حتى حرف واحد!)** عبر `scripts/gen_handoff.py`، ومراجعة أي تشخيص من دردشة الصور على الكود الفعلي أولاً!",
        "",
        f"## 3) الفريق الرسمي ({len(agents.AGENT_ROSTER)} وكيلاً بلا تداخل اختصاصات)",
        *agent_lines,
        "",
        "## 4) خريطة الملفات الحية",
        *groups_lines,
        "",
        "## 4b) FILE_NOTES — دليل ملف بملف (وظيفة كل ملف ومن يلمسه)",
        *file_notes_lines,
        "",
        f"## 5) مسارات الـ API الحالية ({len(routes)} مساراً)",
        ", ".join(f"`{r}`" for r in routes),
        "",
        "## 6) الأوامر الموحّدة (`unified_commands.py`) وCLI (`zimil` / `dooz`)",
        "- **داخل الشات/تيليجرام/API (`/api/command`):** `/start`, `/help`, `/plan`, `/voice`, `/reset`, `/logo`, `/arena`, `/clean`, `/trends`, `/wake`, `/ads`, `/build`, `/architect`, `/music`, `/goals`, `/rules`, `/theme`, `/apk`, `/know`, `/think`, `/digest`, `/study`, `/errors`, `/tools`, `/security`, `/testpublic`, `/remind`, `/handoff`.",
        "- **في Termux (`zimil` أو `dooz`):** `update`, `logo`, `arena`, `clean [yes]`, `trends [EG|SA|US|tech]`, `wake \"<جملة>\"`, `tools`, `ads \"<منتج>\"`, `build <kind> <title>`, `architect <tgt> <goal>`, `music \"<idea>\"`, `goals`, `rules`, `theme`, `apk`, `know \"<سؤال>\"`, `think \"<سؤال>\"`, `digest`, `study`, `testpublic`, `err \"<error>\"`, `errors`, `security`, `handoff`, `tg-poll [status|stop|fg]`, `tg-hook`, `tg-link`, `key`, `map`, `turbo` / `eco` / `stop`.",
        "",
        "## 7) أسماء متغيرات `.env` المدعومة (بدون أي قيم سرية)",
        ", ".join(f"`{k}`" for k in key_names) if key_names else "_انظر `.env.example`_",
        "",
        "## 8) أوامر إعادة توليد هذا البرومت والتأكد منه",
        "```bash",
        "python3 scripts/gen_handoff.py && python3 -m unittest discover -s tests -q",
        "```",
        "",
    ]
    return "\n".join(lines)


def write_handoff(target: Path | None = None) -> Path:
    out = target or (ROOT / "HANDOFF_PROMPT.md")
    out.write_text(build_handoff_markdown(), encoding="utf-8")
    return out


if __name__ == "__main__":
    p = write_handoff()
    print(f"[OK] Generated {p} ({p.stat().st_size} bytes)")
