"""ZiMiL v2.4.2 Ad Campaign Studio (`ad_studio.py`).

Generates a complete, ready-to-publish ad pack locally with ZERO mandatory API cost:
- 3 scroll-stopping Hooks (first 3 seconds)
- Short & Long Arabic ad copy + CTA
- Timed Reels / TikTok / Shorts video script (0-3s / 3-10s / 10-20s / 20-30s)
- Visual Image Prompt ready to send directly to `رسّام` (`generate_image` / FLUX.1)
- Audience targeting ideas, Hashtags & A/B testing plan
- Honest Ad-Policy Compliance Check (flags risky claims like «مضمون 100%» before launch!)
- Persists campaign drafts in SQLite (`ad_campaigns` table).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

_PLATFORMS = {
    "facebook": {"label": "Facebook", "ratio": "4:5 / 1:1", "cta": "ابعت رسالة على الصفحة أو واتساب الآن"},
    "instagram": {"label": "Instagram Reels", "ratio": "9:16", "cta": "اكتب كلمة «تفاصيل» في الكومنت أو ابعت DM"},
    "tiktok": {"label": "TikTok", "ratio": "9:16", "cta": "اضغط على الرابط في البايو عشان تعرف السعر والعرض"},
    "youtube": {"label": "YouTube Shorts", "ratio": "9:16", "cta": "افتح الرابط في الوصف وابدأ فوراً"},
    "google": {"label": "Google Search", "ratio": "نصي", "cta": "اطلب الآن واحصل على رد سريع"},
    "telegram": {"label": "Telegram", "ratio": "1:1 / 16:9", "cta": "ادخل على البوت أو القناة من الزر تحت"},
}

_RISKY_AD_CLAIMS = (
    "مضمون 100%", "100% مضمون", "ربح مضمون", "ثراء سريع", "علاج نهائي", "يشفي من",
    "بدون أي مجهود", "خسارة 10 كيلو في يوم", "أرباح فورية", "guarantee 100%",
)


def _norm_platform(p: str) -> str:
    low = str(p or "").strip().lower()
    for k in _PLATFORMS:
        if k in low:
            return k
    if "فيس" in low:
        return "facebook"
    if "انست" in low or "إنست" in low or "ريل" in low:
        return "instagram"
    if "تيك" in low:
        return "tiktok"
    if "يوت" in low:
        return "youtube"
    if "جوجل" in low:
        return "google"
    if "تليج" in low or "تيليج" in low:
        return "telegram"
    return "facebook"


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ad_campaigns ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, product TEXT, platform TEXT, "
        "goal TEXT, payload_json TEXT, created_at TEXT DEFAULT (datetime('now')))"
    )


def build_ad_campaign(
    product: str,
    *,
    audience: str = "الجمهور المهتم في مصر والخليج",
    platform: str = "facebook",
    goal: str = "رسائل واتساب ومبيعات",
    tone: str = "مصري ودي ومقنع",
    offer: str = "",
    db_path: Path | None = None,
    user_id: str = "owner",
) -> dict[str, Any]:
    prod = str(product or "").strip()
    if not prod:
        raise ValueError("اكتب اسم المنتج أو الخدمة أولاً عشان أجهّزلك الحملة الإعلانية.")

    plat_key = _norm_platform(platform)
    plat = _PLATFORMS[plat_key]
    offer_line = f" العرض الحالي: {offer.strip()}." if offer.strip() else ""
    aud = audience.strip() or "الشباب والمهتمين بالشراء أونلاين"

    hooks = [
        f"لو لسه بتدور على حل عملي لـ {prod} من غير وجع دماغ — استنى 10 ثواني!",
        f"أكتر غلطة بتضيع فلوسك قبل ما تختار {prod} هي دي 👇",
        f"الفرق اللي بيخلي {prod} يوفّر عليك وقت ومجهود فعلاً من أول يوم.",
    ]

    short_copy = (
        f"بتفكر في {prod}؟{offer_line} مصمم خصيصاً لـ {aud} بأسلوب {tone} وجودة واضحة.\n"
        f"{plat['cta']}."
    )
    long_copy = (
        f"{hooks[0]}\n\n"
        f"مع {prod} هتحصل على:\n"
        f"• تجربة واضحة ومباشرة تناسب {aud}.\n"
        f"• دعم وسرعة رد قبل وبعد الشراء.\n"
        f"• تفاصيل وأسعار شفافة من غير مفاجآت.{offer_line}\n\n"
        f"الهدف الأساسي: {goal}.\n"
        f"👉 {plat['cta']}."
    )

    video_script = [
        {"time": "0–3 ث", "scene": "لقطة قريبة وجذابة على المنتج/المشكلة", "voiceover": hooks[0]},
        {"time": "3–10 ث", "scene": "عرض المشكلة اللي العميل بيعاني منها", "voiceover": f"معظم الناس بتشتكي من الاختيارات المعقدة في {prod}."},
        {"time": "10–22 ث", "scene": "عرض الميزة الأساسية + إثبات بسيط/مقارنة", "voiceover": f"هنا بتاخد تجربة سهلة، واضحة، ومناسبة لـ {aud}.{offer_line}"},
        {"time": "22–30 ث", "scene": "لوجو واضح + زر تواصل/سعر", "voiceover": plat["cta"]},
    ]

    image_prompt = (
        f"Commercial studio product advertisement photo for '{prod}', clean modern lighting, "
        f"minimal uncluttered background, bold high-contrast composition, aspect ratio {plat['ratio']}, "
        "premium realistic photography, zero embedded misspelled text, sharp focus"
    )

    tag_core = prod.replace(" ", "_")[:20]
    hashtags = [f"#{tag_core}", "#مصر", "#عروض", "#تسوق", "#جودة", f"#{plat_key}"]
    ab_test = [
        "اختبار A/B للهوك: شغّل الهوك 1 ضد الهوك 2 بنفس الصورة لمدة 48 ساعة بميزانية صغيرة.",
        "راقب سعر الرسالة/النقرة (CPR/CPC) مش عدد اللايكات بس، وقف النسخة الأضعف بعد 72 ساعة.",
        "استهدف نسخة إعادة استهداف (Retargeting) للناس اللي شاهدت 50% من الفيديو أو فتحت الرسائل.",
    ]

    combined_text = f"{prod} {offer} {short_copy} {long_copy}".lower()
    flagged = [c for c in _RISKY_AD_CLAIMS if c.lower() in combined_text]
    compliance = {
        "ok": len(flagged) == 0,
        "flagged_claims": flagged,
        "note": (
            "الصياغة آمنة ومناسبة لسياسات Meta / Google / TikTok (بدون وعود مضللة)."
            if not flagged
            else "تحذير سياسة إعلانات: تجنّب العبارات المبالغ فيها (" + "، ".join(flagged) + ") عشان حسابك الإعلاني ما يترفضش أو يتقفل."
        ),
    }

    pack: dict[str, Any] = {
        "ok": True,
        "product": prod,
        "platform": plat["label"],
        "ratio": plat["ratio"],
        "audience": aud,
        "goal": goal,
        "tone": tone,
        "hooks": hooks,
        "short_copy": short_copy,
        "long_copy": long_copy,
        "video_script": video_script,
        "image_prompt_for_rassam": image_prompt,
        "hashtags": hashtags,
        "ab_test_plan": ab_test,
        "compliance": compliance,
        "free_tools_tip": "أدوات مجانية للتصميم والمونتاج: رسّام (FLUX.1 المدمج) + Canva Free + CapCut + Meta Ad Library لمراقبة إعلانات المنافسين.",
    }

    if db_path is not None:
        conn = None
        try:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path), timeout=5)
            _ensure_table(conn)
            cur = conn.execute(
                "INSERT INTO ad_campaigns(user_id, product, platform, goal, payload_json) VALUES(?,?,?,?,?)",
                (user_id, prod, plat["label"], goal, json.dumps(pack, ensure_ascii=False)),
            )
            conn.commit()
            pack["campaign_id"] = int(cur.lastrowid)
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    return pack


def list_ad_campaigns(db_path: Path, user_id: str = "owner", limit: int = 10) -> list[dict[str, Any]]:
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=5)
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT id, product, platform, goal, created_at FROM ad_campaigns "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, max(1, min(50, int(limit)))),
        ).fetchall()
        return [{"id": r[0], "product": r[1], "platform": r[2], "goal": r[3], "created_at": r[4]} for r in rows]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()
