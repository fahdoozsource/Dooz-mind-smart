"""ZiMiL v2.3.9 Modular Engine:
- «حلّلني» (Analyze Me) interactive personality & style discovery coach powered by مرايا.
- Supports BOTH Chat mode & Live Voice mode (with barge-in interruption + real AudioContext ms pauses).
- Includes: (1) monthly progress timeline, (2) adaptive 1-step follow-ups, (3) real ms pause cues,
  (4) privacy-safe share card payload, (5) opt-in automatic style linking with all Zimil agents.
- Strictly behavioral/educational self-reflection — NEVER medical or psychological diagnosis.
- Optional camera opt-in is session-only (zero frames saved or uploaded).
- Also exports Zimil's local-first starter brain bundle (verified general + shared brain ONLY; zero private user data).
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

TRAIT_META: dict[str, dict[str, str]] = {
    "openness": {"label": "الانفتاح وحب التجربة", "color": "#38bdf8"},
    "conscientiousness": {"label": "التنظيم والانضباط", "color": "#34d399"},
    "extraversion": {"label": "الطاقة الاجتماعية", "color": "#fbbf24"},
    "agreeableness": {"label": "التعاون واللطف", "color": "#a78bfa"},
    "calmness": {"label": "الهدوء الانفعالي", "color": "#f472b6"},
}

INTERVIEW_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "q1_energy",
        "trait": "extraversion",
        "question": "بعد يوم شغل طويل، بتستعيد طاقتك أكتر لما تقعد لوحدك في هدوء ولا لما تقابل ناس وتتكلم؟",
        "pos": ("ناس", "صحاب", "اصحاب", "خروج", "لمة", "اتكلم", "أصحاب", "حفلة", "كافيه", "people", "friends", "talk"),
        "neg": ("لوحدي", "هدوء", "البيت", "نوم", "اسمع", "سكون", "alone", "quiet", "home"),
    },
    {
        "id": "q2_plan",
        "trait": "conscientiousness",
        "question": "لما يجيلك مشروع أو مشوار مهم، بتحب ترتب خطة وجدول قبلها ولا بتمشيها بالبركة حسب الظروف؟",
        "pos": ("خطة", "جدول", "ترتيب", "بدري", "قائمة", "نظم", "منظم", "plan", "list", "schedule"),
        "neg": ("البركة", "ظروف", "عفوي", "فجأة", "بعدين", "مرتجل", "تأجيل", "spontaneous", "wing"),
    },
    {
        "id": "q3_open",
        "trait": "openness",
        "question": "بتستمتع أكتر بتجربة أفكار وتقنيات وأماكن جديدة كل شوية، ولا بتفضّل الحاجات المضمونة اللي متعود عليها؟",
        "pos": ("جديد", "جديدة", "أفكار", "مغامرة", "تجربة", "ابداع", "إبداع", "تغيير", "new", "try", "creative"),
        "neg": ("مضمون", "مضمونة", "روتين", "متعود", "ثابت", "تقليدي", "routine", "safe", "familiar"),
    },
    {
        "id": "q4_calm",
        "trait": "calmness",
        "question": "لما تحصل مشكلة فجأة أو حد يضايقك، عادة بتاخد نفس وتفكر بهدوء ولا بتنفعل وتتأثر بسرعة؟",
        "pos": ("بهدوء", "هادي", "نفس", "بفكر", "ثابت", "بتحكم", "عادي", "calm", "chill", "breathe"),
        "neg": ("بتعصب", "بنفعل", "قلق", "بسرعة", "بتوتر", "بضايق", "مضغوط", "stress", "angry", "anxious"),
    },
    {
        "id": "q5_team",
        "trait": "agreeableness",
        "question": "في الشغل أو وسط العيلة، بتحب تراضي الناس وتدور على حل يرضي الكل ولا بتقول رأيك بصراحة حتى لو في اختلاف؟",
        "pos": ("برضا", "يرضي", "مساعدة", "تعاون", "لطف", "فريق", "الكل", "اتفق", "kind", "team", "help"),
        "neg": ("صراحة", "بصراحة", "مواجهة", "عناد", "رأيي", "لوحدي", "منافسة", "direct", "argue"),
    },
    {
        "id": "q6_pace",
        "trait": "conscientiousness",
        "question": "إيقاع يومك بيكون أحسن الصبح بدري ولا بتبدع أكتر بالليل؟ وإيه أكتر عادة بتحب تحافظ عليها؟",
        "pos": ("الصبح", "بدري", "رياضة", "مشي", "قراءة", "التزام", "صحي", "morning", "walk", "early"),
        "neg": ("بالليل", "سهر", "عشوائي", "قهوة بس", "تشتت", "night", "late", "distract"),
    },
    {
        "id": "q7_hobby",
        "trait": "openness",
        "question": "إيه الهوايات أو الأكل أو المواضيع اللي بتفرحك جداً، وإيه الحاجات اللي بتقفلك بسرعة؟",
        "pos": ("تكنولوجيا", "برمجة", "سفر", "فن", "تصميم", "تعلم", "كتب", "موسيقى", "tech", "art", "travel"),
        "neg": ("ملل", "روتين", "تكرار", "مافيش", "bored", "nothing"),
    },
    {
        "id": "q8_zodiac",
        "trait": "agreeableness",
        "question": "آخر سؤال اختياري للتسلية فقط: لو تحب اكتب برجك أو صفات الشخص اللي بتستريح في التعامل معاه!",
        "pos": ("هادي", "مخلص", "صادق", "حنين", "متفهم", "مرح", "طموح", "دعم", "honest", "loyal"),
        "neg": ("كذب", "نكد", "تحكم", "برود", "عصبية", "lie", "toxic"),
    },
]

ZODIAC_VIBES: dict[str, dict[str, str]] = {
    "حمل": {"style": "حماسي وسريع القرار", "fun_match": "الأسد أو القوس أو الجوزاء"},
    "ثور": {"style": "ثابت وصبور وعملي", "fun_match": "العذراء أو الجدي أو السرطان"},
    "جوزاء": {"style": "مرن واجتماعي ويحب الكلام والأفكار", "fun_match": "الميزان أو الدلو أو الحمل"},
    "سرطان": {"style": "دافئ وبيهتم بالناس اللي يحبهم", "fun_match": "العقرب أو الحوت أو الثور"},
    "أسد": {"style": "قيادي وواثق ويحب التقدير", "fun_match": "الحمل أو القوس أو الميزان"},
    "اسد": {"style": "قيادي وواثق ويحب التقدير", "fun_match": "الحمل أو القوس أو الميزان"},
    "عذراء": {"style": "دقيق ومنظم ويهتم بالتفاصيل", "fun_match": "الثور أو الجدي أو العقرب"},
    "ميزان": {"style": "متوازن ويحب الذوق والحلول الوسط", "fun_match": "الجوزاء أو الدلو أو الأسد"},
    "عقرب": {"style": "عميق ومركز ووفي جداً", "fun_match": "السرطان أو الحوت أو العذراء"},
    "قوس": {"style": "حر ومتفائل ويحب التجربة", "fun_match": "الحمل أو الأسد أو الدلو"},
    "جدي": {"style": "جاد وطموح ومثابر", "fun_match": "الثور أو العذراء أو العقرب"},
    "دلو": {"style": "مبتكر ومستقل وتفكيره مختلف", "fun_match": "الجوزاء أو الميزان أو القوس"},
    "حوت": {"style": "خيالي وحساس ومتعاطف", "fun_match": "السرطان أو العقرب أو الثور"},
}

ANALYZER_SELF_UPGRADES: list[dict[str, str]] = [
    {"tool": "WebSpeech + AudioContext MS Pause Counter", "free": "نعم", "why": "مقاطعة فورية للصوت وعدّاد وقفات حقيقي بالمللي ثانية محلياً في المتصفح بدون أي API مدفوع."},
    {"tool": "termux-api (الميكروفون)", "free": "نعم", "why": "التقاط الأوامر الصوتية على Termux/Android مباشرة."},
    {"tool": "MediaPipe Face Landmarker (اختياري لاحقاً)", "free": "نعم", "why": "قراءة إشارات وضع الوجه/التركيز محلياً في المتصفح بدون رفع الفيديو لأي سيرفر."},
    {"tool": "Whisper tiny / Sherpa-ONNX (على السيرفر السحابي)", "free": "نعم", "why": "تحويل كلام عربي فائق السرعة والدقة لما نربطه بسيرفر VPS دائم."},
]

FOLLOWUP_PROMPTS: dict[str, str] = {
    "extraversion": "ممكن تدّيني مثال بسيط لآخر مرة حسّيت فيها بطاقة بعد يوم طويل؟ (كلمة أو جملتين بس)",
    "conscientiousness": "تحكيلي بسرعة بتبدأ مهمتك الجاية إزاي لما الوقت يكون ضيق؟",
    "openness": "إيه آخر فكرة أو تجربة جديدة لفتت نظرك مؤخراً؟",
    "calmness": "لما يحصل ضغط فجأة، أول رد فعل تلقائي ليك بيكون إيه؟",
    "agreeableness": "لو رأيك مختلف عن حد عزيز عليك، بتقولها إزاي عادةً؟",
}

_VAGUE_WORDS = ("عادي", "مش عارف", "مش عارفة", "حسب", "يمكن", "معرفش", "اي حاجة", "أي حاجة", "مافيش", "لا ادري", "ok", "idk", "maybe")

DISCLAIMER_AR = (
    "ملاحظة أمانة مهمة: التحليل ده رؤية سلوكية وتنظيمية للتوعية وتطوير الذات فقط، "
    "وليس تشخيصاً طبياً أو نفسياً — والأبراج والتوافقات مضافة للمرح والتسلية فقط وليست حقيقة علمية."
)


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS personality_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'owner',
                    mode TEXT NOT NULL DEFAULT 'chat',
                    camera_opt_in INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    answers_json TEXT NOT NULL DEFAULT '[]',
                    scores_json TEXT NOT NULL DEFAULT '{}',
                    report_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_style_profiles (
                    owner_id TEXT PRIMARY KEY,
                    linked_to_agents INTEGER NOT NULL DEFAULT 1,
                    archetype TEXT NOT NULL DEFAULT '',
                    communication_hint TEXT NOT NULL DEFAULT '',
                    scores_json TEXT NOT NULL DEFAULT '{}',
                    updated_at INTEGER NOT NULL
                )
                """
            )


def build_adaptive_followup(question: dict[str, Any], answer_text: str) -> str | None:
    """Return one focused follow-up prompt when an answer is short or vague."""
    txt = str(answer_text or "").strip().lower()
    words = txt.split()
    if len(words) >= 5 and not any(v == txt for v in _VAGUE_WORDS):
        return None
    if len(words) <= 3 or any(v in txt for v in _VAGUE_WORDS):
        trait = str(question.get("trait") or "openness")
        return FOLLOWUP_PROMPTS.get(trait)
    return None


def estimate_speech_cues(metrics: dict[str, Any] | None) -> dict[str, Any]:
    """Convert optional live voice + real AudioContext ms-pause metrics into non-medical cues."""
    if not isinstance(metrics, dict):
        return {}
    dur = float(metrics.get("duration_sec") or 0.0)
    words = int(metrics.get("word_count") or 0)
    pauses = int(metrics.get("pause_count") or 0)
    fillers = int(metrics.get("filler_count") or 0)
    pause_ms_avg = max(0, min(15000, int(round(float(metrics.get("pause_ms_avg") or 0)))))
    pause_ms_max = max(0, min(30000, int(round(float(metrics.get("pause_ms_max") or 0)))))
    silence_ratio = round(max(0.0, min(1.0, float(metrics.get("silence_ratio") or 0.0))), 2)
    energy_var = round(max(0.0, min(1.0, float(metrics.get("energy_var") or 0.0))), 3)

    if (dur <= 0.2 or words <= 0) and pauses <= 0 and pause_ms_avg <= 0:
        return {}
    wpm = int(round((words / dur) * 60.0)) if dur > 0.2 and words > 0 else 0
    if wpm:
        pace = "سريع وحماسي" if wpm > 155 else ("هادي ومتأني" if wpm < 95 else "متوازن وواضح")
    else:
        pace = "قياسات صوتية محلية فقط"
    hesitation_ratio = round((pauses + fillers) / max(1, words), 2) if words > 0 else 0.0
    if pause_ms_max >= 1600 or hesitation_ratio >= 0.2:
        note = "لاحظنا وقفات تفكير واضحة بالمللي ثانية — ده طبيعي جداً وانت بترتّب فكرتك، خد وقتك!"
    else:
        note = "إلقاؤك واضح وانسيابي بإيقاع مريح."
    out: dict[str, Any] = {
        "wpm": wpm,
        "pace_label": pace,
        "pause_count": pauses,
        "hesitation_ratio": hesitation_ratio,
        "note": note,
        "non_medical": True,
    }
    if pause_ms_avg or pause_ms_max or silence_ratio:
        out["pause_ms_avg"] = pause_ms_avg
        out["pause_ms_max"] = pause_ms_max
        out["silence_ratio"] = silence_ratio
        out["energy_var"] = energy_var
        out["audio_context_measured"] = True
    return out


def _score_answers(answers: list[dict[str, Any]]) -> dict[str, int]:
    scores = {k: 55 for k in TRAIT_META}
    for ans in answers:
        qid = str(ans.get("question_id") or "")
        text = str(ans.get("answer") or "").lower()
        q = next((x for x in INTERVIEW_QUESTIONS if x["id"] == qid), None)
        if not q:
            continue
        trait = q["trait"]
        pos_hits = sum(1 for kw in q["pos"] if kw in text)
        neg_hits = sum(1 for kw in q["neg"] if kw in text)
        delta = (pos_hits * 11) - (neg_hits * 10)
        # Light behavioral depth bonus for thoughtful answers (capped!)
        if len(text.split()) >= 10:
            delta += 4
        # Gentle pace hint from non-medical speech cues
        cues = ans.get("speech_cues") or {}
        if cues.get("wpm"):
            if trait == "extraversion" and cues["wpm"] > 145:
                delta += 5
            if trait == "calmness" and 90 <= cues["wpm"] <= 140:
                delta += 4
        scores[trait] = max(15, min(95, scores[trait] + delta))
    return scores


def _detect_zodiac(answers: list[dict[str, Any]]) -> tuple[str, dict[str, str] | None]:
    blob = " ".join(str(a.get("answer") or "") for a in answers)
    for sign, info in ZODIAC_VIBES.items():
        if re.search(rf"(?<!\w)(?:ال)?{re.escape(sign)}(?!\w)", blob):
            return sign, info
    return "", None


def _archetype_from_scores(scores: dict[str, int]) -> tuple[str, str]:
    top = sorted(scores.items(), key=lambda kv: -kv[1])[:2]
    keys = {top[0][0], top[1][0]}
    if keys == {"extraversion", "openness"}:
        return "المستكشف الاجتماعي المبدع", "بتستمد طاقتك من الناس والأفكار الجديدة وبتكره الروتين الممل."
    if keys == {"conscientiousness", "calmness"}:
        return "المخطط الهادي والمنضبط", "بتفكر بعقلانية وتحب الخطوات الواضحة والهدوء وقت الضغط."
    if keys == {"openness", "conscientiousness"}:
        return "المبتكر المنظم", "عندك خيال وأفكار حلوة، وفي نفس الوقت بتعرف تحولها لخطة عملية."
    if keys == {"agreeableness", "calmness"}:
        return "الداعم المتوازن", "وجودك مريح للي حواليك وتحب التفاهم والحلول الوسط."
    if keys == {"extraversion", "agreeableness"}:
        return "روح الفريق المحفّزة", "بتعرف تكسب الناس بسرعة وتستمتع لما تشوف الكل مبسوط ومرتاح."
    return "الشخصية العملية المتوازنة", "عندك مرونة حلوة بتجمع بين التركيز والقدرة على التكيّف مع المواقف المختلفة."


def build_personality_report(answers: list[dict[str, Any]], scores: dict[str, int]) -> dict[str, Any]:
    """Generate a rich, strictly non-medical behavioral report & lifestyle ideas."""
    arch_title, arch_desc = _archetype_from_scores(scores)
    z_sign, z_info = _detect_zodiac(answers)

    strengths = []
    watchouts = []
    if scores["openness"] >= 65:
        strengths.append("سريع التعلم وبتلقط الأفكار الجديدة بسرعة.")
    else:
        strengths.append("عملي وتحب الحلول المضمونة الثابتة.")
    if scores["conscientiousness"] >= 65:
        strengths.append("التزامك وترتيبك بيخلّوك تنجز المهام الكبيرة.")
    else:
        watchouts.append("جرّب تقسيم المهام الكبيرة لخطوات صغيرة عشان تتجنب التأجيل.")
    if scores["extraversion"] >= 65:
        strengths.append("حضورك الاجتماعي بيديك طاقة وبيسهّل التعاون.")
    else:
        strengths.append("تركيزك العالي في الهدوء بيخلّي إنتاجيتك عميقة.")
    if scores["calmness"] < 55:
        watchouts.append("لما تحس بضغط، خد 3 دقايق هدوء أو مشي خفيف قبل ما تاخد قرار.")
    if scores["agreeableness"] < 55:
        watchouts.append("صراحتك قوة — جرّب توازنها بكلمة تقدير عشان رسالتك توصل أسرع.")

    lifestyle = {
        "work_study": (
            "مجموعات عمل قصيرة + جلسات عصف ذهني" if scores["extraversion"] >= 65
            else "جلسات تركيز فردية 25–40 دقيقة في مكان هادي"
        ),
        "movement": (
            "تمارين جماعية أو مشي سريع مع صديق 20–30 دقيقة" if scores["extraversion"] >= 65
            else "مشي هادي أو إطالات خفيفة في الهواء الطلق لتجديد النشاط"
        ),
        "sleep_routine": "روتين نوم عام غير طبي: تثبيت ميعاد النوم وتقليل الشاشات قبلها بـ 30 دقيقة.",
        "food_style": "أسلوب أكل متوازن عام (غير طبي/غير علاجي): وجبات منتظمة + مياه كافية + تقليل السكريات قبل النوم.",
        "communication": (
            "مباشر وخطوة بخطوة مع أمثلة عملية" if scores["conscientiousness"] >= 65
            else "ودي ومختصر مع أفكار ملهمة وبعيد عن الحشو"
        ),
        "partner_vibe": (
            "تستريح مع شخص هادي وواضح ويقدّر مساحتك الخاصة."
            if scores["extraversion"] < 55
            else "تستريح مع شخص حيوي ومنفتح على التجارب والكلام الصادق."
        ),
    }

    zodiac_fun = None
    if z_sign and z_info:
        zodiac_fun = {
            "sign": z_sign,
            "style": z_info["style"],
            "fun_match": z_info["fun_match"],
            "note": "للمرح والتسلية فقط وليست حقيقة علمية أو معياراً للعلاقات.",
        }

    avg_cues = [a.get("speech_cues") for a in answers if isinstance(a.get("speech_cues"), dict) and (a["speech_cues"].get("wpm") or a["speech_cues"].get("pause_ms_avg"))]
    voice_summary = None
    if avg_cues:
        wpm_vals = [c["wpm"] for c in avg_cues if c.get("wpm")]
        ms_vals = [c["pause_ms_avg"] for c in avg_cues if c.get("pause_ms_avg")]
        voice_summary = {
            "avg_wpm": int(round(sum(wpm_vals) / len(wpm_vals))) if wpm_vals else 0,
            "avg_pause_ms": int(round(sum(ms_vals) / len(ms_vals))) if ms_vals else 0,
            "samples": len(avg_cues),
            "note": "متوسط سرعة كلامك ووقفاتك بالمللي ثانية محلياً (قراءة صوتية سلوكية غير طبية).",
        }

    return {
        "archetype": arch_title,
        "summary": arch_desc,
        "confidence_label": f"تقدير سلوكي تقريبي بناءً على {len(answers)}/{len(INTERVIEW_QUESTIONS)} إجابة — بيتحسن مع الوقت ومش 100% ثابت.",
        "traits": [
            {"id": tid, "label": meta["label"], "color": meta["color"], "score": scores[tid]}
            for tid, meta in TRAIT_META.items()
        ],
        "strengths": strengths,
        "watchouts": watchouts or ["استمر في الموازنة بين الإنجاز والراحة!"],
        "lifestyle": lifestyle,
        "zodiac_fun": zodiac_fun,
        "voice_summary": voice_summary,
        "disclaimer": DISCLAIMER_AR,
        "reviewer": "مرايا",
    }


def _row_to_session(row: tuple[Any, ...]) -> dict[str, Any]:
    answers = json.loads(row[5] or "[]")
    scores = json.loads(row[6] or "{}")
    report = json.loads(row[7] or "{}")
    idx = len(answers)
    next_q = INTERVIEW_QUESTIONS[idx] if idx < len(INTERVIEW_QUESTIONS) else None
    pending_fu = None
    if answers and answers[-1].get("pending_followup"):
        pending_fu = answers[-1]["pending_followup"]
    return {
        "id": row[0],
        "owner_id": row[1],
        "mode": row[2],
        "camera_opt_in": bool(row[3]),
        "status": row[4],
        "answers_count": idx,
        "total_questions": len(INTERVIEW_QUESTIONS),
        "progress_pct": int(round((idx / len(INTERVIEW_QUESTIONS)) * 100)),
        "pending_followup": pending_fu,
        "next_question": (
            {"id": next_q["id"], "question": pending_fu, "trait": next_q["trait"], "is_followup": True}
            if (pending_fu and next_q)
            else ({"id": next_q["id"], "question": next_q["question"], "trait": next_q["trait"], "is_followup": False} if next_q else None)
        ),
        "answers": answers,
        "scores": scores,
        "report": report,
        "disclaimer": DISCLAIMER_AR,
        "self_upgrades": ANALYZER_SELF_UPGRADES,
        "created_at": row[8],
        "updated_at": row[9],
    }


def start_analysis_session(db_path: Path, owner_id: str = "owner", mode: str = "chat", camera_opt_in: bool = False) -> dict[str, Any]:
    _ensure_tables(db_path)
    md = "voice_live" if str(mode or "").strip() == "voice_live" else "chat"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO personality_sessions (owner_id, mode, camera_opt_in, status, answers_json, scores_json, report_json, created_at, updated_at) VALUES (?, ?, ?, 'active', '[]', '{}', '{}', ?, ?)",
                (str(owner_id or "owner"), md, 1 if camera_opt_in else 0, now, now),
            )
            sid = int(cur.lastrowid)
            row = conn.execute(
                "SELECT id, owner_id, mode, camera_opt_in, status, answers_json, scores_json, report_json, created_at, updated_at FROM personality_sessions WHERE id = ?",
                (sid,),
            ).fetchone()
    return _row_to_session(row)


def submit_analysis_answer(
    db_path: Path,
    owner_id: str,
    session_id: int,
    answer_text: str,
    speech_metrics: dict[str, Any] | None = None,
    interrupted: bool = False,
) -> dict[str, Any]:
    _ensure_tables(db_path)
    txt = str(answer_text or "").strip()
    if not txt:
        raise ValueError("اكتب أو قل إجابتك أولاً.")
    if len(txt) > 1200:
        txt = txt[:1200]
    uid = str(owner_id or "owner")
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, owner_id, mode, camera_opt_in, status, answers_json, scores_json, report_json, created_at, updated_at FROM personality_sessions WHERE id = ? AND owner_id = ?",
            (int(session_id), uid),
        ).fetchone()
        if not row:
            raise ValueError("جلسة التحليل غير موجودة.")
        answers = json.loads(row[5] or "[]")
        cues = estimate_speech_cues(speech_metrics)
        # If previous answer asked for one adaptive follow-up, merge it and advance cleanly!
        if answers and answers[-1].get("pending_followup"):
            answers[-1]["answer"] = (str(answers[-1]["answer"]) + " — " + txt)[:1200]
            answers[-1]["followup_answered"] = True
            answers[-1].pop("pending_followup", None)
            if cues:
                answers[-1]["speech_cues"] = cues
        else:
            if len(answers) >= len(INTERVIEW_QUESTIONS):
                return _row_to_session(row)
            q = INTERVIEW_QUESTIONS[len(answers)]
            followup = build_adaptive_followup(q, txt) if len(answers) < len(INTERVIEW_QUESTIONS) - 1 else None
            entry: dict[str, Any] = {
                "question_id": q["id"],
                "question": q["question"],
                "answer": txt,
                "interrupted_barge_in": bool(interrupted),
                "speech_cues": cues,
                "ts": now,
            }
            if followup:
                entry["pending_followup"] = followup
            answers.append(entry)
        scores = _score_answers(answers)
        waiting_fu = bool(answers and answers[-1].get("pending_followup"))
        done = len(answers) >= len(INTERVIEW_QUESTIONS) and not waiting_fu
        report = build_personality_report(answers, scores) if done else {}
        new_status = "done" if done else "active"
        with conn:
            conn.execute(
                "UPDATE personality_sessions SET status = ?, answers_json = ?, scores_json = ?, report_json = ?, updated_at = ? WHERE id = ?",
                (new_status, json.dumps(answers, ensure_ascii=False), json.dumps(scores), json.dumps(report, ensure_ascii=False), now, int(session_id)),
            )
            if done:
                comm_hint = str((report.get("lifestyle") or {}).get("communication") or "")
                existing = conn.execute("SELECT linked_to_agents FROM user_style_profiles WHERE owner_id = ?", (uid,)).fetchone()
                linked_val = int(existing[0]) if existing else 1
                conn.execute(
                    """
                    INSERT INTO user_style_profiles (owner_id, linked_to_agents, archetype, communication_hint, scores_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(owner_id) DO UPDATE SET
                        archetype = excluded.archetype,
                        communication_hint = excluded.communication_hint,
                        scores_json = excluded.scores_json,
                        updated_at = excluded.updated_at
                    """,
                    (uid, linked_val, str(report.get("archetype") or ""), comm_hint, json.dumps(scores), now),
                )
        updated = conn.execute(
            "SELECT id, owner_id, mode, camera_opt_in, status, answers_json, scores_json, report_json, created_at, updated_at FROM personality_sessions WHERE id = ?",
            (int(session_id),),
        ).fetchone()
    return _row_to_session(updated)


def list_analysis_sessions(db_path: Path, owner_id: str = "owner", limit: int = 15) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, owner_id, mode, camera_opt_in, status, answers_json, scores_json, report_json, created_at, updated_at FROM personality_sessions WHERE owner_id = ? ORDER BY updated_at DESC, id DESC LIMIT ?",
            (str(owner_id or "owner"), max(1, min(50, int(limit)))),
        ).fetchall()
    return [_row_to_session(r) for r in rows]


def delete_analysis_session(db_path: Path, owner_id: str, session_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM personality_sessions WHERE id = ? AND owner_id = ?", (int(session_id), str(owner_id or "owner")))
            return cur.rowcount > 0


def set_agent_style_link(db_path: Path, owner_id: str, linked: bool) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id or "owner")
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO user_style_profiles (owner_id, linked_to_agents, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET linked_to_agents = excluded.linked_to_agents, updated_at = excluded.updated_at
                """,
                (uid, 1 if linked else 0, now),
            )
    return get_user_style_profile(db_path, uid)


def get_user_style_profile(db_path: Path, owner_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id or "owner")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT linked_to_agents, archetype, communication_hint, scores_json, updated_at FROM user_style_profiles WHERE owner_id = ?",
            (uid,),
        ).fetchone()
    if not row:
        return {"linked_to_agents": True, "archetype": "", "communication_hint": "", "scores": {}, "has_profile": False, "updated_at": 0}
    scores = json.loads(row[3] or "{}")
    return {
        "linked_to_agents": bool(row[0]),
        "archetype": row[1],
        "communication_hint": row[2],
        "scores": scores,
        "has_profile": bool(row[1]),
        "updated_at": row[4],
    }


def format_style_directive(db_path: Path, owner_id: str) -> str:
    """Short non-intrusive tone hint injected into Zimil agent chats when user linked their style."""
    prof = get_user_style_profile(db_path, owner_id)
    if not prof.get("linked_to_agents") or not prof.get("has_profile"):
        return ""
    return (
        f"تفضيل أسلوب تواصل المستخدم (من «حلّلني» — قابل للتعطيل): "
        f"النمط التقريبي «{prof['archetype']}»، الأسلوب المفضّل: {prof['communication_hint']}. "
        f"كيّف نبرة وطول ردك بشكل لطيف وعملي بدون ما تشير للتحليل في كل رد."
    )


def get_progress_timeline(db_path: Path, owner_id: str, limit: int = 12) -> dict[str, Any]:
    """Chronological trait progression across completed sessions with first-to-latest deltas."""
    _ensure_tables(db_path)
    uid = str(owner_id or "owner")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, scores_json, report_json, created_at FROM personality_sessions WHERE owner_id = ? AND status = 'done' ORDER BY created_at ASC, id ASC LIMIT ?",
            (uid, max(1, min(36, int(limit)))),
        ).fetchall()
    points: list[dict[str, Any]] = []
    for sid, scores_raw, report_raw, ts in rows:
        sc = json.loads(scores_raw or "{}")
        rp = json.loads(report_raw or "{}")
        points.append({
            "session_id": sid,
            "date": time.strftime("%Y-%m-%d", time.gmtime(int(ts or 0))),
            "archetype": rp.get("archetype") or "",
            "scores": {k: int(sc.get(k, 55)) for k in TRAIT_META},
        })
    deltas = {}
    if len(points) >= 2:
        first, last = points[0]["scores"], points[-1]["scores"]
        for k in TRAIT_META:
            deltas[k] = last[k] - first[k]
    return {"points": points, "deltas": deltas, "trait_meta": TRAIT_META, "count": len(points)}


def export_starter_brain_bundle(db_path: Path | None = None) -> dict[str, Any]:
    """Local-first Day-1 starter bundle: ships verified general + shared brain ONLY (ZERO private user data)."""
    from zimil.brain.goal_hub import CURATED_HUB_PACKS
    from zimil.brain.zimil_suite import ZIMIL_TEMPLATES

    shared_entries: list[dict[str, Any]] = []
    if db_path is not None:
        from zimil.brain.shared_brain import list_shared_entries
        shared_entries = list_shared_entries(db_path, status="verified", limit=50)

    return {
        "bundle_format": "zimil-starter-brain/v2",
        "privacy_model": "phone_is_primary_server",
        "privacy_note": "هاتف المستخدم هو السيرفر الأساسي لبياناته ومحادثاته ومفاتيحه؛ هذه الحزمة تحتوي فقط على المعرفة العامة الموثّقة والعقل المشترك المفلتر.",
        "curated_packs_count": len(CURATED_HUB_PACKS),
        "templates_count": len(ZIMIL_TEMPLATES),
        "shared_brain_count": len(shared_entries),
        "packs": CURATED_HUB_PACKS,
        "templates": ZIMIL_TEMPLATES,
        "shared_brain": shared_entries,
        "exported_at": int(time.time()),
    }
