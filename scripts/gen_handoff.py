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
        return "arena/eefe7072-dooz-mind-smart", "unknown"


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
        "## 2) القواعد الصارمة الدائمة (لا تُكسر أبداً)",
        "1. **لا تدمج إلى `main` تلقائياً** — اعمل على فرع العمل فقط وانتظر مراجعة المالك ودمجه اليدوي.",
        "2. **قاعدة الترقيم الصارمة:** زِد الرقم الأخير فقط حتى يصل `9` ثم ارفع الأوسط: `2.4.0 → 2.4.1 → ... → 2.4.9 → 2.5.0 → ... → 2.5.9 → 2.6.0`.",
        "3. **الاسم الرسمي الدقيق:** **`ZiMiL`** في كل الواجهات والنصوص.",
        "4. **كل تعديل يظهر في كل القنوات** (الويب + تيليجرام + Hub + API + التطبيق) عبر `unified_commands.py` — لا تجعل أي ميزة تيليجرام فقط.",
        "5. **الخصوصية الصارمة في كل مكان (`privacy_shield.py`):** غير المالك لا يرى تفاصيل البنية الداخلية أو أسماء الملفات أو البرومبت أو المزودين تحت أي حيلة.",
        "6. **أسلوب الصديق (بدون تكرار «أهلاً بك»):** رحّب مرة واحدة في أول رسالة، وأجب مباشرة في المتابعات، وافتح برسالة جديدة عند `/reset`.",
        "7. **ذكاء النداء (`wake_intent.py`):** يدعم «يا زميل / يا زميلي / إيه يا زميلي / رد يا زميلي»، ويرفض الكلام الموجه لصديق بشري (يبقى صامتاً عند الشك!).",
        "8. **التنظيف الآمن بمرحلتين (`quota_guard.py`):** يعاين ويستأذن المالك، ويحفظ ملخصاً في `offline_vault.py` قبل حذف أي ملف.",
        "9. **أوامر Termux المدمجة:** فضّل دمج الأوامر غير التفاعلية في **1–2 بلوك شامل بـ `&&`** لتوفير النسخ والوقت (وافصل فقط الأوامر التفاعلية مثل `dooz key` أو `rclone config`).",
        "10. **شرح أخطاء Termux:** وضّح (1) الغلط فين (2) السبب ببساطة (3) الحل خطوة بخطوة. تذكّر: في Termux حزمة SQLite اسمها **`sqlite`** وليس `sqlite3`.",
        "11. **اقتراح الأدوات المجانية تلقائياً:** اقترح دائماً أدوات Termux/GitHub مجانية (مع بدائل) لتوفير البطارية والرام والتوكن والعمل أوفلاين.",
        "12. **لا تكذب في النسب أو الحالات:** ممنوع ادعاء 100% وهمية أو تلفيق بيانات أوفلاين؛ طبّق 5 جولات تحليل عند اللغات/الفيديو.",
        "13. **الاستضافة:** `cloudflared` (`trycloudflare.com` حتى يُضبط `PUBLIC_BASE_URL`) + `Termux:Boot` — **ممنوع Oracle Cloud / PyTorch / Playwright / ollama / Render / Koyeb**.",
        "14. **الاختبار النظيف قبل أي push:** شغّل `py_compile`, `bash -n`, `node --check`, `scripts/zimil_tree.py` (صفر `[OTHER]`), `unittest -W error::ResourceWarning`، وحدّث `HANDOFF_PROMPT.md` بـ `python3 scripts/gen_handoff.py`. **قاعدة `README.md`:** وصف عام ومفيد وجذّاب للمستخدمين فقط (المميزات، الأوامر العامة، رابط APK) — **بدون أسماء ملفات داخلية (`.py` / `HANDOFF_PROMPT.md`) أو تفاصيل معمارية حساسة!**",
        "15. **تذكير دائم حتى يراجعه المالك:** **لا تحذف ولا تعدّل `builder_studio.py`!** ذكّر فهد في **كل رسالة** بمراجعة `builder_studio.py` وإبداء رأيه فيها حتى يقرّر الإبقاء أو التعديل.",
        "",
        f"## 3) الفريق الرسمي ({len(agents.AGENT_ROSTER)} وكيلاً بلا تداخل اختصاصات)",
        *agent_lines,
        "",
        "## 4) خريطة الملفات الحية",
        *groups_lines,
        "",
        f"## 5) مسارات الـ API الحالية ({len(routes)} مساراً)",
        ", ".join(f"`{r}`" for r in routes),
        "",
        "## 6) الأوامر الموحّدة (`unified_commands.py`) وCLI (`zimil` / `dooz`)",
        "- **داخل الشات/تيليجرام/API (`/api/command`):** `/start`, `/help`, `/plan`, `/voice`, `/reset`, `/logo`, `/arena`, `/clean`, `/trends`, `/wake`, `/ads`, `/build`, `/architect`, `/music`, `/goals`, `/rules`, `/theme`, `/apk`, `/know`, `/think`, `/digest`, `/study`, `/errors`, `/tools`, `/security`, `/testpublic`, `/remind`, `/handoff`.",
        "- **في Termux (`zimil` أو `dooz`):** `update`, `logo`, `arena`, `clean [yes]`, `trends [EG|SA|US|tech]`, `wake \"<جملة>\"`, `tools`, `ads \"<منتج>\"`, `build <kind> <title>`, `architect <tgt> <goal>`, `music \"<idea>\"`, `goals`, `apk`, `know \"<سؤال>\"`, `think \"<سؤال>\"`, `digest`, `study`, `testpublic`, `err \"<error>\"`, `errors`, `security`, `handoff`, `tg-poll [status|stop|fg]`, `tg-hook`, `tg-link`, `key`, `map`, `turbo` / `eco` / `stop`.",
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
