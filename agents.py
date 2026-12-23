"""Egyptian 8-Agent Team orchestrator, independent QA Reviewer (مدققكو), confidence scorer, and code self-tester."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

# The 8 specialized agents of Zimil DooZ (زميل دوز)
AGENT_ROSTER: list[dict[str, str]] = [
    {
        "id": "bashmodeer",
        "name": "باشمدير",
        "role": "المدير العام والموجّه",
        "icon": "👑",
        "color": "#38bdf8",
        "description": "يستقبل طلبك أولاً، يفهم أسلوبك، يوجّه المهمة للمختص المناسب، ويجمع النتيجة النهائية.",
    },
    {
        "id": "modakikko",
        "name": "مدققكو",
        "role": "المراجع والمدقق المستقل",
        "icon": "🔎",
        "color": "#a78bfa",
        "description": "مستقل عن المدير (اللي يكتب ≠ اللي يراجع): يفحص اللغة، الكود 3 مرات، الأمان، والدروس قبل التسليم في المهام المهمة.",
    },
    {
        "id": "mohandisko",
        "name": "مهندسكو",
        "role": "مهندس الكود والتعديلات",
        "icon": "🛠️",
        "color": "#22d3ee",
        "description": "يكتب الكود والتعديلات، يختبر البنية النحوية تلقائياً، ويجهّز Pull Requests آمنة على فرع منفصل.",
    },
    {
        "id": "bahthangy",
        "name": "بحثانجي",
        "role": "خبير GitHub والويب والملفات",
        "icon": "🧭",
        "color": "#34d399",
        "description": "يقرأ مستودعات GitHub، يبحث في الويب والملفات المحلية، ويجلب الأدلة الحقيقية فقط.",
    },
    {
        "id": "zekrayato",
        "name": "ذكرياتو",
        "role": "مسؤول العقل الذاتي والذاكرة",
        "icon": "🧠",
        "color": "#fbbf24",
        "description": "يفصل بين تفضيلاتك الشخصية وعقل Zimil العلمي: يستخلص الدروس الهندسية والأخطاء المكتشفة في كل رد لتُفحص وتُوثّق.",
    },
    {
        "id": "baseerangy",
        "name": "بصيرانجي",
        "role": "محلل الصور والفيديو وتوليد الصور",
        "icon": "👁️",
        "color": "#f472b6",
        "description": "يفهم الصور، يلخص الفيديوهات القصيرة (حتى 10 دقائق)، ويولّد صوراً مجانية مباشرة داخل الشات عبر Cloudflare FLUX.1.",
    },
    {
        "id": "mahmeeko",
        "name": "محميكو",
        "role": "حارس الأمان والتنبيهات والنسخ",
        "icon": "🛡️",
        "color": "#fb7185",
        "description": "يحمي `.env`، يعزل المستخدمين، يرسل تنبيهات استباقية ذكية عن المخاطر المهمة، ويفحص أي أداة أو مهارة GitHub قبل التثبيت.",
    },
    {
        "id": "marbootko",
        "name": "مربوطكو",
        "role": "منسّق الأدوات والربط والمهارات",
        "icon": "🔌",
        "color": "#60a5fa",
        "description": "يدير ربط GitHub وGoogle Drive ومهارات SKILL.md المعزولة والتطبيقات الخارجية.",
    },
    {
        "id": "mohaqqeqko",
        "name": "محقّقكو",
        "role": "مدقق الدروس والبحث العميق (حتى 5 جولات)",
        "icon": "🔍",
        "color": "#2dd4bf",
        "description": "يبحث في مصادر موثوقة متعددة (StackOverflow, HackerNews, GitHub, OpenAlex, Wikipedia) ويجرّب الكود بـ sandbox_verify ويشرح ببساطة.",
    },
    {
        "id": "nafsangy",
        "name": "محلل السلوك (اسم مؤقت)",
        "role": "تحليل السلوك ولغة الجسد والتواصل (غير طبي)",
        "icon": "🧩",
        "color": "#c084fc",
        "description": "يحلّل أسلوب الكلام والنبرة وإشارات الوجه والعينين ولغة الجسد في الصور والفيديو (إنسان أو حيوان) بتعاطف ودون أي تشخيص طبي أو نفسي قاطع.",
    },
    {
        "id": "hr_modarreb",
        "name": "تدريب وجودة HR (اسم مؤقت)",
        "role": "تأهيل وتقييم الوكلاء تحت المدير العام",
        "icon": "🎓",
        "color": "#f59e0b",
        "description": "تحت المدير مباشرة: يدرّب أي وكيل جديد على قواعد المشروع وحدود اختصاصه، يقيّم شغل الكل بمعيار 100% (يرفض ما دون ذلك حتى 3 مراجعات).",
    },
    {
        "id": "moragaa",
        "name": "مراجع الذاكرة والنماذج (اسم مؤقت)",
        "role": "مراجعة دورية كل 3 أيام (بموافقة المالك)",
        "icon": "🗂️",
        "color": "#fb923c",
        "description": "يفحص دورياً (كل 72 ساعة وليس كل رسالة) النماذج الميتة/الضعيفة والدروس المكررة أو المتعارضة في الذاكرة العامة — ولا يحذف شيئاً إلا بموافقتك.",
    },
]

_AGENT_MAP = {a["id"]: a for a in AGENT_ROSTER}
_CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```")

_CODE_WORDS = ("كود", "برمج", "عدل", "تعديل", "اكتب", "أصلح", "اصلح", "خطأ", "خطا", "traceback", "bug", "error", "refactor", "```", "leetcode", "codeforces", "خوارزم")
_SEARCH_WORDS = ("ابحث", "بحث", "github", "جيتهب", "مستودع", "ملف", "المشروع", "شغال ازاي", "ويب", "انترنت", "نت", "search", "repo")
_MEDIA_WORDS = ("صورة", "صور", "ارسم", "ولد صورة", "ولّد صورة", "فيديو", "image", "draw", "generate image", "video", "youtube", "مونتاج", "توليد فيديو")
_BEHAVIOR_WORDS = ("سلوك", "لغة جسد", "ملامح", "حركة عين", "نفسي", "شخصية", "حيوان", "قطة", "كلب", "مشاعر", "نبرة", "body language", "behavior", "emotion", "expression")
_HR_WORDS = ("hr", "تقييم الوكلاء", "وكيل جديد", "تدريب وكيل", "تأهيل", "مهام الوكلاء", "تداخل الاختصاصات")
_AUDIT_WORDS = ("نموذج ميت", "نماذج بايظة", "مراجعة دورية", "دروس مكررة", "مراجعة الذاكرة", "audit models", "dead model")
_MEMORY_WORDS = ("ذاكرة", "تفتكر", "تعلم", "اتعلم", "درس", "تذكر", "memory", "lesson", "remember")
_SEC_WORDS = ("أمان", "امان", "نسخ احتياطي", "درايف", "drive", "backup", "ثغرة", "مفتاح", "توكن", "token", "security", "حساب")
_LINK_WORDS = ("افتح", "شغل", "اربط", "تطبيق", "أداة", "اداة", "تثبيت", "open", "install", "plugin", "termux")

_AMBIGUOUS_HINTS = ("اعمل لي مشروع", "اعمل تطبيق", "طورلي كله", "غير كل حاجة", "ابنيلي نظام", "عدّل كله")


def get_agent(agent_id: str) -> dict[str, str]:
    return dict(_AGENT_MAP.get(agent_id) or _AGENT_MAP["bashmodeer"])


def assign_agents(prompt: str, session_repo: str = "", tier: str = "fast", has_media: bool = False) -> dict[str, Any]:
    """Choose the lead specialist and whether independent reviewer مدققكو should run."""
    text = (prompt or "").strip()
    low = text.lower()

    if any(w in low for w in _HR_WORDS):
        specialist = "hr_modarreb"
    elif any(w in low for w in _AUDIT_WORDS):
        specialist = "moragaa"
    elif any(w in low for w in _BEHAVIOR_WORDS):
        specialist = "nafsangy"
    elif has_media or any(w in low for w in _MEDIA_WORDS):
        specialist = "baseerangy"
    elif any(w in low for w in _SEC_WORDS):
        specialist = "mahmeeko"
    elif any(w in low for w in _CODE_WORDS):
        specialist = "mohandisko"
    elif session_repo or any(w in low for w in _SEARCH_WORDS):
        specialist = "bahthangy"
    elif any(w in low for w in _MEMORY_WORDS):
        specialist = "zekrayato"
    elif any(w in low for w in _LINK_WORDS):
        specialist = "marbootko"
    else:
        specialist = "bashmodeer"

    # Maker ≠ Checker rule: run independent reviewer مدققكو ONLY on substantive/risky turns
    # (never triple-bill free quota on casual greetings or simple /calc).
    needs_review = (
        tier == "deep"
        or specialist in ("mohandisko", "mahmeeko")
        or any(w in low for w in ("راجع", "تحقق", "تأكد", "pr", "pull request", "ثغرة", "خطأ", "bug"))
    )

    # Confirm Intent check for very broad/underspecified build requests
    confirm_needed = (
        len(text) < 70
        and any(h in low for h in _AMBIGUOUS_HINTS)
        and not session_repo
        and "؟" not in text
    )

    return {
        "manager": get_agent("bashmodeer"),
        "specialist": get_agent(specialist),
        "reviewer": get_agent("modakikko") if needs_review else None,
        "needs_review": needs_review,
        "confirm_needed": confirm_needed,
    }


def auto_selftest_code_blocks(reply_text: str) -> dict[str, Any]:
    """Run real syntax self-tests on Python & JavaScript fenced code blocks inside the reply."""
    checked = 0
    passed = 0
    errors: list[str] = []
    node_bin = shutil.which("node")

    for match in _CODE_FENCE_RE.finditer(reply_text or ""):
        lang = (match.group(1) or "").strip().lower()
        code = match.group(2) or ""
        if len(code.strip()) < 10:
            continue
        if lang in ("py", "python", "python3"):
            checked += 1
            try:
                compile(code, "<zimil_selftest.py>", "exec")
                passed += 1
            except SyntaxError as exc:
                errors.append(f"Python syntax line {exc.lineno}: {exc.msg}")
        elif lang in ("js", "javascript", "node") and node_bin:
            checked += 1
            tmp_path = ""
            try:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
                    fh.write(code)
                    tmp_path = fh.name
                proc = subprocess.run([node_bin, "--check", tmp_path], capture_output=True, text=True, timeout=5)
                if proc.returncode == 0:
                    passed += 1
                else:
                    msg = (proc.stderr or proc.stdout or "syntax error").strip().splitlines()
                    errors.append("JS syntax: " + (msg[-1][:140] if msg else "error"))
            except Exception:
                pass
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

    return {
        "checked": checked,
        "passed": passed,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def score_confidence(
    reply_text: str,
    tools_used: list[str],
    selftest: dict[str, Any] | None = None,
    source: str = "",
) -> dict[str, str]:
    """Produce an honest confidence badge for the response."""
    low = (reply_text or "").lower()
    if selftest and selftest.get("checked", 0) > 0 and not selftest.get("ok", True):
        return {"level": "low", "badge": "🔴", "label": "يحتاج تصحيح (خطأ نحوي مكتشف)"}
    if "غير مؤكد" in low or "غير متاح" in low or "تعذر" in low:
        return {"level": "medium", "badge": "🟡", "label": "جزئي / به نقاط تحتاج تأكيد"}
    if source == "demo-local" and not tools_used:
        return {"level": "medium", "badge": "🟡", "label": "معاينة محلية (بدون API)"}
    if tools_used or (selftest and selftest.get("checked", 0) > 0 and selftest.get("ok", True)):
        return {"level": "high", "badge": "🟢", "label": "موثّق بأداة / فحص فعلي"}
    return {"level": "medium", "badge": "🟡", "label": "تحليل عام (يُفضّل التحقق العملي)"}
