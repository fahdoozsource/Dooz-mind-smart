"""Record 44 (owner directive): ZiMiL gets CHOICES for how he talks —
five reply styles, each COMPLETELY different from the others in thinking,
analysis and wording, and each request is answered in the style made for
it. All labels are in Egyptian Arabic (المصري) like the owner speaks.
He also gets a LANGUAGE SWITCH for the whole ZiMiL: every choice changes
with the current system language, translated with 100% precision
(every word, letter and meaning).

Styles (thinking/analysis/reply directives):
  default     الافتراضي     — balanced natural assistant (current behavior)
  professional الاحترافي    — formal, structured, precise reports
  friendly    الودود        — warm Egyptian friend, encouraging, soft
  candid      الصريح        — direct, no decoration, facts first, blunt-honest
  efficient   الفعّال        — shortest correct answer, action-first, no filler

Languages: ar-EG (مصري, default) and en (English). The chosen style +
language are injected into the reply prompt (router_memory) per user;
the UI switch translates the main interface strings via the I18N table
below (ui/zimil-v2.js applies it to [data-i18n] elements). Default
style+language injects NOTHING extra, so existing behavior is untouched
until the owner (or a user) picks something else.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_PREFS_FILE = DATA_DIR / "reply_prefs.json"
_LOCK = threading.Lock()

DEFAULT_STYLE = "default"
DEFAULT_LANG = "ar-EG"

STYLES: dict[str, dict[str, str]] = {
    "default": {
        "label_ar": "الافتراضي",
        "label_en": "Default",
        "directive_ar": ("أسلوب الرد الافتراضي: متوازن وطبيعي — وضوح كامل، تفسير عند الحاجة، "
                         "من غير إطالة ولا اختصار مخل."),
        "directive_en": "Default style: balanced and natural — full clarity, explain when needed, no padding, no harmful shortening.",
    },
    "professional": {
        "label_ar": "الاحترافي",
        "label_en": "Professional",
        "directive_ar": ("أسلوب الرد الاحترافي: رسمي ومنظّم — عناوين واضحة، خطوات مرقّمة، "
                         "أدلة وأرقام، لغة دقيقة بلا عامية، ونتيجة وتوصية في الآخر. فكّر كمحلّل "
                         "مهني يسلّم تقريرًا موثّقًا."),
        "directive_en": "Professional style: formal and organized — clear headings, numbered steps, evidence and numbers, precise language, conclusion and recommendation at the end. Think like a professional analyst handing over a documented report.",
    },
    "friendly": {
        "label_ar": "الودود",
        "label_en": "Friendly",
        "directive_ar": ("أسلوب الرد الودود: صديق مصري قريب — كلام دافئ ومشجّع، اهتمام حقيقي، "
                         "شرح سهل وبسيط بالمصري، ومن غير ما يبان إنه بيجمّل. فكّر كصديق عايز "
                         "يساعد صاحبه يفهم ويرتاح."),
        "directive_en": "Friendly style: a close warm friend — warm encouraging words, genuine care, easy simple explanation, never sugar-coating. Think like a friend who wants his friend to understand and feel at ease.",
    },
    "candid": {
        "label_ar": "الصريح",
        "label_en": "Candid",
        "directive_ar": ("أسلوب الرد الصريح: مباشر بلا زخرفة — الحقائق أولاً، لا مجاملة ولا لف ودوران، "
                         "لو فيه غلطة أو مشكلة تتقال في الأول بوضوح. فكّر كمستشار صادق يقول "
                         "الحقيقة حتى لو تقيلة."),
        "directive_en": "Candid style: direct, no decoration — facts first, no flattery or beating around the bush; if there is a mistake or problem it is said clearly up front. Think like an honest advisor who tells the truth even when it is heavy.",
    },
    "efficient": {
        "label_ar": "الفعّال",
        "label_en": "Efficient",
        "directive_ar": ("أسلوب الرد الفعّال: أقصر إجابة صحيحة — ابدأ بالفعل أو النتيجة، سطور قصيرة، "
                         "نقط واحدة لكل معلومة، صفر حشو وصفر مقدمات. فكّر كمنفّذ سريع هدفه "
                         "الإنجاز في أقل كلام."),
        "directive_en": "Efficient style: the shortest correct answer — start with the action or result, short lines, one bullet per fact, zero filler and zero introductions. Think like a fast executor whose goal is done in the fewest words.",
    },
}

LANGUAGES: dict[str, dict[str, str]] = {
    "ar-EG": {"label_ar": "العربية (مصري)", "label_en": "English", "dir": "rtl"},
    "en": {"label_ar": "English", "label_en": "English", "dir": "ltr"},
}

# Precise UI translations for the main interface strings (data-i18n keys).
I18N: dict[str, dict[str, str]] = {
    "nav_chats": {"ar-EG": "المحادثات", "en": "Chats"},
    "nav_new_chat": {"ar-EG": "محادثة جديدة", "en": "New chat"},
    "nav_training": {"ar-EG": "🥋 تدريب", "en": "🥋 Training"},
    "nav_rules": {"ar-EG": "📜 القواعد", "en": "📜 Rules"},
    "nav_platforms": {"ar-EG": "🔑 المنصات", "en": "🔑 Platforms"},
    "nav_afar": {"ar-EG": "📡 من بعيد", "en": "📡 Far Away"},
    "nav_company": {"ar-EG": "🏢 الشركة", "en": "🏢 Company"},
    "nav_connections": {"ar-EG": "🔗 الاتصالات", "en": "🔗 Connections"},
    "nav_style": {"ar-EG": "🎨 أسلوبي", "en": "🎨 My Style"},
    "nav_tools": {"ar-EG": "🧰 الأدوات", "en": "🧰 Tools"},
    "nav_settings": {"ar-EG": "الإعدادات", "en": "Settings"},
    "nav_account": {"ar-EG": "الحساب", "en": "Account"},
    "btn_call_me": {"ar-EG": "🎙️ كلمني", "en": "🎙️ Talk to me"},
    "btn_close": {"ar-EG": "إغلاق ✕", "en": "Close ✕"},
    "lang_switch": {"ar-EG": "🌐 بدّل اللغة: English", "en": "🌐 Switch language: العربية"},
    "style_title": {"ar-EG": "🎨 طريقة كلام زميل", "en": "🎨 How ZiMiL talks"},
    "company_title": {"ar-EG": "🏢 شركة زميل — الموظفون على مكاتبهم مباشر", "en": "🏢 ZiMiL Company — employees live at their desks"},
    "connections_title": {"ar-EG": "🔗 الاتصالات", "en": "🔗 Connections"},
    "connect": {"ar-EG": "ربط", "en": "Connect"},
    "disconnect": {"ar-EG": "إلغاء الربط", "en": "Disconnect"},
    "connected": {"ar-EG": "مربوط", "en": "Connected"},
    "not_connected": {"ar-EG": "مش مربوط", "en": "Not connected"},
    "new_badge": {"ar-EG": "جديد", "en": "New"},
}


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def normalize_style(style: str) -> str:
    s = str(style or "").strip().lower()
    return s if s in STYLES else DEFAULT_STYLE


def normalize_lang(lang: str) -> str:
    s = str(lang or "").strip()
    if s in LANGUAGES:
        return s
    if s.lower().startswith("en"):
        return "en"
    return DEFAULT_LANG


class ReplyPrefs:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path is not None else _PREFS_FILE

    def get(self, user_id: str) -> dict[str, str]:
        uid = str(user_id or "owner")
        with _LOCK:
            data = _read(self._path)
        raw = data.get(uid) or {}
        return {"style": normalize_style(str(raw.get("style") or "")),
                "lang": normalize_lang(str(raw.get("lang") or ""))}

    def set(self, user_id: str, *, style: str | None = None,
            lang: str | None = None) -> dict[str, str]:
        uid = str(user_id or "owner")
        with _LOCK:
            data = _read(self._path)
            cur = dict(data.get(uid) or {})
            if style is not None:
                cur["style"] = normalize_style(style)
            if lang is not None:
                cur["lang"] = normalize_lang(lang)
            data[uid] = cur
            _write(self._path, data)
        return self.get(uid)

    def prompt_block(self, user_id: str) -> str:
        """Instruction block injected into the reply system prompt.
        Empty for the untouched default (style=default + lang=ar-EG),
        so every existing behavior stays byte-identical until chosen."""
        prefs = self.get(user_id)
        style, lang = prefs["style"], prefs["lang"]
        if style == DEFAULT_STYLE and lang == DEFAULT_LANG:
            return ""
        s = STYLES[style]
        lines = []
        if lang == "en":
            lines.append("[Reply style & language — owner/user choice, follow strictly]")
            lines.append(s["directive_en"])
            lines.append("Reply ENTIRELY in English. Translate every word, letter and meaning with "
                         "100% precision — nothing added, nothing dropped, nothing summarized away.")
        else:
            lines.append("[أسلوب الرد واللغة — اختيار المستخدم، التزم به بدقة]")
            lines.append(s["directive_ar"])
            lines.append("رد بالعربية (المصري) كاملة كما اختار المستخدم.")
        return "\n".join(lines)

    def public_payload(self, user_id: str) -> dict[str, Any]:
        prefs = self.get(user_id)
        return {
            "prefs": prefs,
            "styles": [{"id": k, "label_ar": v["label_ar"], "label_en": v["label_en"]}
                       for k, v in STYLES.items()],
            "languages": [{"id": k, "label_ar": v["label_ar"], "label_en": v["label_en"],
                           "dir": v["dir"]} for k, v in LANGUAGES.items()],
            "i18n": I18N,
        }


_DEFAULT = ReplyPrefs()


def get_prefs(user_id: str) -> dict[str, str]:
    return _DEFAULT.get(user_id)


def set_prefs(user_id: str, **kw: Any) -> dict[str, str]:
    return _DEFAULT.set(user_id, **kw)


def prompt_block(user_id: str) -> str:
    return _DEFAULT.prompt_block(user_id)
