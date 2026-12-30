#!/usr/bin/env python3
"""Generate an always-fresh, secret-free `HANDOFF_PROMPT.md` from live ZiMiL repo state.

So if the owner opens a brand-new conversation (Arena or anywhere else), pasting
`HANDOFF_PROMPT.md` gives the next assistant accurate, current project details
without breaking a single rule — and without exposing any personal name or
internal structure detail to the public.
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
        return "unknown", "unknown"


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
    for fname in ("zimil/web/v260_routes.py", "zimil/web/v250_routes.py", "zimil/web/web_routes_hub.py", "web_app.py"):
        p = ROOT / fname
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'"/(api/[a-z0-9_/\-]+)"', text):
            routes.add("/" + m.group(1))
    return sorted(routes)


def _sw_version() -> str:
    p = ROOT / "ui" / "sw.js"
    if p.is_file():
        m = re.search(r"zimil-v([\d.]+)", p.read_text(encoding="utf-8", errors="ignore"))
        if m:
            return m.group(1)
    return "unknown"


def _tools_count() -> str:
    try:
        from tools import build_default_registry

        return str(len(build_default_registry().list_tools()))
    except Exception:
        return "غير متاح"


def _app_version() -> str:
    try:
        from zimil.core import config as config

        return str(config.APP_VERSION)
    except Exception:
        return "unknown"


FILE_NOTES = [
    ("zimil/studio/builder_studio.py", "🔒 مقفول تماماً — ممنوع تعديله أو حذفه! ذكّر المالك بمراجعته وإبداء رأيه فيه قبل أي قرار يخصه."),
    ("zimil/voice/wake_intent.py", "منطق كشف عبارة النداء الصوتي «بقولك يا زميل» — أي تعديل هنا يمر بمراجعة صوتية كاملة."),
    ("zimil/studio/trend_radar.py", "رصد الترندات وما يبحث عنه الناس وتحليل نية البحث (مصادر حية + وضع أوفلاين آمن)."),
    ("HANDOFF_PROMPT.md", "🔒 مولّد بالكامل عبر gen_handoff.py — ممنوع التعديل اليدوي أبداً (سبب تعارض git pull)."),
    ("HANDOFF.md", "أرشيف تاريخي — المرجع الحي هو HANDOFF_PROMPT.md."),
    ("scripts/zimil_tree.py", "خريطة ملفات المشروع — كل ملف جديد يُسجَّل هنا ويبقى `[OTHER]` صفراً."),
    ("CONTINUITY.md", "السجل الحي للتعديلات والقرارات — يُحدَّث مع كل دفعة."),
    ("DOOZ_WORKFLOW.md", "طريقة الشغل العامة والقواعد الرسمية المحفوظة."),
    ("README.md", "وصف المشروع للجمهور — يُعاد كتابته كاملاً من الصفر مع كل تعديل."),
]


def build_handoff_markdown() -> str:
    branch, sha = _git_info()
    env_names = _env_key_names()
    routes = _api_routes()
    lines: list[str] = []
    lines.append("# HANDOFF PROMPT — ZiMiL (محدّث تلقائياً)")
    lines.append("")
    lines.append("> انسخ هذا الملف بالكامل في بداية أي محادثة جديدة حتى يكمل المساعد الجديد الشغل دون كسر أي قاعدة أو ملف. ملاحظة أمان: هذا الملف لا يحتوي على أي أسرار أو توكنات أو IDs شخصية — يحتوي فقط على أسماء المتغيرات ووصف القدرات والقواعد.")
    lines.append("")
    lines.append("## (1) هوية المشروع وحالته الآن")
    lines.append("")
    lines.append("- **المشروع:** ZiMiL (زميل) — مساعد ذكاء اصطناعي عربي شخصي، محلي أولاً ومجاني.")
    lines.append(f"- **الفرع الحالي:** `{branch}` (آخر commit: `{sha}`)")
    lines.append(f"- **إصدار كاش الواجهة (SW):** `zimil-v{_sw_version()}`")
    lines.append(f"- **الإصدار الحالي:** ZiMiL v{_app_version()}")
    lines.append(f"- **عدد الأدوات الداخلية:** {_tools_count()} أداة")
    lines.append("- **مجلد التشغيل في Termux:** `~/zimil` (الاختصارات: `zimil` و`dooz`)")
    lines.append("- **بوت تيليجرام:** `@Zimildoozbot` (المالك فقط) — `TELEGRAM_OWNER_CHAT_ID` يُكتب في `.env` على الجهاز فقط، صفر أسرار في الكود.")
    lines.append("- **أسماء متغيرات البيئة المطلوبة (قيمها في `.env` على الجهاز فقط):**")
    for n in env_names:
        lines.append(f"  - `{n}`")
    lines.append("- **مسارات API الحالية:** " + ("، ".join(f"`{r}`" for r in routes) if routes else "غير متاح") + ".")
    lines.append("")
    lines.append("## (2) القواعد الصارمة الدائمة — لا تُكسر أبداً")
    lines.append("")
    rules = [
        "**لا دمج تلقائي إلى `main`** — الشغل يُرفع على فرع المراجعة في PR ليوافق المالك ويدمج بنفسه.",
        "**الترقيم الموحّد (قاعدة المالك الصارمة — Record 32f):** رقم إصدار زميل يُعدَّل في كل مكان يظهر فيه (الكود والواجهة والوصف والاختبارات والتطبيق) دفعة واحدة عبر `scripts/bump_version.py`؛ الزيادة على آخر عدد، فإذا وصل ٩ صُفّر وزاد اللي قبله واحداً، وهكذا ترحيلاً لليسار؛ و`--check` + اختبار يمنعان أي انحراف.",
        "**الاسم الرسمي الدقيق:** `ZiMiL`.",
        "**مزامنة كل القنوات:** كل التعديلات تنعكس على الويب والتيليجرام والتطبيق ونفس الأوامر في Termux — تعديل واحد في مكان واحد ينعكس على الكل.",
        "**الخصوصية الصارمة (`zimil/core/privacy_shield.py`):** حساب المستخدم العام منفصل تماماً عن المالك — صفر أسرار، صفر تفاصيل مشروع، صفر إعدادات مالك تصل لغير المالك.",
        "**`README.md` للجمهور فقط** (صفر أسماء ملفات داخلية / صفر ذكر لهذا الملف / صفر أسرار) — ويُعاد كتابته كاملاً من الصفر مع كل تعديل أو ميزة جديدة، بكل الإضافات والتغييرات وفوائدها للمستخدم؛ ممنوع الترقيع الجزئي.",
        "**ممنوع منعاً باتاً ذكر اسم المالك الشخصي أو أي أسماء/تفاصيل عن البنية الداخلية** في أي ملف أو كود أو رد أو واجهة عامة — تُذكر القدرات والفوائد فقط.",
        "**القواعد الجديدة بموافقة المالك أولاً:** أي قاعدة تُعرض بصياغتها على المالك، ولا تُحفظ في قواعد زميل إلا بعد تأكيده الصريح «موافقة».",
        "**التوثيق الفوري الصارم:** أي مشكلة وحل أو معلومة مؤكدة جديدة تُحفظ فوراً في ذاكرة زميل وقواعده أثناء الحديث — من غير انتظار ومن غير نسيان.",
        "**صفر خطأ في الإيقاف والاستئناف:** إيقاف في أي لحظة يحفظ مكان المهمة بالظبط، والاستئناف يطوي أي أمر أو إضافة جديدة، وانقطاع الشبكة يجمّد في المكان نفسه ثم يُكمل عند رجوعها.",
        "**أسلوب النداء الصارم:** الصوت لا يستدعي زميل إلا بعبارتي النداء «بقولك يا زميل» أو «بقول لك يا زميل» فقط — وكل ما عداهما تجاهل عام؛ الترحيب مرة واحدة في أول رسالة فقط ثم دخول مباشر للإجابة (عبارة «بقولك يا زميل» مرفوضة صراحةً).",
        "الهوية البصرية: سماوي متوازن `#339ec9` + لمسة مصرية راقية + أيقونة `ui/icon-512.png` و`ui/icon-192.png` + `arena-clean`.",
        "الفيديو الحي داخل المحادثة الصوتية عبر WebRTC (صور لحظية) — وأداة `browser_check` الداخلية للقطات وقياس الواجهة.",
        "استوديو الأغاني: موافقة المستخدم خطوة خطوة قبل الإنتاج (كلمات ← موافقة ← عيّنة حقيقية + برومبت احترافي).",
        "**العقل المشترك للمعرفة:** دمج تلقائي عندما يتجاوز تطابق الدرس 90% + صفر تعارضات فقط + إخلاء المسؤولية غير الطبي وغير القانوني.",
        "أسلوب الصديق: ترحيب مرة واحدة (reset/) + شرح الخطوات (عمل إيه ← لقيت إيه) في كل رد.",
        "التنظيف الدوري مرتين: مراجعة الحصص (quota guard) + حفظ ملخص في `zimil/memory/offline_vault.py`.",
        "Termux CLI: `~/zimil` — أوامر مدمجة بـ `&&` (وإلا فشل فعلي) — **حزمة `sqlite3` وليس `sqlite`**، وشرح الأخطاء في (1) السبب (2) الحل (3) النتيجة.",
        "**مقفول تماماً:** ممنوع تعديل أو حذف `zimil/studio/builder_studio.py` — ذكّر المالك بمراجعته وإبداء رأيه فيها قبل أي قرار يخصه.",
        "**تحديث إلزامي لهذا الملف بعد كل تعديل (حتى حرف واحد!)** عبر `scripts/gen_handoff.py` — هذا الملف يُولَّد آلياً ولا يُعدَّل يدوياً أبداً.",
        "بناء أدوات الصيانة الاستباقية بموافقة صريحة وخطوات Termux:\n   - **الأدوات الثقيلة تُثبّت من داخل زميل بلمسة موافقة واحدة** (كتالوج دورة الحياة) وتعمل مدمجة داخل الكود حيث أمكن — وأمر Termux اليدوي لأي أداة يُعرض فقط عندما يتعذر تضمينها أو تثبيتها من الداخل.",
        "**المنعيات:** Oracle Cloud, PyTorch, Playwright, ollama, Render, Koyeb, `HF_TOKEN`, `remotion-dev/remotion` — ممنوعة؛ البديل المحلي الوحيد `pip install rank-bm25`.",
        "`cloudflared` + `Termux:Boot`، رابط بوت تيليجرام `@Zimildoozbot`، الكاميرا/المايك/الصوت اختيارية، قيد الضغطة الواحدة لـ Android APK، صفر أسرار في Git أو في هذا الملف، و`scripts/zimil_tree.py` = **0 `[OTHER]`**.",
        "الفحص الإلزامي قبل أي نشر: `py_compile` كل ملفات بايثون ص، `bash -n`، `node --check`، `git` نظافة، ومراجعة أي تشخيص في دردشة الصور على الكود الفعلي أولاً.",
        "**المراجعة الثلاثية (Record 32f/32g):** تعديل زميل لنفسه = قاعدة مالك صارمة فقط (مراجعة ملفاً ملفاً وكوداً كوداً وسطراً سطراً وأمراً أمراً، 3 مرات قبل و3 بعده)؛ وأي مهمة يطلبها المالك أو أي مستخدم تُراجَع ثلاث مرات قبل التنفيذ (فهم ومدخلات وخطة ومخاطر) وثلاث مرات بعدها (ناتج وآثار ونواقص). الهدف: صفر أخطاء؛ أي خطأ يُبلَّغ ويُصلح فوراً.",
        "**زميل يعرف كل شيء (Record 32f):** كل المعلومات والقواعد والأوامر وكل ما تحدثنا فيه والاقتراحات والتعديلات والمشاكل وحلولها محفوظة في ذاكرته (بذور `master-knowledge` + التوثيق الفوري) — لا ينقصه شيء.",
        "**فحص التعريفات المكررة (Record 32f):** قبل تعديل أي ملف كبير ابحث عن أي دالة/كلاس معرّف أكثر من مرة — الأول ميت ولا يتنفّذ — وعدّل في النسخة الحية الوحيدة فقط؛ فحص `F811` في CI ضمان دائم ضد التكرار.",
        "**الكرة العائمة والتقرير (Record 32f/32g):** كرة زميل المنزلقة (أيقونة «كرة زميل العائمة» في درج التطبيقات) تفتح محادثة حية/كاميرا/شاشة/فتح زميل/إيقاف عبر `/api/bubble/action` (loopback فقط)؛ والتقرير الدوري يُشعِر المالك (جرس + تيليجرام + أمر `/digest` للبوت) وعند إخفائه يُحفظ كدرس مؤرشف بالتاريخ والساعة. إشعارات المالك تصل على كل الأسطح المرتبطة (تطبيق/موقع/بوت) وللمالك فقط.",
        "**خصوصية التقارير (Record 32g):** تقارير التطوير والتعديلات الداخلية تظهر للمالك فقط على أسطحه الخاصة — ممنوع نشرها في تعليقات أو أماكن عامة؛ والعناوين والأوصاف العامة العامة مختصرة محايدة.",
        "**النداء الصوتي الحر (Record 32g):** خدمة أندرويد دائمة (`ZimilWakeService` Java) تسمع النداء من غير لمس: «بقولك يا زميل» أو «بقول لك يا زميل» فقط عبر فحص الخادم `/api/wake/check` (وكل ما عداهما صمت تام)، وعند النداء تردّ صوتياً وتفتح المحادثة الحية — حتى والموبايل بعيد. تفعيلها: ميكروفون من زر الواجهة + «الاستماع لندائي» من لوحة الكرة. ملفات القوالب الأصلية في المشروع Java حصراً (المشروع المولّد بلا Kotlin).",
    ]
    for i, r in enumerate(rules, 1):
        lines.append(f"{i}. {r}")
    lines.append("")
    lines.append("### ملاحظات ملفات مفتاحية (FILE_NOTES)")
    lines.append("")
    for fname, note in FILE_NOTES:
        lines.append(f"- `{fname}` — {note}")
    lines.append("")
    lines.append("## (3) القدرات العامة للنظام")
    lines.append("")
    caps = [
        "طبقات مراجعة صارمة متعددة قبل أي تسليم (جودة ودقة وأمان) على مستوى الكود والردود والدروس.",
        "قواعد دائمة يعلّمها المالك لزميل بكلامه الطبيعي، تُراجَع قبل الحفظ وتُحقن في ذاكرة زميل مع كل رد، مع فصل جمهور (المالك فقط / الكل).",
        "تفكير ذاتي استباقي: زميل يفكّر من نفسه أثناء عمل السيرفر على جهاز المالك ويرسل إشعاراً عند وجود فكرة أو سؤال يستحق.",
        "إيقاف واستئناف في أي لحظة مع حفظ نقطة دقيقة، واستئناف يدمج الأوامر والإضافات الجديدة.",
        "مزامنة صوت وكتابة كلمة بكلمة أثناء البث مع تمييز الكلمة الجاري نطقها على الشاشة.",
        "ذاكرة محلية ذكية: دروس موثقة، تصحيحات تتحول لقواعد، وردود أوفلاين مدروسة عند انقطاع الاتصال.",
        "بحث وترندات وتحليل نية بحث الناس من مصادر حية موثوقة.",
        "بناء مواقع وتطبيقات وألعاب وبرامج، واستوديو أغاني من الكلمات حتى الإنتاج بموافقة خطوة خطوة.",
        "تحليل وتوليد صور وفيديو داخل المحادثة، وفيديو حي مباشر مع الكاميرا والشاشة.",
        "حماية أمان وخصوصية صارمة: فصل حسابات، أسرار على السيرفر فقط، وصد الاحتيال والتلاعب.",
        "أدوات خارجية تُثبّت من داخل زميل بلمسة موافقة واحدة عند الحاجة، وأوامر Termux جاهزة للنسخ عند الضرورة.",
    ]
    for c in caps:
        lines.append(f"- {c}")
    lines.append("")
    lines.append("## (4) التشغيل السريع")
    lines.append("")
    lines.append("- على الهاتف (Termux): `zimil` أو `dooz` ثم اختر التشغيل — السيرفر المحلي على المنفذ `8080`.")
    lines.append("- أوامر مفيدة (أوامر إضافية: `rules`, `theme`): `zimil update` • `zimil logo` • `zimil trends` • `zimil ads` • `zimil build` • `zimil apk` • `zimil tg-poll` • `zimil map` • `dooz rest` (استعادة حساب المالك).")
    lines.append("- خريطة ملفات المشروع الكاملة: `python3 scripts/zimil_tree.py` (كل ملف مصنّف، و`[OTHER]` يجب أن تبقى صفراً).")
    lines.append("- السجل الحي للتعديلات والقرارات: `CONTINUITY.md` — وطريقة الشغل العامة: `DOOZ_WORKFLOW.md`.")
    lines.append("")
    return "\n".join(lines)


def write_handoff(target: Path | None = None) -> Path:
    out = target or (ROOT / "HANDOFF_PROMPT.md")
    out.write_text(build_handoff_markdown(), encoding="utf-8")
    return out


if __name__ == "__main__":
    p = write_handoff()
    print(f"[OK] Generated {p} ({p.stat().st_size} bytes)")
