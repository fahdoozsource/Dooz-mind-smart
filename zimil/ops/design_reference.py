"""Record 52 (owner): the internal DESIGN REFERENCE library.

The reviewed design videos all pointed at one cure for "every AI site
looks like every other AI site": choose references BY PROJECT TYPE —
palettes, fonts, type styles and motion notes matched to what the
project actually is — instead of one default purple-gradient template
for everything. This module is ZiMiL's own starter library, written
in-house (no copied assets, no external downloads): per project type,
curated Arabic-friendly fonts, real hex palettes, style directions,
motion notes, and explicit anti-tells the design reviewer checks.

It does not pretend to be 194 palettes; it is a solid, honest base the
brain grows daily (research findings feed it). The design reviewer
reads it before judging, and the intake asks the requester what THEY
like — the library suggests, the owner/requester decides.
"""

from __future__ import annotations

import re
from typing import Any

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

CATEGORIES: dict[str, dict[str, Any]] = {
    "site": {
        "title_ar": "موقع عام/تعريفي",
        "keywords": ("موقع", "site", "صفحة", "هبوط", "landing"),
        "styles_ar": ["واضح وعملي بعناوين كبيرة وتباين قوي", "محرري (مجلة) بخط أنيق ومساحات بيضاء واسعة", "داكن فاخر بإضاءات مركزة ونص ذهبي خفيف"],
        "palettes": [
            {"name_ar": "بحري موثوق", "colors": ["#0B3C5D", "#1D70A2", "#F4F7FA", "#E8B54D"], "use_ar": "شركات وخدمات: كحلي أساسي + لبني داعم + لمسة ذهبية واحدة"},
            {"name_ar": "رمل دافئ", "colors": ["#3E2F23", "#A67C52", "#F5EFE6", "#7A8B6F"], "use_ar": "براندات طبيعية/طعام: بني دافئ + أخضر زيتوني هادئ"},
            {"name_ar": "داكن سينمائي", "colors": ["#121417", "#23272E", "#F2F3F5", "#E4572E"], "use_ar": "محتوى بصري وفيديو: أسود غير حالك + برتقالي ناري كنقطة تركيز"},
        ],
        "fonts_ar": [("Cairo", "عناوين وبودي عربي حديث"), ("Amiri", "عناوين تحريرية كلاسيكية"), ("Inter", "نصوص لاتينية وأرقام")],
        "motion_ar": ["ظهور تدريجي خفيف للعناوين عند التمرير مرة واحدة", "حركة صورة المنتج مع التمرير في الأقسام البيعية بس"],
        "anti_tells_ar": ["ممنوع التدرّج البنفسجي الافتراضي + الكروت الزجاجية في كل حتة", "ممنوع نفس ترتيب (هيرو/مميزات/آراء/أسعار) بلا تغيير حسب المحتوى الحقيقي"],
    },
    "shop": {
        "title_ar": "متجر إلكتروني",
        "keywords": ("متجر", "shop", "store", "بيع", "منتجات"),
        "styles_ar": ["تجاري واضح: صور كبيرة وأسعار بارزة وزر شراء واحد واضح", "بوتيك فاخر بمساحات واسعة وخطوط رفيعة"],
        "palettes": [
            {"name_ar": "تجاري عالي التباين", "colors": ["#111111", "#FFFFFF", "#D92323", "#F2B705"], "use_ar": "عروض وخصومات: أسود/أبيض + أحمر للشراء + أصفر للتنبيه"},
            {"name_ar": "طبيعي هادئ", "colors": ["#2E4036", "#8FA998", "#F7F3EA", "#C08552"], "use_ar": "منتجات طبيعية وعناية: أخضر غابي + بيج دافئ"},
        ],
        "fonts_ar": [("Tajawal", "أزرار وأسعار واضحة"), ("Cairo", "عناوين المنتجات")],
        "motion_ar": ["تكبير خفيف لصورة المنتج عند المرور عليها", "انتقال ناعم بين صور المنتج"],
        "anti_tells_ar": ["ممنوع أيقونات مميزات قالبية بلا محتوى حقيقي وراها", "الأسعار والشحن والأزرار لازم تبان كمعلومة حقيقية مش زينة"],
    },
    "app": {
        "title_ar": "أبلكيشن/برنامج",
        "keywords": ("ابلكيشن", "أبلكيشن", "تطبيق", "app", "برنامج"),
        "styles_ar": ["مبسّط ومسطّح بأزرار كبيرة ولمس", "داكن ليلي مريح للعين"],
        "palettes": [
            {"name_ar": "واضح ليلي", "colors": ["#0F172A", "#1E293B", "#38BDF8", "#F8FAFC"], "use_ar": "أدوات يومية: كحلي غامق + سماوي للتركيز"},
            {"name_ar": "نهاري منعش", "colors": ["#FFFFFF", "#EEF6F3", "#0E9F6E", "#123332"], "use_ar": "صحة وعادات: أبيض + أخضر حيوي"},
        ],
        "fonts_ar": [("IBM Plex Sans Arabic", "نصوص واجهات مقروءة"), ("Cairo", "عناوين الشاشات")],
        "motion_ar": ["انتقالات شاشات قصيرة (<300ms) مش حركات استعراضية", "اهتزاز لمسي صغير عند نجاح إجراء"],
        "anti_tells_ar": ["ممنوع شاشات زينة بلا وظيفة", "كل زر لازم يشتغل فعليًا — مفيش أزرار وهمية"],
    },
    "game": {
        "title_ar": "لعبة",
        "keywords": ("لعبه", "لعبة", "game", "ألعاب"),
        "styles_ar": ["مرح بألوان متشبعة وأشكال دائرية", "مظلم بتحدي عالي وتباين حاد"],
        "palettes": [
            {"name_ar": "مرح متشبع", "colors": ["#FFD166", "#FF6B6B", "#4ECDC4", "#1A535C"], "use_ar": "ألعاب جماهيرية: أصفر/مرجاني/فيروزى حيوي"},
            {"name_ar": "ليل النيون", "colors": ["#0B0B1E", "#3A0CA3", "#F72585", "#4CC9F0"], "use_ar": "تحدي وسرعة: داكن عميق + نيون وردي/سماوي (استثناء مقصود من قاعدة «ممنوع التدرج» لأنه هوية اللعبة نفسها)"},
        ],
        "fonts_ar": [("Cairo", "قوائم وواجهات واضحة"), ("Rubik", "أزرار ونقاط")],
        "motion_ar": ["حركة الشخصية الأساسية هدف التجربة نفسها", "اهتزاز شاشة محسوب عند الضربات المهمة بس"],
        "anti_tells_ar": ["ممنوع قوالب ألعاب جاهزة بنفس الأعداء والخرائط", "التحكم لازم يتحسس بضغطة حقيقية في الساند بوكس"],
    },
    "video": {
        "title_ar": "فيديو ومحتوى مرئي",
        "keywords": ("فيديو", "ريلز", "مونتاج", "video", "اعلان"),
        "styles_ar": ["قصصي بصوت بشري وقطع قريبة على الوجوه", "تفاعلي بسرعة عالية ونصوص كبيرة على الشاشة"],
        "palettes": [
            {"name_ar": "دافئ قصصي", "colors": ["#2B2118", "#8A5A33", "#F3E5D0", "#C4572A"], "use_ar": "قصص وتجارب شخصية: بني دافئ سينمائي"},
            {"name_ar": "حاد إعلاني", "colors": ["#101010", "#EDEDED", "#FF3D2E", "#FFC53D"], "use_ar": "إعلانات: أسود خالص + أحمر صارخ + أصفر لفت الانتباه"},
        ],
        "fonts_ar": [("Cairo", "نصوص على الشاشة كبيرة"), ("Amiri", "عناوين قصصية")],
        "motion_ar": ["قطع على إيقاع الكلام مش إيقاع ثابت", "توهج خفيف على الكلمات المفتاحية لحظة نطقها"],
        "anti_tells_ar": ["ممنوع صوت آلي موحّد النبرة على فيديو كامل", "ممنوع مخزون صور عام لا علاقة له بالمشهد الحقيقي"],
    },
    "image": {
        "title_ar": "صورة/بوستر",
        "keywords": ("صوره", "صورة", "بوستر", "image", "تصميم بصري"),
        "styles_ar": ["تصويري واقعي بإضاءة طبيعية", "مرسوم بضربات فرشاة واضحة"],
        "palettes": [
            {"name_ar": "ذهبي غامق", "colors": ["#1C1917", "#78716C", "#D6B25E", "#F5F0E8"], "use_ar": "بوسترات فاخرة: أسود دافئ + ذهبي"},
            {"name_ar": "صباحي ناعم", "colors": ["#FFF7ED", "#FDBA74", "#9A3412", "#475569"], "use_ar": "منشورات خفيفة: كريمي + برتقالي ناعم"},
        ],
        "fonts_ar": [("Amiri", "عناوين البوستر"), ("Cairo", "نصوص ثانوية")],
        "motion_ar": ["ثبات الصورة نفسها؛ الحركة في بدائل الفيديو بس"],
        "anti_tells_ar": ["ممنوع وجه/أيدي مشوهة بلا مراجعة بشرية", "النصوص جوّه الصورة لازم تتقرأ حرفيًا قبل التسليم"],
    },
}


def _norm_key(text: str) -> str:
    s = str(text or "")
    for a, b in (("إ", "ا"), ("أ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        s = s.replace(a, b)
    return s.lower()


def category_for(text: str) -> str:
    t = _norm_key(text)
    best, best_at = "site", 10 ** 9
    for key, cat in CATEGORIES.items():
        for w in cat["keywords"]:
            idx = t.find(_norm_key(str(w)))
            if idx >= 0 and idx < best_at:
                best, best_at = key, idx
    return best


def reference_card(text: str) -> dict[str, Any]:
    """Full reference card for a project described in words."""
    key = category_for(text)
    cat = CATEGORIES[key]
    return {
        "ok": True,
        "category": key,
        "title_ar": cat["title_ar"],
        "styles_ar": cat["styles_ar"],
        "palettes": cat["palettes"],
        "fonts": [{"family": f, "use_ar": u} for f, u in cat["fonts_ar"]],
        "motion_ar": cat["motion_ar"],
        "anti_tells_ar": cat["anti_tells_ar"],
        "recommendation_ar": (
            f"لنوع «{cat['title_ar']}» ابدأ بستايل: {cat['styles_ar'][0]}؛ "
            f"وباليتة «{cat['palettes'][0]['name_ar']}» ({cat['palettes'][0]['use_ar']})؛ "
            f"وخط {cat['fonts_ar'][0][0]}. وبعدين عدّل حسب ذوق صاحب الطلب اللي سألناه الأول."
        ),
    }


def validate_library() -> list[str]:
    """Integrity check used by tests: hex colors, fonts, anti-tells."""
    problems: list[str] = []
    for key, cat in CATEGORIES.items():
        if not cat.get("palettes"):
            problems.append(f"{key}: مفيش باليتات")
        for pal in cat.get("palettes") or []:
            for c in pal.get("colors") or []:
                if not _HEX_RE.match(str(c)):
                    problems.append(f"{key}/{pal.get('name_ar')}: لون غلط {c}")
        if not cat.get("fonts_ar"):
            problems.append(f"{key}: مفيش خطوط")
        if not cat.get("anti_tells_ar"):
            problems.append(f"{key}: مفيش قواعد ضد القوالب")
    return problems
