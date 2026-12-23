"""Zimil Ai v2.3.9 Modular Engine:
Three approved interactive coaches powered by مرايا + HR أفندي (strictly non-medical):
1) «حلّل العلاقة / الشراكة» (Partner/Team Compatibility):
   - Two sides answer the same 8 questions separately via invite code.
   - Outputs agreement points, communication friction points, and practical conflict rules.
   - Hard mutual privacy gate: raw answers remain hidden unless BOTH sides explicitly consent.
2) «مُدرّب المقابلات والتقديم للوظيفة» (Interview Coach + CV & Cover Letter Draft):
   - Live Voice (with barge-in + real ms pauses) or Chat across 5 job fields.
   - Evaluates speaking clarity/pace/hesitation and offers a stronger rephrased answer.
   - One-click compiles answers into a clean structured CV draft + ready cover letter.
3) «كوتش يومك والعادات الهادية» (Daily Coach & Calm Habits):
   - Calm 5-minute morning/evening routine tuned to chronotype (morning/night/balanced).
   - Tracks strictly up to 3 gentle daily habits (zero guilt/streak shaming).
   - Weekly مرايا reflection summary (reads zimil_tasks completion count if present).
"""

from __future__ import annotations

import contextlib
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from analyze_me import INTERVIEW_QUESTIONS, TRAIT_META, _score_answers, estimate_speech_cues

PARTNER_DISCLAIMER = (
    "تقدير عملي للتفاهم في التواصل فقط (للشغل أو الصداقة أو الشراكة) — "
    "وليس تشخيصاً نفسياً أو حكماً نهائياً على أي شخص."
)

INTERVIEW_FIELDS: dict[str, dict[str, Any]] = {
    "mobile_repair": {
        "label": "صيانة الموبايل والهاردوير",
        "questions": [
            "عرّفني بنفسك في دقيقة وإيه أكتر أعطال موبايل بتتفوق في تشخيصها وتصليحها؟",
            "عميل جالك غضبان عشان الجهاز فاصل بعد تصليح سابق — هتتعامل معاه إزاي؟",
            "احكيلي عن أصعب عطل واجهك وقدرت تحله بخطوات منظمة؟",
            "إزاي بتنظم شغلك وقت الزحمة عشان ماتتأخرش في التسليم وماتغلطش؟",
        ],
    },
    "software": {
        "label": "برمجة وتطوير مواقع/تطبيقات",
        "questions": [
            "عرّفني بنفسك في دقيقة وأهم مشروع عملي بنيته بنفسك؟",
            "لما تقابلك bug مش مفهومة في الإنتاج، بتفكر وتمشي إزاي لحد ما تحلها؟",
            "احكيلي عن موقف اختلفت فيه مع زميل في قرار تقني وحليتوه إزاي؟",
            "إزاي بتتعلم تقنية جديدة بسرعة وبتوازن بين السرعة وجودة الكود؟",
        ],
    },
    "sales": {
        "label": "مبيعات وتسويق",
        "questions": [
            "قدّم نفسك في دقيقة وإيه أكبر إنجاز بيعي أو إقناع حققته؟",
            "لو عميل قالك «السعر غالي»، بترد إزاي بهدوء وذكاء؟",
            "إزاي بتتابع مع عميل مهتم بس متردد من غير ما تزهقه؟",
            "لو التارجت مضغوط آخر الشهر، بتخطط أسبوعك إزاي؟",
        ],
    },
    "customer_support": {
        "label": "خدمة عملاء",
        "questions": [
            "عرّفني بنفسك وليه بتستمتع بمساعدة العملاء؟",
            "عميل بيتكلم بنبرة عالية ومش واضح — إزاي تهدّيه وتوصل لأصل المشكلة؟",
            "احكيلي عن مرة حوّلت فيها شكوى صعبة لتقييم إيجابي؟",
            "إزاي تحافظ على هدوءك وتركيزك مع عدد كبير من المكالمات/الرسايل؟",
        ],
    },
    "general": {
        "label": "مقابلة عامة لأي وظيفة",
        "questions": [
            "عرّفني بنفسك في دقيقة وإيه أهم 3 مهارات بتميزك؟",
            "إيه أكتر موقف صعب اتعلمت منه في شغلك أو دراستك؟",
            "ليه شايف إنك إضافة قوية للفريق اللي بتقدم فيه؟",
            "إيه هدفك المهني في الـ 6 شهور الجاية؟",
        ],
    },
}

DEFAULT_HABITS: list[dict[str, str]] = [
    {"id": "walk", "label": "مشي أو حركة خفيفة 15 دقيقة"},
    {"id": "read", "label": "قراءة أو تعلم مركز 15 دقيقة"},
    {"id": "focus", "label": "جلسة تركيز واحدة بدون تشتت"},
]

ROUTINES_BY_CHRONOTYPE: dict[str, dict[str, list[str]]] = {
    "morning": {
        "label": "إيقاع صباحي (مبكر)",
        "morning": ["كوب مياه + تهوية دقيقة", "اكتب أهم أولوية واحدة لليوم", "ابدأ أصعب خطوة في أول ساعة"],
        "evening": ["اقفل المهام وراجع إنجازك بلطف", "جهّز أول مهمة لبكرة الصبح", "ابعد عن الشاشات قبل النوم بـ 30 دقيقة"],
    },
    "night": {
        "label": "إيقاع مسائي (ليلي)",
        "morning": ["بداية هادية بدون ضغط ومياه", "مهام روتينية سريعة في النهار", "ادّي نفسك استراحة قصيرة قبل المساء"],
        "evening": ["جلسة تركيز ذهبية 30 دقيقة للعمل الإبداعي", "تلخيص سريع للي اتعمل النهارده", "تهدئة الإضاءة 20 دقيقة قبل النوم"],
    },
    "balanced": {
        "label": "إيقاع متوازن",
        "morning": ["مياه + تحديد 3 أولويات خفيفة", "مشي 5–10 دقايق لتنشيط الجسم", "ابدأ بمهمة قصيرة تبني الزخم"],
        "evening": ["شطب اللي أنجزته بدون لوم للنفس", "تنظيف سريع للمكان/المكتب", "تجهيز هادي لبكرة"],
    },
}


def _ensure_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS partner_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invite_code TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL DEFAULT 'توافق شراكة',
                    creator_id TEXT NOT NULL,
                    creator_name TEXT NOT NULL DEFAULT 'الطرف الأول',
                    creator_answers_json TEXT NOT NULL DEFAULT '[]',
                    creator_share_raw INTEGER NOT NULL DEFAULT 0,
                    partner_id TEXT NOT NULL DEFAULT '',
                    partner_name TEXT NOT NULL DEFAULT 'الطرف الثاني',
                    partner_answers_json TEXT NOT NULL DEFAULT '[]',
                    partner_share_raw INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS interview_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL,
                    field_key TEXT NOT NULL DEFAULT 'general',
                    target_role TEXT NOT NULL DEFAULT '',
                    candidate_name TEXT NOT NULL DEFAULT '',
                    answers_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS habit_profiles (
                    owner_id TEXT PRIMARY KEY,
                    chronotype TEXT NOT NULL DEFAULT 'balanced',
                    habits_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS habit_logs (
                    owner_id TEXT NOT NULL,
                    habit_id TEXT NOT NULL,
                    day_key TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (owner_id, habit_id, day_key)
                )
                """
            )


def _gen_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "ZN-" + "".join(secrets.choice(alphabet) for _ in range(4))


# ── 1) Partner / Relationship / Work Compatibility ──────────────────────────

def _build_partner_report(name_a: str, ans_a: list[dict[str, Any]], name_b: str, ans_b: list[dict[str, Any]]) -> dict[str, Any]:
    scores_a = _score_answers(ans_a)
    scores_b = _score_answers(ans_b)
    agreements: list[str] = []
    frictions: list[str] = []
    rules: list[str] = []
    comparisons: list[dict[str, Any]] = []
    total_sim = 0

    for tid, meta in TRAIT_META.items():
        sa, sb = scores_a[tid], scores_b[tid]
        diff = abs(sa - sb)
        sim = max(0, 100 - diff)
        total_sim += sim
        comparisons.append({"id": tid, "label": meta["label"], "color": meta["color"], "a": sa, "b": sb, "diff": diff})
        if diff <= 15:
            agreements.append(f"توافق قوي في «{meta['label']}» ({sa} و {sb}) — نفس الإيقاع تقريباً.")
        elif diff >= 25:
            frictions.append(f"اختلاف ملحوظ في «{meta['label']}» ({sa} عند {name_a} مقابل {sb} عند {name_b}) — محتاج تفاهم واضح مش صدام.")
            if tid == "conscientiousness":
                rules.append("اتفقوا على قائمة خطوات مكتوبة واحدة ترضي الطرف المنظم وتدي مساحة مرونة للطرف العفوي.")
            elif tid == "extraversion":
                rules.append("وقت الضغط أو بعد يوم طويل، ادي الطرف الهادي 20 دقيقة سكون قبل أي نقاش مهم.")
            elif tid == "calmness":
                rules.append("قاعدة 5 دقايق هدوء: لو الحوار سخن، أوقفوه 5 دقايق وكملوا بعد ما النفس يهدى.")
            elif tid == "agreeableness":
                rules.append("افصلوا بين صراحة الرأي وبين التقدير الشخصي: «أنا أقدّر تعبك، بس عندي رأي مختلف في النقطة دي».")
            elif tid == "openness":
                rules.append("جرّبوا الأفكار الجديدة على نطاق صغير وتجربة أسبوع قبل اعتمادها بشكل دائم.")

    compat_score = int(round(total_sim / max(1, len(TRAIT_META))))
    if not rules:
        rules.append("حافظوا على جلسة مراجعة أسبوعية هادية 10 دقايق لسماع بعض بدون مقاطعة.")
    return {
        "compatibility_score": compat_score,
        "comparisons": comparisons,
        "agreements": agreements or ["التقارب متوازن — كل طرف بيكمّل التاني بشكل لطيف."],
        "frictions": frictions or ["لا توجد نقاط خلاف حادة في أسلوب التواصل الظاهر."],
        "disagreement_rules": rules,
        "disclaimer": PARTNER_DISCLAIMER,
    }


def _serialize_partner(row: tuple[Any, ...], viewer_id: str) -> dict[str, Any]:
    (
        sid, code, title, creator_id, creator_name, c_ans_raw, c_share,
        partner_id, partner_name, p_ans_raw, p_share, created_at, updated_at,
    ) = row
    c_ans = json.loads(c_ans_raw or "[]")
    p_ans = json.loads(p_ans_raw or "[]")
    role = "creator" if viewer_id == creator_id else ("partner" if viewer_id == partner_id else "observer")
    both_consent = bool(c_share) and bool(p_share)
    my_ans = c_ans if role == "creator" else (p_ans if role == "partner" else [])
    next_q = INTERVIEW_QUESTIONS[len(my_ans)] if len(my_ans) < len(INTERVIEW_QUESTIONS) else None
    ready = len(c_ans) >= len(INTERVIEW_QUESTIONS) and len(p_ans) >= len(INTERVIEW_QUESTIONS)
    report = _build_partner_report(creator_name, c_ans, partner_name, p_ans) if ready else None

    return {
        "id": sid,
        "invite_code": code,
        "title": title,
        "role": role,
        "creator_name": creator_name,
        "partner_name": partner_name if partner_id else "في انتظار الطرف الثاني...",
        "creator_progress": len(c_ans),
        "partner_progress": len(p_ans),
        "total_questions": len(INTERVIEW_QUESTIONS),
        "creator_share_raw": bool(c_share),
        "partner_share_raw": bool(p_share),
        "mutual_raw_visible": both_consent,
        "my_answers": my_ans,
        # HARD PRIVACY GATE: never return the other side's raw answers unless BOTH explicitly agreed!
        "other_raw_answers": (
            (p_ans if role == "creator" else c_ans)
            if (both_consent and role in ("creator", "partner"))
            else None
        ),
        "next_question": ({"id": next_q["id"], "question": next_q["question"]} if next_q and role in ("creator", "partner") else None),
        "ready": ready,
        "report": report,
        "disclaimer": PARTNER_DISCLAIMER,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def create_partner_session(db_path: Path, creator_id: str, creator_name: str = "أنا", title: str = "توافق شراكة") -> dict[str, Any]:
    _ensure_tables(db_path)
    code = _gen_code()
    now = int(time.time())
    cname = str(creator_name or "أنا").strip()[:40] or "أنا"
    ttl = str(title or "توافق شراكة").strip()[:60] or "توافق شراكة"
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO partner_sessions (invite_code, title, creator_id, creator_name, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (code, ttl, str(creator_id), cname, now, now),
            )
        row = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
    return _serialize_partner(row, str(creator_id))


def join_partner_session(db_path: Path, partner_id: str, invite_code: str, partner_name: str = "الشريك") -> dict[str, Any]:
    _ensure_tables(db_path)
    code = str(invite_code or "").strip().upper()
    pname = str(partner_name or "الشريك").strip()[:40] or "الشريك"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
        if not row:
            raise ValueError("كود الدعوة غير موجود — راجع الكود وحاول تاني.")
        if row[3] == str(partner_id):
            return _serialize_partner(row, str(partner_id))
        if row[7] and row[7] != str(partner_id):
            raise ValueError("الجلسة دي مكتملة بالفعل بطرفين آخرين.")
        with conn:
            conn.execute(
                "UPDATE partner_sessions SET partner_id = ?, partner_name = ?, updated_at = ? WHERE invite_code = ?",
                (str(partner_id), pname, now, code),
            )
        updated = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
    return _serialize_partner(updated, str(partner_id))


def submit_partner_answer(db_path: Path, user_id: str, invite_code: str, answer_text: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    txt = str(answer_text or "").strip()
    if not txt:
        raise ValueError("اكتب إجابتك الأول.")
    code = str(invite_code or "").strip().upper()
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
        if not row:
            raise ValueError("جلسة الشراكة غير موجودة.")
        uid = str(user_id)
        if uid == row[3]:
            col, ans_raw = "creator_answers_json", row[5]
        elif uid == row[7]:
            col, ans_raw = "partner_answers_json", row[9]
        else:
            raise ValueError("أنت لست طرفاً في الجلسة دي.")
        answers = json.loads(ans_raw or "[]")
        if len(answers) < len(INTERVIEW_QUESTIONS):
            q = INTERVIEW_QUESTIONS[len(answers)]
            answers.append({"question_id": q["id"], "question": q["question"], "answer": txt[:800], "ts": now})
            with conn:
                conn.execute(f"UPDATE partner_sessions SET {col} = ?, updated_at = ? WHERE invite_code = ?", (json.dumps(answers, ensure_ascii=False), now, code))
        updated = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
    return _serialize_partner(updated, uid)


def set_partner_raw_consent(db_path: Path, user_id: str, invite_code: str, allow: bool) -> dict[str, Any]:
    _ensure_tables(db_path)
    code = str(invite_code or "").strip().upper()
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
        if not row:
            raise ValueError("جلسة الشراكة غير موجودة.")
        uid = str(user_id)
        if uid == row[3]:
            col = "creator_share_raw"
        elif uid == row[7]:
            col = "partner_share_raw"
        else:
            raise ValueError("أنت لست طرفاً في الجلسة دي.")
        with conn:
            conn.execute(f"UPDATE partner_sessions SET {col} = ?, updated_at = ? WHERE invite_code = ?", (1 if allow else 0, now, code))
        updated = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE invite_code = ?",
            (code,),
        ).fetchone()
    return _serialize_partner(updated, uid)


def list_partner_sessions(db_path: Path, user_id: str) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    uid = str(user_id)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, invite_code, title, creator_id, creator_name, creator_answers_json, creator_share_raw, partner_id, partner_name, partner_answers_json, partner_share_raw, created_at, updated_at FROM partner_sessions WHERE creator_id = ? OR partner_id = ? ORDER BY updated_at DESC LIMIT 20",
            (uid, uid),
        ).fetchall()
    return [_serialize_partner(r, uid) for r in rows]


def delete_partner_session(db_path: Path, user_id: str, invite_code: str) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM partner_sessions WHERE invite_code = ? AND creator_id = ?", (str(invite_code).strip().upper(), str(user_id)))
            return cur.rowcount > 0


# ── 2) Interview Coach + Live Rephrasing + CV & Cover Letter ────────────────

def _rephrase_feedback(question: str, answer: str, cues: dict[str, Any]) -> tuple[int, str, str]:
    words = answer.split()
    score = 52
    tips: list[str] = []
    if len(words) >= 18:
        score += 18
    elif len(words) < 8:
        tips.append("الإجابة قصيرة شوية — زوّد مثال عملي واحد أو نتيجة حققتها.")
    else:
        score += 9
    if any(w in answer for w in ("نتيجة", "نجح", "اتعلمت", "حليت", "زود", "وفرت", "سلمت", "عميل", "مشروع", "%")):
        score += 15
    else:
        tips.append("اذكر نتيجة واضحة أو رقم (حتى لو تقريبي) عشان HR أفندي يقتنع بسرعة.")
    if cues.get("hesitation_ratio", 0) >= 0.22:
        score -= 6
        tips.append("حاول تاخد نفس قصير قبل البداية لتقليل الوقفات والتردد.")
    elif cues.get("wpm"):
        score += 6
    score = max(25, min(98, score))

    stronger = (
        f"صياغة أقوى مقترحة: «في موقف مشابه، بدأت بفهم المشكلة بهدوء، "
        f"نفذت خطة عملية واضحة ({' '.join(words[:14])}...)، والنتيجة كانت حل منظم ورضا واضح.»"
    )
    tip_text = " ".join(tips) if tips else "ممتاز! إجابة متزنة وواضحة جداً."
    return score, tip_text, stronger


def build_cv_and_cover_letter(row_dict: dict[str, Any]) -> dict[str, str]:
    name = row_dict.get("candidate_name") or "المرشح"
    field_label = INTERVIEW_FIELDS.get(row_dict.get("field_key", "general"), INTERVIEW_FIELDS["general"])["label"]
    role = row_dict.get("target_role") or field_label
    answers = row_dict.get("answers") or []
    highlights = [f"- {a['answer'][:160]}" for a in answers if a.get("answer")][:4]
    hl_block = "\n".join(highlights) if highlights else "- مهارات عملية وتنظيمية جاهزة للتنفيذ."

    cv_text = (
        f"# {name}\n"
        f"**الوظيفة المستهدفة:** {role}\n\n"
        f"## ملخص مهني\n"
        f"مرشح عملي في مجال {field_label}، يهتم بالحل المنظم والتواصل الواضح والالتزام بالتسليم.\n\n"
        f"## أبرز النقاط والخبرات (من إجاباتك)\n{hl_block}\n\n"
        f"## مهارات أساسية\n"
        f"- تشخيص المشكلات وحلها خطوة بخطوة\n- تواصل هادئ وواضح مع العملاء والفريق\n- تنظيم الأولويات وإدارة الوقت\n"
    )
    cover_letter = (
        f"تحية طيبة،\n\n"
        f"أتقدم بطلب للانضمام إليكم في وظيفة ({role}). من خلال تجربتي في {field_label}، "
        f"أركز دائماً على تقديم حل عملي وسريع مع تواصل محترم يريح العميل والفريق.\n\n"
        f"يسعدني جداً عرض أمثلة عملية من شغلي خلال المقابلة.\n\n"
        f"خالص التحية،\n{name}"
    )
    return {"cv_markdown": cv_text, "cover_letter": cover_letter}


def _serialize_interview(row: tuple[Any, ...]) -> dict[str, Any]:
    sid, owner_id, field_key, target_role, cand_name, ans_raw, status, created_at, updated_at = row
    f_info = INTERVIEW_FIELDS.get(field_key, INTERVIEW_FIELDS["general"])
    qs = f_info["questions"]
    answers = json.loads(ans_raw or "[]")
    next_q = qs[len(answers)] if len(answers) < len(qs) else None
    avg_clarity = int(round(sum(a.get("clarity_score", 0) for a in answers) / len(answers))) if answers else 0
    out = {
        "id": sid,
        "owner_id": owner_id,
        "field_key": field_key,
        "field_label": f_info["label"],
        "target_role": target_role or f_info["label"],
        "candidate_name": cand_name,
        "answers": answers,
        "answers_count": len(answers),
        "total_questions": len(qs),
        "avg_clarity": avg_clarity,
        "next_question": next_q,
        "status": status,
        "created_at": created_at,
        "updated_at": updated_at,
    }
    if status == "done" or len(answers) >= 1:
        out["documents"] = build_cv_and_cover_letter(out)
    return out


def start_interview_session(db_path: Path, owner_id: str, field_key: str = "general", target_role: str = "", candidate_name: str = "") -> dict[str, Any]:
    _ensure_tables(db_path)
    fk = field_key if field_key in INTERVIEW_FIELDS else "general"
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute(
                "INSERT INTO interview_sessions (owner_id, field_key, target_role, candidate_name, answers_json, status, created_at, updated_at) VALUES (?, ?, ?, ?, '[]', 'active', ?, ?)",
                (str(owner_id), fk, str(target_role or "").strip()[:60], str(candidate_name or "").strip()[:60], now, now),
            )
            sid = int(cur.lastrowid)
        row = conn.execute("SELECT id, owner_id, field_key, target_role, candidate_name, answers_json, status, created_at, updated_at FROM interview_sessions WHERE id = ?", (sid,)).fetchone()
    return _serialize_interview(row)


def submit_interview_answer(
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
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, owner_id, field_key, target_role, candidate_name, answers_json, status, created_at, updated_at FROM interview_sessions WHERE id = ? AND owner_id = ?",
            (int(session_id), str(owner_id)),
        ).fetchone()
        if not row:
            raise ValueError("جلسة المقابلة غير موجودة.")
        qs = INTERVIEW_FIELDS.get(row[2], INTERVIEW_FIELDS["general"])["questions"]
        answers = json.loads(row[5] or "[]")
        if len(answers) < len(qs):
            q = qs[len(answers)]
            cues = estimate_speech_cues(speech_metrics)
            clarity, tip, stronger = _rephrase_feedback(q, txt, cues)
            answers.append({
                "question": q,
                "answer": txt[:1200],
                "clarity_score": clarity,
                "tip": tip,
                "stronger_rephrase": stronger,
                "speech_cues": cues,
                "interrupted_barge_in": bool(interrupted),
                "ts": now,
            })
        new_status = "done" if len(answers) >= len(qs) else "active"
        with conn:
            conn.execute(
                "UPDATE interview_sessions SET answers_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (json.dumps(answers, ensure_ascii=False), new_status, now, int(session_id)),
            )
        updated = conn.execute("SELECT id, owner_id, field_key, target_role, candidate_name, answers_json, status, created_at, updated_at FROM interview_sessions WHERE id = ?", (int(session_id),)).fetchone()
    return _serialize_interview(updated)


def list_interview_sessions(db_path: Path, owner_id: str) -> list[dict[str, Any]]:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, owner_id, field_key, target_role, candidate_name, answers_json, status, created_at, updated_at FROM interview_sessions WHERE owner_id = ? ORDER BY updated_at DESC LIMIT 15",
            (str(owner_id),),
        ).fetchall()
    return [_serialize_interview(r) for r in rows]


def delete_interview_session(db_path: Path, owner_id: str, session_id: int) -> bool:
    _ensure_tables(db_path)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM interview_sessions WHERE id = ? AND owner_id = ?", (int(session_id), str(owner_id)))
            return cur.rowcount > 0


# ── 3) Calm Daily Coach & Max-3 Habits ───────────────────────────────────────

def _day_keys_last_7() -> list[str]:
    base = time.time()
    return [time.strftime("%Y-%m-%d", time.gmtime(base - (i * 86400))) for i in range(6, -1, -1)]


def save_habit_profile(db_path: Path, owner_id: str, chronotype: str, habits: list[dict[str, str]]) -> dict[str, Any]:
    _ensure_tables(db_path)
    ct = chronotype if chronotype in ROUTINES_BY_CHRONOTYPE else "balanced"
    cleaned: list[dict[str, str]] = []
    for idx, h in enumerate((habits or [])[:3]):
        label = str(h.get("label") or "").strip()[:60]
        if not label:
            continue
        hid = str(h.get("id") or f"h{idx+1}").strip()[:20] or f"h{idx+1}"
        cleaned.append({"id": hid, "label": label})
    if not cleaned:
        cleaned = list(DEFAULT_HABITS)
    now = int(time.time())
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        with conn:
            conn.execute(
                "INSERT INTO habit_profiles (owner_id, chronotype, habits_json, updated_at) VALUES (?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET chronotype = excluded.chronotype, habits_json = excluded.habits_json, updated_at = excluded.updated_at",
                (str(owner_id), ct, json.dumps(cleaned, ensure_ascii=False), now),
            )
    return get_habit_dashboard(db_path, owner_id)


def toggle_habit_today(db_path: Path, owner_id: str, habit_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    uid = str(owner_id)
    hid = str(habit_id or "").strip()[:20]
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        cur = conn.execute("SELECT done FROM habit_logs WHERE owner_id = ? AND habit_id = ? AND day_key = ?", (uid, hid, today)).fetchone()
        new_val = 0 if (cur and int(cur[0]) == 1) else 1
        with conn:
            conn.execute(
                "INSERT INTO habit_logs (owner_id, habit_id, day_key, done) VALUES (?, ?, ?, ?) ON CONFLICT(owner_id, habit_id, day_key) DO UPDATE SET done = excluded.done",
                (uid, hid, today, new_val),
            )
    return get_habit_dashboard(db_path, owner_id)


def get_habit_dashboard(db_path: Path, owner_id: str) -> dict[str, Any]:
    _ensure_tables(db_path)
    uid = str(owner_id)
    days = _day_keys_last_7()
    today = days[-1]
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute("SELECT chronotype, habits_json FROM habit_profiles WHERE owner_id = ?", (uid,)).fetchone()
        if row:
            ct, habits = row[0], json.loads(row[1] or "[]")
        else:
            ct, habits = "balanced", list(DEFAULT_HABITS)
        logs = conn.execute(
            "SELECT habit_id, day_key, done FROM habit_logs WHERE owner_id = ? AND day_key >= ?",
            (uid, days[0]),
        ).fetchall()
        # Gently pull completed tasks count if phone_actions created zimil_tasks
        tasks_done = 0
        try:
            t_row = conn.execute("SELECT COUNT(*) FROM zimil_tasks WHERE owner_id = ? AND done = 1", (uid,)).fetchone()
            tasks_done = int(t_row[0]) if t_row else 0
        except sqlite3.OperationalError:
            tasks_done = 0

    done_map = {(h, d): bool(v) for h, d, v in logs}
    habit_items = []
    total_week = 0
    best_habit = ("", -1)
    weak_habit = ("", 99)
    for h in habits[:3]:
        hid = h["id"]
        week_count = sum(1 for d in days if done_map.get((hid, d), False))
        total_week += week_count
        if week_count > best_habit[1]:
            best_habit = (h["label"], week_count)
        if week_count < weak_habit[1]:
            weak_habit = (h["label"], week_count)
        habit_items.append({
            "id": hid,
            "label": h["label"],
            "done_today": done_map.get((hid, today), False),
            "week_count": week_count,
            "days": [{"day": d, "done": done_map.get((hid, d), False)} for d in days],
        })

    routine = ROUTINES_BY_CHRONOTYPE.get(ct, ROUTINES_BY_CHRONOTYPE["balanced"])
    weekly_summary = (
        f"ملخص مرايا الأسبوعي الهادي: أنجزت {total_week} من {len(habit_items) * 7} خطوة عادة"
        + (f" + {tasks_done} مهمة مكتملة." if tasks_done else ".")
        + (f" أقوى نقطة ثابتة كانت «{best_habit[0]}» ({best_habit[1]}/7)." if best_habit[0] else "")
        + (f" ومن غير أي ضغط، ممكن نسهّل «{weak_habit[0]}» لنص الوقت الأسبوع الجاي." if weak_habit[0] and weak_habit[1] < 4 else " استمر على الإيقاع الجميل ده!")
    )
    return {
        "chronotype": ct,
        "routine": routine,
        "habits": habit_items,
        "weekly_done": total_week,
        "weekly_target": len(habit_items) * 7,
        "tasks_done": tasks_done,
        "weekly_summary": weekly_summary,
        "max_habits": 3,
    }
