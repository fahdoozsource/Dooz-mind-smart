"""ZiMiL v2.4.2 Owner-Only Cross-Channel Trusted Tools Radar (`tools_radar.py`).

Visible STRICTLY to the OWNER across ALL ZiMiL surfaces (Web, Hub, Telegram, API, CLI, APK).
Detects live installation status of every curated, trusted, free tool across:
- Termux official repo (`pkg install -y ...`)
- PyPI pure-Python binary-safe wheels (`pip install --only-binary=:all: ...`)
- Verified GitHub / F-Droid APK future enhancements (for GitHub Actions, NOT heavy on phone!)

Never installs anything silently — always shows benefit, free alternative, trust source,
and exact command, requiring explicit owner approval before queuing/running.
"""

from __future__ import annotations

import importlib.util
import shutil
from typing import Any

# Curated strictly from official/trusted sources (Termux repo, PyPI, verified GitHub, F-Droid).
TRUSTED_TOOLS_CATALOG: tuple[dict[str, str], ...] = (
    {
        "id": "sqlite",
        "name": "sqlite (CLI)",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "sqlite3",
        "why": "فحص وإصلاح قاعدة بيانات الذاكرة والتذكيرات من Termux (لاحظ: اسم الحزمة sqlite مش sqlite3).",
        "free_alt": "مكتبة sqlite3 المدمجة داخل بايثون بدون تثبيت.",
        "install_cmd": "pkg install -y sqlite",
    },
    {
        "id": "termux-api",
        "name": "termux-api",
        "source": "Termux Official + F-Droid App",
        "check_kind": "bin",
        "check_target": "termux-battery-status",
        "why": "قراءة البطارية، الإشعارات، الكليبورد، والنطق الصوتي أوفلاين من الهاتف.",
        "free_alt": "Web Speech API / PWA داخل المتصفح.",
        "install_cmd": "pkg install -y termux-api",
    },
    {
        "id": "fd",
        "name": "fd",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "fd",
        "why": "بحث فائق السرعة في ملفات المشروع بأقل استهلاك بطارية.",
        "free_alt": "أمر find القياسي.",
        "install_cmd": "pkg install -y fd",
    },
    {
        "id": "fzf",
        "name": "fzf",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "fzf",
        "why": "قائمة اختيار تفاعلية سريعة في Termux بدل حفظ الأوامر.",
        "free_alt": "أوامر zimil / dooz المختصرة.",
        "install_cmd": "pkg install -y fzf",
    },
    {
        "id": "bat",
        "name": "bat",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "bat",
        "why": "عرض ملفات الكود ملوّنة وواضحة على شاشة الموبايل.",
        "free_alt": "أمر cat / less.",
        "install_cmd": "pkg install -y bat",
    },
    {
        "id": "ffmpeg",
        "name": "ffmpeg",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "ffmpeg",
        "why": "معالجة الصوت والفيديو والقص والضغط محلياً بدون نت.",
        "free_alt": "معالجة صوت WebAudio داخل المتصفح.",
        "install_cmd": "pkg install -y ffmpeg",
    },
    {
        "id": "ripgrep",
        "name": "ripgrep (rg)",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "rg",
        "why": "بحث نصي لحظي في الكود والمذكرات أوفلاين.",
        "free_alt": "Python pure search / grep.",
        "install_cmd": "pkg install -y ripgrep",
    },
    {
        "id": "jq",
        "name": "jq",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "jq",
        "why": "تنسيق وفحص ردود API وملفات JSON بسرعة.",
        "free_alt": "python3 -m json.tool.",
        "install_cmd": "pkg install -y jq",
    },
    {
        "id": "json-repair",
        "name": "json-repair",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "json_repair",
        "why": "إصلاح ردود JSON المكسورة من النماذج المجانية تلقائياً.",
        "free_alt": "مُصلح JSON المدمج بـ regex في بايثون.",
        "install_cmd": "pip install --only-binary=:all: json-repair",
    },
    {
        "id": "tenacity",
        "name": "tenacity",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "tenacity",
        "why": "إعادة المحاولة الذكية عند انقطاع الشبكة المؤقت بدون تهنيج.",
        "free_alt": "حلقات retry مدمجة بـ time.sleep.",
        "install_cmd": "pip install --only-binary=:all: tenacity",
    },
    {
        "id": "httpx",
        "name": "httpx",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "httpx",
        "why": "اتصالات HTTP/2 أسرع وأنظف مع المزودين وتيليجرام.",
        "free_alt": "urllib.request القياسي المدمج.",
        "install_cmd": "pip install --only-binary=:all: httpx",
    },
    {
        "id": "feedparser",
        "name": "feedparser",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "feedparser",
        "why": "يقوّي فتّاش في قراءة ترندات وأخبار RSS/Atom بدقة أعلى.",
        "free_alt": "xml.etree.ElementTree المدمج (مستخدم فعلياً في trend_radar.py).",
        "install_cmd": "pip install --only-binary=:all: feedparser",
    },
    {
        "id": "beautifulsoup4",
        "name": "beautifulsoup4 (bs4)",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "bs4",
        "why": "استخراج نظيف للمحتوى والجداول من صفحات الويب (بدون إعلانات أو زحمة) لـ فتّاش.",
        "free_alt": "html.parser القياسي المدمج ببايثون.",
        "install_cmd": "pip install --only-binary=:all: beautifulsoup4",
    },
    {
        "id": "pypdf",
        "name": "pypdf",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "pypdf",
        "why": "قراءة وتحليل ملفات PDF محلياً أوفلاين (عقود/مذكرات/كتب) بدون أي API.",
        "free_alt": "أداة pdftotext من poppler في Termux.",
        "install_cmd": "pip install --only-binary=:all: pypdf",
    },
    {
        "id": "markdownify",
        "name": "markdownify",
        "source": "PyPI (Pure Python)",
        "check_kind": "py",
        "check_target": "markdownify",
        "why": "تحويل أي صفحة HTML إلى نص Markdown مرتّب يوفر التوكن بنسبة كبيرة.",
        "free_alt": "strip_tags بـ regex في بايثون.",
        "install_cmd": "pip install --only-binary=:all: markdownify",
    },
    {
        "id": "nodejs-lts",
        "name": "nodejs-lts (للـ بنّاء)",
        "source": "Termux Official Repo",
        "check_kind": "bin",
        "check_target": "node",
        "why": "يشغّل أدوات الوكيل بنّاء الحديثة (Vite / Tailwind / React / Capacitor / Phaser).",
        "free_alt": "HTML5/CSS/JS نقي بدون build step.",
        "install_cmd": "pkg install -y nodejs-lts",
    },
    {
        "id": "esbuild",
        "name": "esbuild (للـ بنّاء)",
        "source": "GitHub / npm Verified (evanw/esbuild)",
        "check_kind": "bin",
        "check_target": "esbuild",
        "why": "تجميع وضغط مواقع وتطبيقات الوكيل بنّاء بسرعة خارقة وبأقل رام.",
        "free_alt": "ملفات JS/CSS منظمة مباشرة.",
        "install_cmd": "npm install -g esbuild",
    },
    {
        "id": "godot4-ci",
        "name": "Godot 4 Engine (ألعاب 2D/3D للـ بنّاء)",
        "source": "GitHub Verified (godotengine/godot)",
        "check_kind": "apk",
        "check_target": "github_actions",
        "why": "بناء ألعاب 2D/3D احترافية كاملة مجاناً (MIT) وتصديرها للكمبيوتر والموبايل بدون عمولة.",
        "free_alt": "Phaser 3 / Three.js في المتصفح.",
        "install_cmd": "# على PC أو GitHub Actions (مجاناً من godotengine.org)",
    },
    {
        "id": "tauri2-ci",
        "name": "Tauri 2 (برامج كمبيوتر خفيفة للـ بنّاء)",
        "source": "GitHub Verified (tauri-apps/tauri)",
        "check_kind": "apk",
        "check_target": "github_actions",
        "why": "بناء برامج Windows/Mac/Linux أصغر وأسرع 10 مرات من Electron من نفس كود الويب.",
        "free_alt": "Python + Tkinter المدمج أو تطبيق PWA.",
        "install_cmd": "# يُبنى على GitHub Actions لتفادي تحميل Rust على Termux",
    },
    {
        "id": "vosk-apk",
        "name": "Vosk Arabic (APK / GitHub Actions)",
        "source": "GitHub Verified (alphacep/vosk-api)",
        "check_kind": "apk",
        "check_target": "github_actions",
        "why": "تعرّف على الصوت وكشف «يا زميلي» أوفلاين جوه ملف ZiMiL.apk (يُبنى على GitHub Actions مش Termux!).",
        "free_alt": "Android SpeechRecognizer المدمج بالهاتف.",
        "install_cmd": "# CI-only: enabled in build-apk.yml after owner approval",
    },
    {
        "id": "openwakeword-apk",
        "name": "openWakeWord (APK / GitHub Actions)",
        "source": "GitHub Verified (dscripka/openWakeWord)",
        "check_kind": "apk",
        "check_target": "github_actions",
        "why": "محرك خفيف لكشف كلمة النداء بدون استهلاك بطارية أو إنترنت.",
        "free_alt": "Android Voice + wake_intent.py.",
        "install_cmd": "# CI-only: enabled in build-apk.yml after owner approval",
    },
    {
        "id": "whisper-cpp-apk",
        "name": "whisper.cpp tiny (APK / GitHub Actions)",
        "source": "GitHub Verified (ggerganov/whisper.cpp)",
        "check_kind": "apk",
        "check_target": "github_actions",
        "why": "تفريغ رسائل صوتية طويلة محلياً بدقة عالية بدون كوتا API.",
        "free_alt": "تفريغ Groq Whisper السحابي المجاني.",
        "install_cmd": "# CI-only: enabled in build-apk.yml after owner approval",
    },
)


def _is_installed(entry: dict[str, str]) -> str:
    kind = entry["check_kind"]
    tgt = entry["check_target"]
    if kind == "bin":
        return "installed" if shutil.which(tgt) else "missing"
    if kind == "py":
        try:
            return "installed" if importlib.util.find_spec(tgt) is not None else "missing"
        except Exception:
            return "missing"
    return "apk_planned"


def scan_tools_radar() -> dict[str, Any]:
    """Return live OWNER-ONLY status for every curated trusted tool + 1-block missing installer."""
    items: list[dict[str, str]] = []
    missing_pkg: list[str] = []
    missing_pip: list[str] = []

    for e in TRUSTED_TOOLS_CATALOG:
        st = _is_installed(e)
        items.append({**e, "status": st})
        if st == "missing":
            if e["install_cmd"].startswith("pkg install -y "):
                missing_pkg.append(e["install_cmd"].replace("pkg install -y ", "").strip())
            elif e["install_cmd"].startswith("pip install --only-binary=:all: "):
                missing_pip.append(e["install_cmd"].replace("pip install --only-binary=:all: ", "").strip())

    cmds: list[str] = []
    if missing_pkg:
        cmds.append("pkg install -y " + " ".join(missing_pkg))
    if missing_pip:
        cmds.append("pip install --only-binary=:all: " + " ".join(missing_pip))
    combined = " && ".join(cmds) if cmds else "# كل أدوات Termux وPython الخفيفة مثبتة بالفعل!"

    return {
        "ok": True,
        "owner_only": True,
        "total": len(items),
        "installed_count": sum(1 for i in items if i["status"] == "installed"),
        "missing_count": sum(1 for i in items if i["status"] == "missing"),
        "apk_planned_count": sum(1 for i in items if i["status"] == "apk_planned"),
        "combined_install_cmd": combined,
        "trust_note": "كل الأدوات هنا من مصادر رسمية موثوقة فقط (Termux Repo / PyPI / GitHub / F-Droid) ولا يُثبَّت شيء إلا بموافقة المالك الصريحة.",
        "tools": items,
    }
