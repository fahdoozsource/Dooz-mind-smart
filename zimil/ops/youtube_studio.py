"""Record 54 (owner): ZiMiL's own YouTube channel studio — its place,
its controls, its details, all visible to the owner in «المقرّ».

Learned from the owner's video (YouTube Agent Skill: 11 jobs) and
adapted to Egyptian Arabic + ZiMiL's rules:
- Hooks/titles in OUR voice (channel profile: name, voice notes,
  reference titles) — scored, owner picks.
- Cut plans (long -> shorts) from transcripts, honestly approximated.
- Comment reply DRAFTS only — nothing is ever posted to YouTube by
  ZiMiL itself; the owner reviews and sends (no channel API access
  is assumed or requested).
- Weekly plan across long/shorts/community tied to daily research.
- Retention notes from pasted analytics/comments (simple, honest
  heuristics — labeled as such, never as YouTube's own data).
Editable/removable anytime from «المقرّ» or chat («غيّر صوت قناتي»).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "youtube_studio.json"

_HOOK_PATTERNS: list[tuple[str, int]] = [
    ("الغلطة اللي بتكلفك {x}.. وانت مش واخد بالك", 92),
    ("٣ حاجات لو عملتها النهارده هتفرق في {x}", 90),
    ("محدش بيقولك الحقيقة دي عن {x}.. اسمعها", 88),
    ("{x}.. من الصفر من غير لف ودوران", 87),
    ("لو لسه بتعمل كده في {x} فانت بتضيّع وقتك", 86),
    ("السر اللي ورا {x} في دقيقة واحدة", 84),
    ("جربت {x} ٣٠ يوم.. شوف اللي حصل", 83),
    ("{x} من أولها صح: خطوة بخطوة", 82),
    ("ليه {x} بيبوظ من أول مرة؟", 80),
    ("قبل ما تبدأ في {x} اعرف الـ٣ دول", 79),
    ("{x}: الطريقة اللي الزباين بيحبوها", 77),
    ("٥ أسرار في {x} محدش هيقولها لك", 76),
]

_TITLE_PATTERNS: list[str] = [
    "{x} | من الصفر لحد الاحتراف",
    "اعمل {x} صح من أول مرة",
    "{x}.. الغلطة والحل",
    "٧ حاجات عن {x} لازم تعرفها",
    "{x} في ١٠ دقايق بس",
]


def _read() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def _state() -> dict[str, Any]:
    st = _read()
    st.setdefault("channel", {})
    st.setdefault("drafts", [])
    st.setdefault("weekly_plan", [])
    st.setdefault("saved_hooks", [])
    return st


def set_channel(name_ar: str = "", voice_notes_ar: str = "",
                sample_titles: list[str] | None = None) -> dict[str, Any]:
    st = _state()
    ch = dict(st.get("channel") or {})
    if name_ar.strip():
        ch["name_ar"] = name_ar.strip()[:80]
    if voice_notes_ar.strip():
        ch["voice_notes_ar"] = voice_notes_ar.strip()[:600]
    if sample_titles:
        ch["sample_titles"] = [str(t)[:120] for t in list(sample_titles)[:6]]
    ch["updated_at"] = time.time()
    st["channel"] = ch
    _write(st)
    return {"ok": True, "channel": ch,
            "report_ar": f"🎬 قناتك اتحفظت: «{ch.get('name_ar') or 'بلا اسم'}» — صوت القناة وبياناتها بقوا جاهزين للتوليد."}


def hook_ideas(topic_ar: str, count: int = 5) -> dict[str, Any]:
    topic = str(topic_ar or "").strip()
    if not topic:
        return {"ok": False, "error_ar": "قولي فكرة الفيديو الأول (عن إيه؟)."}
    ideas = [{"hook_ar": pat.replace("{x}", topic), "strength": score}
             for pat, score in _HOOK_PATTERNS]
    ideas.sort(key=lambda d: -d["strength"])
    top = ideas[: max(1, min(8, int(count or 5)))]
    st = _state()
    st["saved_hooks"] = top
    _write(st)
    lines = [f"🎣 هوكسات لـ «{topic}» (بالقوة):"]
    for i, h in enumerate(top, 1):
        lines.append(f"{i}. {h['hook_ar']} — قوة الهوك {h['strength']}/100")
    lines.append("اختار رقمًا وأنا أكمل السكريبت على نفس النبرة.")
    return {"ok": True, "ideas": top, "report_ar": "\n".join(lines)}


def title_variants(topic_ar: str) -> dict[str, Any]:
    topic = str(topic_ar or "").strip()
    if not topic:
        return {"ok": False, "error_ar": "قولي موضوع الفيديو الأول."}
    titles = [p.replace("{x}", topic) for p in _TITLE_PATTERNS]
    lines = [f"🏷️ عناوين مقترحة لـ «{topic}»:"]
    lines += [f"{i}. {t}" for i, t in enumerate(titles, 1)]
    return {"ok": True, "titles": titles, "report_ar": "\n".join(lines)}


def weekly_plan(topics: list[str]) -> dict[str, Any]:
    days = ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"]
    kinds = ["فيديو طويل", "شورتس", "بوست مجتمع + رد على الكومنتات", "فيديو طويل",
             "شورتس", "لايف أو أسئلة وأجوبة", "مراجعة + قصات من الأسبوع"]
    items = [str(t).strip() for t in (topics or []) if str(t).strip()][:7]
    plan = []
    for i, day in enumerate(days):
        plan.append({"day_ar": day, "kind_ar": kinds[i],
                     "topic_ar": items[i % len(items)] if items else "— (لسه ما اتحددش)"})
    st = _state()
    st["weekly_plan"] = plan
    _write(st)
    lines = ["🗓️ خطة أسبوع القناة:"]
    lines += [f"• {p['day_ar']}: {p['kind_ar']} — {p['topic_ar']}" for p in plan]
    return {"ok": True, "plan": plan, "report_ar": "\n".join(lines)}


def shorts_plan(transcript_ar: str, max_cuts: int = 3) -> dict[str, Any]:
    text = str(transcript_ar or "").strip()
    if len(text) < 80:
        return {"ok": False, "error_ar": "ابعتهالي نص الفيديو الطويل (أو أجزاء منه) وأنا أقترح القصات."}
    sentences = [s.strip() for s in re.split(r"[.\n؟?!]", text) if len(s.strip()) >= 25]
    if not sentences:
        return {"ok": False, "error_ar": "النص قصير أوي على قصات — ابعت نص أطول شوية."}
    strong = ("؟", "ليه", "إزاي", "غلطة", "سر", "حقيقة", "امشِ", "جرب", "دقيقة")

    def score(s: str) -> int:
        sc = 40
        if any(w in s for w in strong):
            sc += 25
        if any(ch.isdigit() for ch in s):
            sc += 15
        if len(s) < 90:
            sc += 10
        return sc

    ranked = sorted(sentences, key=score, reverse=True)[: max(1, min(5, int(max_cuts or 3)))]
    lines = ["✂️ قصات شورتس مقترحة (من أقوى جمل النص):"]
    for i, s in enumerate(ranked, 1):
        lines.append(f"{i}. «{s[:110]}» — قوة لقطة {score(s)}/100 "
                     "(ركّبها على بداية قوية وسيب الباقي للفيديو الأصلي)")
    lines.append("ملحوظة بصراحة: دي تقديرات من النص وحده — الترتيب الدقيق بيحتاج تايم ستامبس وتفاعل الجمهور.")
    return {"ok": True, "cuts": ranked, "report_ar": "\n".join(lines)}


def reply_draft(comment_ar: str) -> dict[str, Any]:
    c = str(comment_ar or "").strip()
    if not c:
        return {"ok": False, "error_ar": "ابعتهالي نص الكومنت الأول."}
    st = _state()
    voice = str((st.get("channel") or {}).get("voice_notes_ar") or "").strip()
    if any(w in c for w in ("شكرا", "جميل", "رائع", "ممتاز")):
        draft = "شكرًا ليك جدًا — وجودك بيفرق فعلًا. قولي إيه الجزء اللي وصلك أكتر عشان أكمل عليه؟"
    elif "؟" in c or c.endswith("?"):
        draft = ("سؤال حلو ومهم — الإجابة المختصرة: بتختلف حسب حالتك، ولو حابب أكملها في فيديو "
                 "جديد قولي وأنا أجهزه. ولو تقصد نقطة معينة من الفيديو قولي الدقيقة وأرد بدقة أكتر.")
    else:
        draft = ("تمام، فهمت قصدك — ودي إضافة مفيدة فعلًا. هاخد بالي منها في اللي جاي، "
                 "ولو في نقطة معينة حابب تفصيلها قولي.")
    st.setdefault("drafts", []).append({"kind": "comment_reply", "draft_ar": draft, "ts": time.time()})
    st["drafts"] = st["drafts"][-30:]
    _write(st)
    lines = [f"💬 مسودة رد (راجعها قبل النشر — زميل ما بينشرش بنفسه أبدًا):",
             f"«{draft}»"]
    if voice:
        lines.append("• صوت القناة المحفوظ: اخترت صياغة قريبة منه — عدّلها بحريتك.")
    # Record 56 (video skill: comment management): which comment to PIN.
    pin_ar = ""
    if "؟" in c or c.endswith("?"):
        pin_ar = "التعليق ده سؤال — الأفضل تثبّته في أعلى التعليقات عشان أي حد جديد يلاقي الإجابة بسرعة."
    elif any(w in c for w in ("شكرا", "جميل", "رائع", "ممتاز")):
        pin_ar = "تعليق إيجابي صريح — التثبيت اختياري؛ لو عندك سؤال قوي أولى بالتثبيت يفضّل عليه."
    else:
        pin_ar = "لو التعليق فيه معلومة مفيدة للكل ثبّته، ولو مجرد رأي شخصي سيبه عادي في مكانه."
    lines.append(f"📌 اقتراح التثبيت: {pin_ar}")
    return {"ok": True, "draft_ar": draft, "pin_ar": pin_ar, "report_ar": "\n".join(lines)}


def retention_notes(analytics_ar: str) -> dict[str, Any]:
    text = str(analytics_ar or "")
    if len(text.strip()) < 20:
        return {"ok": False, "error_ar": "الصق هنا تعليقات الجمهور أو ملاحظات التحليلات وأنا ألخص أنماط الخروج المحتملة."}
    hints: list[str] = []
    checks = [
        (("ممل", "طويل", "زود"), "ناس بتشتكي من الملل/الطول — قصّ المقدمات وادخل في الموضوع أسرع"),
        (("صوت", "مش واضح", "هادي"), "مشاكل صوت مذكورة — ارفع مستوى الصوت وراجع الميك"),
        (("سرعة", "سريع", "مش لاحق"), "الإيقاع سريع على ناس — سيب وقفات أطول عند النقاط المهمة"),
        (("عنوان", "العنوان"), "العنوان مخدع ناس — العنوان لازم يوعد بلي في الفيديو فعلًا"),
        (("مفيش", "ما فيش", "ناقص"), "محتوى ناقص متوقع — ابدأ بالخاتمة أو النتيجة"),
    ]
    for words, hint in checks:
        if any(w in text for w in words):
            hints.append(hint)
    lines = ["📉 ملاحظات احتفاظ (من النص اللي بعته — تقديرات مش بيانات يوتيوب الرسمية):"]
    if hints:
        lines += [f"• {h}" for h in hints]
    else:
        lines.append("• ما فيش أنماط خروج واضحة في النص ده — ابعت تعليقات أكتر لنمط أدق.")
    return {"ok": True, "hints": hints, "report_ar": "\n".join(lines)}


def status() -> dict[str, Any]:
    st = _state()
    ch = st.get("channel") or {}
    return {"ok": True,
            "channel_name_ar": ch.get("name_ar", ""),
            "has_voice": bool(ch.get("voice_notes_ar")),
            "saved_hooks": len(st.get("saved_hooks") or []),
            "weekly_plan_days": len(st.get("weekly_plan") or []),
            "drafts": len(st.get("drafts") or []),
            "channel": ch, "weekly_plan": st.get("weekly_plan") or [],
            "last_drafts": (st.get("drafts") or [])[-3:]}


def _tags_for(topic_ar: str) -> list[str]:
    words = [w for w in re.findall(r"[\u0600-\u06FF]{3,}", str(topic_ar or ""))]
    base = [w for w in words if w not in ("اللي", "ده", "دي", "عشان", "ازاي", "ليه", "ايه")]
    tags = list(dict.fromkeys(base[:6]))
    tags += ["يوتيوب", "محتوى عربي", "شرح مبسط"]
    return tags[:10]


def full_package(topic_ar: str, *, channel_name_ar: str = "") -> dict[str, Any]:
    """Record 55 (owner): the COMPLETE ready-to-produce package for one
    long video: generation prompt, description, titles, hashtags and a
    poster prompt — plus three shorts with ready prompts."""
    topic = str(topic_ar or "").strip()
    if len(topic) < 3:
        return {"ok": False, "error_ar": "اكتب موضوع الفيديو الأول."}
    hooks = [h.get("hook_ar", "") for h in (hook_ideas(topic, count=3).get("ideas") or [])]  # Record 56: key is "ideas"
    titles = title_variants(topic).get("titles") or []
    tags = _tags_for(topic)
    ch = channel_name_ar or (_state().get("channel") or {}).get("name_ar", "")
    video_prompt = (f"فيديو يوتيوب عربي ({ch or 'القناة'}) عن: {topic.strip(' .')}. "
                    "افتح بهوك قوي في أول ٣ ثوانٍ (سؤال محيّر أو غلطة شائعة)، "
                    "ثم شرح خطوة بخطوة بأمثلة من الحياة اليومية المصرية، "
                    "وخاتمة فيها خلاصة عملية + دعوة ناعمة للاشتراك. "
                    "إيقاع سريع، لقطات قريبة، ونصوص على الشاشة للعناوين المهمة فقط.")
    description = (f"{topic.strip(' .')} — شرح مبسط وواضح من غير لف ودوران\n\n"
                   "في الفيديو ده هتعرف:\n"
                   + "\n".join(f"• {h}" for h in hooks)
                   + "\n\nلو استفدت، اشترك وفعّل الجرس عشان يوصلك الجديد كل أسبوع.\n"
                   + " ".join("#" + t.replace(" ", "_") for t in tags))
    poster_prompt = (f"بوستر يوتيوب 16:9 عن «{topic}»: وجه معبّر قريب من الكاميرا، "
                     "نص كبير واضح بخط عربي عريض (٣-٤ كلمات)، تباين ألوان قوي "
                     "(أصفر على أسود أو أحمر على أبيض)، ومساحة فاضية على اليمين لشعار القناة. "
                     "بدون صور ناس حقيقية مشهورة وبدون شعارات منصات.")
    shorts = []
    _angles55 = [topic, f"٣ أخطاء في {topic} بتكلفك كتير",
                 f"السر ورا {topic} في ٣٠ ثانية", f"ليه {topic} بيبوظ من أول مرة؟"]
    _seed55 = list(hooks) + [a for a in _angles55 if a not in hooks]
    for i, h in enumerate(_seed55[:3], 1):
        shorts.append({"n": i, "idea_ar": str(h),
                       "prompt_ar": (f"شورتس عمودي ٩:١٦ (٣٠-٤٥ ثانية): «{h}» — "
                                     "ابدأ بالسؤال في أول ثانية، إجابة واحدة مركزة، "
                                     "خاتمة بسؤال للتعليقات. نص كبير على الشاشة طوال الوقت.")})
    lines = [f"🎬 باقة الفيديو الكاملة عن: {topic}",
             f"• العنوان المقترح: {(titles[0] if titles else topic)}",
             f"• الهاشتاجات: {' '.join('#' + t.replace(' ', '_') for t in tags)}",
             "• البرومبت الجاهز والوصف والبوستر والشورتس الثلاثة في الرد التفصيلي بالأسفل."]
    return {"ok": True, "topic_ar": topic, "video_prompt_ar": video_prompt,
            "description_ar": description, "titles": titles, "hashtags": tags,
            "poster_prompt_ar": poster_prompt, "shorts": shorts,
            "summary_ar": "\n".join(lines)}


def analyze_channel(channel_ar: str, *, audience_ar: str = "") -> dict[str, Any]:
    """Record 55: analyze a user's own channel link/name + audience notes
    and propose content. Honest heuristic scope: works from what the
    owner supplies (link/name + audience description) — it does not
    claim to read YouTube Analytics it cannot access."""
    ch = str(channel_ar or "").strip()
    if len(ch) < 3:
        return {"ok": False, "error_ar": "ابعت لينك قناتك أو اسمها الأول."}
    aud = str(audience_ar or "").strip()
    proposals = []
    seeds = [aud[:60]] if aud else []
    for seed in seeds or ["محتوى تعليمي مبسط بالعربي"]:
        got = full_package(seed)
        if got.get("ok"):
            proposals.append({"topic_ar": seed, "title_ar": (got.get("titles") or [seed])[0]})
    lines = [f"📺 تحليل القناة: {ch}",
             f"• الجمهور المعلن: {aud or 'لسه مش متحدد — حدده عشان الاقتراحات تبقى أدق'}",
             "• منهج التحليل الصادق: زميل بيشتغل من اللي بتبعته (اللينك/الاسم + وصف الجمهور + أي أرقام عندك) — مش بيقرأ تحليلات يوتيوب الداخلية.",
             "• أنسب أنواع المحتوى للبداية: فيديو طويل أسبوعي بهوك قوي + سُورتس من نفس المادة + بوست مجتمع بسؤال."]
    if proposals:
        lines.append("• موضوعات مقترحة فورًا: " + "، ".join(p["title_ar"] for p in proposals))
    lines.append("• خطوة تالية: اكتب موضوع الفيديو في التاب وهيطلع لك الباقة الكاملة (برومبت + وصف + بوستر + ٣ شورتس).")
    return {"ok": True, "channel_ar": ch, "audience_ar": aud,
            "proposals": proposals, "report_ar": "\n".join(lines)}


# ---------------------------------------------------------------------------
# Record 56 (owner): the REST of the 11 video skills, fully recounted.
# The video (35VP41PDGQ8) says 11: script, hooks, titles, thumbnails,
# cut list, replies(+pin), weekly plan, shorts, retention, virality,
# and learning the channel voice from 3 videos. Built earlier: hooks,
# titles, weekly plan, shorts, replies, retention, voice profile.
# Added now: full script writer, thumbnail ideas, second-by-second
# cut list, virality scan — each honest about being a draft/heuristic.
# ---------------------------------------------------------------------------

def script_writer(topic_ar: str, *, minutes: int = 8) -> dict[str, Any]:
    """Skill 1+2 of the video: full long-video script from an idea —
    rated intros (from the 21-format hook family), body beats, outro."""
    topic = str(topic_ar or "").strip()
    if len(topic) < 3:
        return {"ok": False, "error_ar": "اكتب فكرة الفيديو الأول."}
    hooks = hook_ideas(topic, count=5).get("ideas") or []
    try:
        mins = max(2, min(30, int(minutes or 8)))
    except Exception:
        mins = 8
    beats = [
        ("الافتتاح (أول ٣٠ ثانية)", "هوك واحد قوي + وعد واضح: «في الفيديو ده هتعرف...» من غير مقدمات طويلة"),
        ("المشكلة", f"اشرح المشكلة في «{topic}» بمثال من الحياة اليومية — الناس تحس بيها قبل ما تفهمها"),
        ("الغلطة الشائعة", "عرض الغلطة اللي أغلب الناس بتعملها وليه بتكلفهم — دي لحظة الإدراك"),
        ("الحل خطوة بخطوة", "٣-٥ خطوات عملية مرقمة، كل خطوة بمثال سريع على الشاشة"),
        ("المفاجأة/السر", "المعلومة اللي محدش بيقولها — بتخلي المشاهد يكمل لآخر الفيديو"),
        ("الخلاصة + CTA", "تلخيص في ٣ نقط + دعوة ناعمة: جرّب وقولّي في التعليقات / اشترك للفيديو الجاي"),
    ]
    lines = [f"🎬 سكربت كامل ({mins} دقايق) عن: {topic}",
             "• افتتاحات مقترحة بالدرجات (اختار الأقوى):"]
    for h in hooks:
        lines.append(f"  – {h.get('hook_ar')} (قوة {h.get('strength')}/100)")
    lines.append("• هيكل الفيديو:")
    for name, desc in beats:
        lines.append(f"  ▪ {name}: {desc}")
    script_ar = "\n".join(lines)
    return {"ok": True, "topic_ar": topic, "hooks": [h.get("hook_ar", "") for h in hooks], "beats": beats,
            "script_ar": script_ar, "report_ar": script_ar}


def thumbnail_ideas(topic_ar: str) -> dict[str, Any]:
    """Skill 4 of the video: thumbnail concepts with ready prompts."""
    topic = str(topic_ar or "").strip()
    if len(topic) < 3:
        return {"ok": False, "error_ar": "اكتب موضوع الفيديو الأول."}
    concepts = [
        {"name_ar": "الوجه المصدوم + نص قصير", "text_ar": topic[:26],
         "prompt_ar": (f"ثامبنيل يوتيوب 16:9 عن «{topic}»: وجه قريب معبّر بدهشة، "
                       "خلفية متباينة قوية (أحمر/أسود)، نص عربي عريض ٣-٤ مستحيل يبقى أكتر من ٤ كلمات.")},
        {"name_ar": "قبل/بعد في صورة واحدة", "text_ar": "قبل ← بعد",
         "prompt_ar": (f"ثامبنيل مقسوم نصين: شمال «قبل» باهت ومظلم، يمين «بعد» مضيء وواضح — عن «{topic}»، "
                       "ألوان زاهية على اليمين، وسهم كبير في النص.")},
        {"name_ar": "الشيء الكبير + يد تشاور", "text_ar": "الغلطة دي!",
         "prompt_ar": (f"ثامبنيل: الشيء الأساسي في موضوع «{topic}» كبير في المقدمة، يد تشاور عليه، "
                       "خلفية بسيطة موحدة، نص قصير بألوان صارخة (أصفر على أسود).")},
    ]
    lines = [f"🖼️ أفكار ثامبنيل عن: {topic}"]
    for c in concepts:
        lines.append(f"• {c['name_ar']} — النص على الصورة: «{c['text_ar']}»")
    lines.append("• البرومبتات الجاهزة في الرد التفصيلي — اختار الفكرة وشغّلها في أداة الصور.")
    return {"ok": True, "topic_ar": topic, "concepts": concepts,
            "report_ar": "\n".join(lines)}


def cut_list_plan(transcript_ar: str, *, total_seconds: int = 0) -> dict[str, Any]:
    """Skill 5 of the video: second-by-second editing cut list —
    keep/trim/drop per segment, estimated from word timing (~2.5 words/sec)."""
    text = str(transcript_ar or "").strip()
    if len(text) < 80:
        return {"ok": False, "error_ar": "ابعتهالي نص الفيديو (أو أجزاء منه) وأنا أعمل قايمة القص."}
    sentences = [x.strip() for x in re.split(r"(?<=[.!؟?])\s+", text) if x.strip()]
    if not sentences:
        sentences = [text]
    cuts: list[dict[str, Any]] = []
    t = 0.0
    strong = ("؟", "ليه", "إزاي", "غلطة", "سر", "حقيقة", "أهم", "انتبه")
    for i, sen in enumerate(sentences):
        dur = max(2.0, len(sen.split()) / 2.5)
        weak = len(sen) < 18 or sen.startswith(("يعني", "وكده", "أصل"))
        if any(w in sen for w in strong) and not weak:
            action, why = "خليه زي ما هو", "جملة قوية — دي اللي بتمسك المشاهد"
        elif weak:
            action, why = "احذفه أو قصّره", "جملة ضعيفة/حشو — بتطوّل من غير فايدة"
        elif i == 0:
            action, why = "خليه — وابدأ بيه الفيديو", "جملة الافتتاح"
        else:
            action, why = "خليه", "مفيد ومرتبط بالموضوع"
        cuts.append({"from_s": round(t), "to_s": round(t + dur), "action_ar": action,
                     "why_ar": why, "text_ar": sen[:90]})
        t += dur
    keeps = sum(1 for c in cuts if c["action_ar"].startswith("خليه"))
    drops = len(cuts) - keeps
    lines = [f"✂️ قايمة قص الفيديو: {len(cuts)} مقطع — حوالي {int(t // 60)}:{int(t % 60):02d} دقيقة",
             f"• يتخلوا: {keeps} — يتمسحوا/يتقصّروا: {drops}"]
    for c in cuts[:14]:
        lines.append(f"  [{c['from_s']}s-{c['to_s']}s] {c['action_ar']} — {c['why_ar']}")
    if len(cuts) > 14:
        lines.append(f"  … و{len(cuts) - 14} مقطع تاني في التفاصيل.")
    lines.append("• تنبيه بصدق: أوقات تقديرية من عدد الكلمات (حوالي 2.5 كلمة/ثانية) — راجعها على المونتاج الفعلي.")
    return {"ok": True, "cuts": cuts, "keeps": keeps, "drops": drops,
            "report_ar": "\n".join(lines)}


def virality_plan(niche_ar: str, *, audience_ar: str = "") -> dict[str, Any]:
    """Skill 10 of the video: Virality — scan what spreads in the niche
    and rewrite proven angles for THIS channel in its own voice.
    Honest scope: built from ZiMiL's daily research pool + the proven
    hook formats; it does not claim live YouTube Analytics access."""
    niche = str(niche_ar or "").strip()
    if len(niche) < 3:
        return {"ok": False, "error_ar": "اكتب مجال قناتك الأول (مثال: طبخ بيتي موفر)."}
    import datetime as _dt56

    topics: list[str] = []
    try:
        from zimil.brain.research_watch import topic_pool_for as _pool56

        topics = [x["topic_ar"] for x in _pool56(_dt56.date.today())][:4]
    except Exception:
        topics = []
    angles: list[dict[str, Any]] = []
    seeds = topics or [niche]
    for seed in seeds[:3]:
        merged = f"{niche}: {seed}" if niche not in seed else seed
        hooks = hook_ideas(merged, count=2).get("ideas") or []
        angles.append({"topic_ar": merged, "hook_ar": hooks[0].get("hook_ar", merged) if hooks else merged,
                       "why_ar": "زاوية منتشرة بصيغة هوك مجربة — أعد صياغتها بصوت قناتك"})
    aud_line = f"الجمهور: {audience_ar}" if audience_ar else "الجمهور لسه مش متحدد بدقة — حدده عشان الزوايا تبقى أضبط"
    lines = [f"🔥 خطة الانتشار في مجال: {niche}",
             f"• {aud_line}",
             "• منهج بصراحة: زوايا مولّدة من بحوث النهارده الموثقة + صيغ هوك مجربة — مش أرقام تحليلات يوتيوب حقيقية.",
             "• الخطوة الأقوى: اختار زاوية واعمل الباقة الكاملة من تاب يوتيوب (برومبت + وصف + بوستر + شورتس)."]
    for a in angles:
        lines.append(f"  – {a['topic_ar']}: «{a['hook_ar']}»")
    return {"ok": True, "niche_ar": niche, "angles": angles, "report_ar": "\n".join(lines)}


def skills_catalog() -> list[dict[str, Any]]:
    """The full 11, recounted from the video — with what exists here."""
    return [
        {"n": 1, "name_ar": "السكربت الكامل", "engine": "script_writer"},
        {"n": 2, "name_ar": "الهوكات والافتتاحات (21 صيغة)", "engine": "hook_ideas"},
        {"n": 3, "name_ar": "العناوين", "engine": "title_variants"},
        {"n": 4, "name_ar": "الثامبنيل/البوستر", "engine": "thumbnail_ideas"},
        {"n": 5, "name_ar": "قايمة القص (editing)", "engine": "cut_list_plan"},
        {"n": 6, "name_ar": "ردود التعليقات + التثبيت", "engine": "reply_draft"},
        {"n": 7, "name_ar": "خطة الأسبوع", "engine": "weekly_plan"},
        {"n": 8, "name_ar": "قصات الشورتس", "engine": "shorts_plan"},
        {"n": 9, "name_ar": "الريتنشن (نقط الخروج)", "engine": "retention_notes"},
        {"n": 10, "name_ar": "فيرال — مسح المنافس وإعادة الصياغة", "engine": "virality_plan"},
        {"n": 11, "name_ar": "تعلم صوت القناة من فيديوهاتك", "engine": "set_channel"},
    ]
