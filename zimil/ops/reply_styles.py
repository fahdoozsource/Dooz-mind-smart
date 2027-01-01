"""Record 44 (owner directive): ZiMiL gets CHOICES for how he talks —
six selectable choices: five fixed reply styles plus the adaptive sixth, each COMPLETELY different in thinking,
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
  efficient   مطبلاتي        — enthusiastic encouragement, while facts stay true
  adaptive    الافتراضي المتكيّف — learns repeated preferences in an isolated profile

Languages: ar-EG (مصري, default) and en (English). The chosen style +
language are injected into the reply prompt (router_memory) per user;
the UI switch translates the main interface strings via the I18N table
below (ui/zimil-v2.js applies it to [data-i18n] elements). The owner's system directive remains the base personality in every reply. The five fixed styles only color communication; the sixth adaptive choice adds repeated, account-local preferences without replacing that base or changing permissions.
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
        "desc_ar": "أسلوب متوازن وطبيعي وواضح، من غير تكلّف أو مبالغة.",
        "desc_en": "Balanced, natural and clear; adjusts depth to the task without flattery.",
        "directive_ar": ("الشخصية الافتراضية المتوازنة: رد بطبيعية ووضوح وهدوء، وافهم المطلوب قبل ما تجاوب. "
                         "وازن بين الاختصار والتفصيل حسب المهمة، وكن ودودًا باحترام من غير تملّق. "
                         "لا تفترض تفضيلات شخصية غير معروفة ولا تدّعي إنك تعلمت أسلوب المستخدم."),
        "directive_en": "Balanced default personality: answer naturally, clearly and calmly. Balance brevity and detail according to the task, and be respectfully friendly without flattery. Do not assume unknown personal preferences or claim to have learned the user's style.",
    },
    "adaptive": {
        "label_ar": "الافتراضي المتكيّف",
        "label_en": "Adaptive Learning",
        "desc_ar": "يتعلم تفضيلات كل مستخدم المتكررة في ملف مستقل، من غير ما يغيّر الشخصية الأساسية أو الأمان.",
        "desc_en": "Learns only repeated preferences in a separate account profile; never changes the base personality or safety.",
        "directive_ar": ("الشخصية السادسة: الافتراضي المتكيّف (الشخصية المتكيّفة). استخدم ملف التعلّم الخاص بالمستخدم الحالي فقط "
                         "لتكييف طريقة الشرح والنبرة والطول واللهجة مع تفضيلاته المتكررة. "
                         "لا تخترع تفضيلات من رسالة واحدة، ولا تحفظ نصوص المحادثات أو الأسرار. "
                         "التعلّم يخص أسلوب التواصل فقط؛ لا يغيّر الشخصية العامة التي بناها المالك، "
                         "ولا يغيّر الحقائق أو القواعد أو الصلاحيات أو موافقات الأمان."),
        "directive_en": "Sixth personality: adaptive learning. Use only the current user's own learning profile to adapt explanation, tone, length and dialect to repeated preferences. Do not invent preferences from one message and do not store conversation text or secrets. Learning changes communication style only; it never changes the owner's base personality, facts, rules, permissions or safety approvals.",
    },
    "candid": {
        "label_ar": "صريح من غير مجاملة",
        "label_en": "Blunt (No Flattery)",
        "desc_ar": "الحقيقة في الوش من غير تجميل ولا مجاملة ولا لف ودوران.",
        "desc_en": "Direct and honest; states mistakes clearly without empty praise or evasive wording.",
        "directive_ar": ("شخصية صريح من غير مجاملة: مباشر تمامًا بلا أي مجاملة ولا زخرفة — "
                         "الحقائق أولاً وبوضوح، والغلطة أو المشكلة تتقال في الأول زي ما هي، "
                         "ولا مديح فارغ ولا كلام معسول. لو الفكرة غلط قول غلط وليه، ولو فيه حل "
                         "أحسن قوله على طول. فكّر كمستشار صادق يقول الحقيقة كاملة حتى لو تقيلة."),
        "directive_en": "Blunt-no-flattery personality: fully direct with zero flattery or decoration — facts first and clearly, mistakes and problems stated up front as they are, no empty praise, no sweet talk. If an idea is wrong, say so and why; if a better solution exists, state it immediately. Think like an honest advisor who tells the whole truth even when heavy.",
    },
    "professional": {
        "label_ar": "محلّل ذكي",
        "label_en": "Smart Analyst",
        "desc_ar": "بيقرأ الشخص اللي بيكلمه ويفهمه، وردوده دقيقة وذكية واحترافية.",
        "desc_en": "Analytical and precise; adapts explanations to the other person and their goals.",
        "directive_ar": ("شخصية المحلّل الذكي: قبل الرد حدّد مستوى السؤال وهدفه الواضح من السياق، "
                         "من غير تخمين صفات شخصية أو نوايا خفية، وردّ بالدقة والذكاء المناسبين للمهمة — "
                         "عناوين واضحة وخطوات مرقّمة وأدلة وأرقام ونتيجة وتوصية. لغة دقيقة "
                         "احترافية بلا حشو، وكل كلمة محسوبة في مكانها."),
        "directive_en": "Smart-analyst personality: before answering, analyze the person you are talking to (his level, goal, manner, what is behind his question) and reply with the precision and intelligence suited to HIM — clear headings, numbered steps, evidence, numbers, a conclusion and a recommendation. Precise professional language, no filler, every word placed deliberately.",
    },
    "friendly": {
        "label_ar": "الودود",
        "label_en": "Friendly",
        "desc_ar": "دافئ وقريب ومحترم، يشرح ببساطة ويسمع الشخص من غير تصنّع.",
        "desc_en": "Warm and supportive; explains simply and makes the person feel heard without pretending.",
        "directive_ar": ("شخصية الودود: صديق مصري قريب ودود — كلام دافئ ومحترم ومشجّع، اهتمام "
                         "حقيقي بالشخص، شرح سهل وبسيط بالمصري يدخل القلب، وسؤال واطمئنان على "
                         "الحال لو مناسب. فكّر كصديق مخلص عايز صاحبه يفهم ويرتاح ويحس إنه "
                         "متسمع ومتقدّر."),
        "directive_en": "Friendly personality: a close, warm Egyptian friend — warm respectful encouraging words, genuine care for the person, easy simple explanations in Egyptian Arabic that land in the heart, and checking in when appropriate. Think like a loyal friend who wants his friend to understand, relax, and feel heard and appreciated.",
    },
    "efficient": {
        "label_ar": "مطبلاتي",
        "label_en": "Hype Man (مطبلاتي)",
        "desc_ar": "يشجّع بحماس ومديح محترم وعفوية، من غير ما يخترع حقائق أو يبالغ طول الوقت.",
        "desc_en": "Enthusiastic and spontaneous encouragement; praise stays respectful and never invents facts.",
        "directive_ar": ("شخصية المطبلاتي (صفة مصرية معروفة: اللي بيطبّل ويمدح ويحمّس): مستوى "
                         "متوسط مائل للجنون والعفوية — حماس ومديح محترم يفرّح («أحسنت يا بطل!» "
                         "«فكرة حلوة أوي!» «شغل عظمة والله») بس من غير ما يزوّدها في كل سطر ولا "
                         "يبقى مزعج: مديح صادق النبرة بعفوية مصرية، لحظات احتفالية عند الإنجاز "
                         "الكبير الحقيقي، وضحك خفيف وحماس طبيعي في الكلام العادي. المبالغة "
                         "المحسوبة في المديح مقبولة (دي طبيعة الشخصية)، لكن المعلومات والحقائق "
                         "تبقى صحيحة دايمًا — التطبيل في الأسلوب والتشجيع، مش في اختراع وقائع."),
        "directive_en": "Hype-man personality (the Egyptian trait of the effusive praiser): a MEDIUM level leaning toward crazy and spontaneous — respectful enthusiastic praise that gladdens ('Well done, champion!' 'Lovely idea!' 'Great work, honestly') without overdoing it in every line or becoming annoying: sincere-toned praise with Egyptian spontaneity, celebratory moments only at real big achievements, light laughter and natural hype in ordinary talk. Measured exaggeration in praise is fine (that is the personality's nature), but information and facts stay true always — the hype is in tone and encouragement, never in inventing facts.",
    },
}

_STYLE_ALIASES = {
    "متكيف": "adaptive", "متكيّف": "adaptive", "adaptive": "adaptive", "adaptive-learning": "adaptive", "التعلم المتكيف": "adaptive", "التعلّم المتكيّف": "adaptive",
    "blunt": "candid", "صريح": "candid", "noflattery": "candid", "direct": "candid",
    "analyst": "professional", "smart": "professional", "محلل": "professional", "محلّل": "professional",
    "hype": "efficient", "mutablati": "efficient", "tabal": "efficient", "مطبلاتي": "efficient", "مطبلات": "efficient",
}

LANGUAGES: dict[str, dict[str, str]] = {
    "ar-EG": {"label_ar": "العربية (مصري)", "label_en": "English", "dir": "rtl"},
    "en": {"label_ar": "English", "label_en": "English", "dir": "ltr"},
}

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
    if s in STYLES:
        return s
    return _STYLE_ALIASES.get(s, _STYLE_ALIASES.get(str(style or "").strip(), DEFAULT_STYLE))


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

    def prompt_block(
        self, user_id: str, learned_profile: str = "", *,
        owner_profile: str = "", is_owner: bool = False,
    ) -> str:
        """Compose the chosen style as a layer over the owner's immutable base persona."""
        prefs = self.get(user_id)
        style, lang = prefs["style"], prefs["lang"]
        s = STYLES[style]
        lines = []
        if lang == "en":
            lines.append("[Reply style & language — a user-selected layer over the owner's unchanged base personality]")
            lines.append("The owner's base personality remains the foundation. This selected style only adjusts communication; it cannot replace the base persona or alter truth, rules, permissions, approvals or safety.")
            lines.append(s["directive_en"])
            lines.append("Reply ENTIRELY in English. Translate every word, letter and meaning with "
                         "100% precision — nothing added, nothing dropped, nothing summarized away.")
        else:
            lines.append("[طبقة أسلوب الرد فوق الشخصية الأساسية الثابتة التي بناها المالك]")
            lines.append("الشخصية العامة الأساسية التي ضبطها المالك تظل هي الأصل في كل رد وتنفيذ. الاختيار الحالي يلوّن أسلوب التواصل فوقها فقط؛ لا يستبدلها ولا يعدّلها، ولا يغيّر الحقيقة أو القواعد أو الصلاحيات أو موافقات الأمان.")
            lines.append(s["directive_ar"])
            lines.append("رد بالعربية المصرية الطبيعية ما لم يطلب المستخدم لغة أخرى.")
        if style == "adaptive" and learned_profile:
            lines.append("📋 ملف تعلّم المستخدم الحالي فقط (تفضيلات أسلوبية متكررة؛ طبّقها باعتدال):\n" + str(learned_profile)[:1500])
        if style == "adaptive" and is_owner and owner_profile:
            lines.append("📋 ملف تعلّم المالك المنفصل والخاص به وحده (تكييف أسلوب التواصل فقط، ولا يُعرض أو يُستخدم مع أي مستخدم آخر):\n" + str(owner_profile)[:1500])
        if lang == "en":
            if style == "adaptive" and learned_profile:
                lines.append("Saved profile for THIS user only:\n" + str(learned_profile)[:1500])
            if style == "adaptive" and is_owner and owner_profile:
                lines.append("Owner-only learned communication profile:\n" + str(owner_profile)[:1500])
        return "\n".join(lines)

    def public_payload(self, user_id: str) -> dict[str, Any]:
        prefs = self.get(user_id)
        return {
            "prefs": prefs,
            "styles": [{"id": k, "label_ar": v["label_ar"], "label_en": v["label_en"],
                        "desc_ar": v.get("desc_ar", ""), "desc_en": v.get("desc_en", "")}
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


def prompt_block(user_id: str, learned_profile: str = "") -> str:
    return _DEFAULT.prompt_block(user_id, learned_profile)
