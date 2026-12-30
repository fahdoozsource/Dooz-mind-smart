"""Record 51 (owner): ZiMiL learns EVERY DAY and EXAMINES ITSELF.

The owner's directive, plainly: the knowledge-first brain must be
professional and FAST — searching trustworthy information and running
daily tests/exams so ZiMiL learns quickly, with something new every
day. This module is the daily engine:

- A rotating curriculum of practical topics (one per day).
- Each day ZiMiL searches its OWN verified lessons for the topic
  (knowledge_brain, zero external models). Found → a self-exam built
  from the lesson itself (cause / fix / summary questions). The owner
  (or ZiMiL) answers «جوابي: …» and gets an honest score.
- Not found → the topic joins the persisted «هنتعلمها» queue and the
  report says so plainly, with the exact way to teach it («احفظ درس…»)
  so the queue drains into verified memory — and from then on the
  brain answers it by itself, fast, model-free.

Honesty: exams test what is actually stored; nothing is invented.
The daily tick is date-based and idempotent (safe to call any time).
"""

from __future__ import annotations

import datetime
import json
import time
from pathlib import Path
from typing import Any

from zimil.brain.knowledge_brain import _norm, _tokens
from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "brain_daily.json"

TOPICS: list[dict[str, Any]] = [
    {"title_ar": "أمن معلومات أنظمتنا والدفاع عنها", "area_ar": "حماية",
     "queries": ["امن المعلومات", "حماية النظام", "صلاحيات", "اختراق"]},
    {"title_ar": "صيانة تيرمكس وأندرويد والأداء", "area_ar": "صيانة",
     "queries": ["تيرمكس", "اداء التليفون", "بطء", "مساحة تخزين"]},
    {"title_ar": "الشبكات والواي فاي والاتصال بين الأجهزة", "area_ar": "شبكات",
     "queries": ["واي فاي", "شبكة", "اتصال اجهزة", "راوتر"]},
    {"title_ar": "برمجة بايثون للأتمتة وحل المشاكل", "area_ar": "برمجة",
     "queries": ["بايثون", "اتمتة", "سكربت", "كود"]},
    {"title_ar": "قواعد البيانات والذاكرة الموثوقة", "area_ar": "بيانات",
     "queries": ["قاعدة بيانات", "ذاكرة", "درس موثق", "بحث في الدروس"]},
    {"title_ar": "التصميم وتجربة المستخدم في الواجهات", "area_ar": "تصميم",
     "queries": ["تصميم", "واجهة", "تجربة مستخدم"]},
    {"title_ar": "الصوتيات ومعالجة الكلام والنداء الصوتي", "area_ar": "صوت",
     "queries": ["صوت", "كلام", "نداء", "ميكروفون", "تفريغ صوتي"]},
    {"title_ar": "الذكاء الاصطناعي المحلي والنماذج المفتوحة", "area_ar": "ذكاء اصطناعي",
     "queries": ["نموذج محلي", "ذكاء اصطناعي", "Ollama", "Qwen"]},
    {"title_ar": "إدارة المشاريع والمهام والفرق", "area_ar": "إدارة",
     "queries": ["مهام", "مشروع", "تنظيم", "فريق"]},
    {"title_ar": "اللغة العربية والإملاء الصحيح (الياء والألف المقصورة)", "area_ar": "عربي",
     "queries": ["املاء", "الياء", "الألف المقصورة", "المعنى مش على الرسم"]},
    {"title_ar": "الرياضيات التطبيقية والحساب السريع", "area_ar": "رياضيات",
     "queries": ["حساب", "نسبة", "رياضيات"]},
    {"title_ar": "GitHub والتحكم في النسخ والنشر", "area_ar": "نسخ",
     "queries": ["GitHub", "كوميت", "فرع", "نشر"]},
    {"title_ar": "البحث الموثوق وتقييم المصادر", "area_ar": "بحث",
     "queries": ["مصدر موثوق", "بحث", "تحقق", "مصادر"]},
    {"title_ar": "التعلم من الأخطاء وتوثيق الدروس", "area_ar": "تعلم",
     "queries": ["درس", "خطأ", "اصلاح", "توثيق"]},
    {"title_ar": "أجهزة الاستشعار والكاميرات والرؤية", "area_ar": "إلكترونيات",
     "queries": ["كاميرا", "حساس", "رؤية", "مستشعر"]},
    {"title_ar": "الروبوتات والوكلاء الأذكياء المتعاونين", "area_ar": "وكلاء",
     "queries": ["وكيل", "روبوت", "تناغم", "شركة"]},
]


def _read_state() -> dict[str, Any]:
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_state(state: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_FILE)
    except Exception:
        pass


def topic_for(day: datetime.date | None = None) -> dict[str, Any]:
    d = day or datetime.date.today()
    return TOPICS[d.timetuple().tm_yday % len(TOPICS)]


def _find_lesson(mem: Any, topic: dict[str, Any]) -> dict[str, Any] | None:
    """Best VERIFIED lesson for the topic (token overlap, honest bar)."""
    if mem is None:
        return None
    best: dict[str, Any] | None = None
    best_score = 0.0
    for q in topic.get("queries") or []:
        try:
            rows = list(mem.search_lessons(str(q), limit=5) or [])
        except Exception:
            continue
        q_toks = _tokens(str(q))
        for ls in rows:
            if str(ls.get("status") or "verified") != "verified":
                continue
            hay = _norm(f"{ls.get('title') or ''} {ls.get('root_cause') or ''} "
                        f"{ls.get('fix') or ''} {ls.get('body') or ''} "
                        f"{ls.get('plain_summary') or ''}")
            toks = set(hay.split())
            score = (len(q_toks & toks) / max(1, len(q_toks))) if q_toks else 0.0
            if score > best_score:
                best_score, best = score, ls
    return best if best_score >= 0.34 else None


def _questions_from(lesson: dict[str, Any]) -> list[dict[str, str]]:
    title = str(lesson.get("title") or "الدرس")
    out: list[dict[str, str]] = []
    cause = " ".join(str(lesson.get("root_cause") or "").split())
    fix = " ".join(str(lesson.get("fix") or lesson.get("body") or "").split())
    summary = " ".join(str(lesson.get("plain_summary") or "").split())
    if cause:
        out.append({"q": f"١) إيه السبب/المشكلة في درس «{title}»؟", "a": cause})
    if fix:
        out.append({"q": f"{len(out) + 1}) إيه الحل/الإصلاح في درس «{title}»؟", "a": fix})
    if summary and len(out) < 3:
        out.append({"q": f"{len(out) + 1}) لخّص درس «{title}» في سطر من عندك.", "a": summary})
    return out[:3]


def _queue_topic(state: dict[str, Any], topic: dict[str, Any]) -> None:
    q = state.setdefault("to_learn", [])
    if topic["title_ar"] not in q:
        q.append(topic["title_ar"])
        q.sort()
        state["to_learn"] = q[-60:]


def today_report(mem: Any, day: datetime.date | None = None) -> dict[str, Any]:
    """The daily learning card: today's topic, what ZiMiL already knows
    about it from verified memory (or honestly doesn't), and the exam."""
    d = day or datetime.date.today()
    ds = d.isoformat()
    topic = topic_for(d)
    lesson = _find_lesson(mem, topic)
    state = _read_state()
    days = state.setdefault("days", {})
    entry = days.get(ds) or {}
    if lesson:
        entry = {**entry, "topic": topic["title_ar"],
                 "lesson_id": lesson.get("id"), "found": True}
        days[ds] = entry
        _write_state(state)
        title = str(lesson.get("title") or "")
        fix = " ".join(str(lesson.get("fix") or lesson.get("body") or "").split())[:300]
        score = entry.get("score")
        report = (
            f"📅 درس النهارده ({ds}): «{topic['title_ar']}»\n"
            f"📚 عندي درس موثّق عنه من ذاكرتي: «{title}»"
            + (f"\n• الخلاصة: {fix}" if fix else "")
            + (f"\n🏆 آخر نتيجة اختبار: {score}٪" if score is not None else "")
            + "\n\n🧪 جاهز للامتحان؟ قولي «اختبر نفسك» واجاوبك على أسئلة من الدرس نفسه، "
              "وبعدين ابعت «جوابي: …» واقولك نتيجتك بصدق."
        )
        return {"ok": True, "date": ds, "topic": topic, "found": True,
                "lesson_id": lesson.get("id"), "lesson_title": title,
                "score": score, "report_ar": report}
    _queue_topic(state, topic)
    entry = {**entry, "topic": topic["title_ar"], "found": False}
    days[ds] = entry
    _write_state(state)
    report = (
        f"📅 درس النهارده ({ds}): «{topic['title_ar']}»\n"
        f"🔍 دورت في ذاكرتي الموثّقة كلها — لسه ما عنديش درس موثّق عن الموضوع ده، "
        f"فضفته لقايمة «هنتعلمها» ({len(state.get('to_learn') or [])} موضوع) وبشتغل عليه. "
        f"وعشان أتعلمه بسرعة: قولي «احفظ درس: …» بأي معلومة موثّقة، أو «ابحث واتعلّم عن {topic['title_ar']}» "
        f"وأنا أجيبه من مصدر موثوق وأحفظه — وبعد كده هيبقى عندي في ذاكرتي وأمتحن نفسي فيه كل يوم."
    )
    return {"ok": True, "date": ds, "topic": topic, "found": False,
            "to_learn_count": len(state.get("to_learn") or []),
            "report_ar": report}


def start_test(mem: Any, day: datetime.date | None = None) -> dict[str, Any]:
    """Build today's self-exam from the verified lesson (questions only;
    answers stay sealed in state until «جوابي» arrives)."""
    d = day or datetime.date.today()
    ds = d.isoformat()
    topic = topic_for(d)
    lesson = _find_lesson(mem, topic)
    if not lesson:
        rep = today_report(mem, d)
        return {"ok": False, "found": False, "report_ar": rep["report_ar"]}
    questions = _questions_from(lesson)
    if not questions:
        return {"ok": False, "found": False,
                "report_ar": "الدرس الموجود ناقص تفاصيل كفاية للامتحان — علّمهولي أكمل بـ«احفظ درس: …»."}
    state = _read_state()
    state["pending_test"] = {"date": ds, "lesson_id": lesson.get("id"),
                             "topic": topic["title_ar"], "started_at": time.time(),
                             "questions": questions}
    _write_state(state)
    report = (
        f"🧪 امتحان النهارده الذاتي — الموضوع: «{topic['title_ar']}»\n"
        f"الدرس: «{lesson.get('title') or ''}»\n\n"
        + "\n".join(q["q"] for q in questions)
        + "\n\n✍️ جاوب برقم كل سؤال وابعت: «جوابي: ١- … ٢- … ٣- …» وهصحّحلك بصدق من ذاكرتي."
    )
    return {"ok": True, "found": True, "date": ds, "topic": topic,
            "questions": [q["q"] for q in questions], "report_ar": report}


def _match_ratio(given: str, expected: str) -> float:
    g, e = _tokens(given), _tokens(expected)
    if not e:
        return 1.0 if not g else 0.0
    if not g:
        return 0.0
    inter = len(g & e)
    return inter / max(len(e), len(g))


def answer_test(answers: list[str], day: datetime.date | None = None) -> dict[str, Any]:
    """Score the owner's answers against the sealed key with token
    overlap — honest partial credit, never inflated."""
    state = _read_state()
    pending = state.get("pending_test") or {}
    qs = pending.get("questions") or []
    if not qs:
        return {"ok": False,
                "report_ar": "مفيش امتحان معلّق دلوقتي — قولي «اختبر نفسك» الأول وأنا أجهّز أسئلة النهارده."}
    rows: list[dict[str, Any]] = []
    total = 0.0
    for i, q in enumerate(qs):
        given = str(answers[i]) if i < len(answers) else ""
        ratio = _match_ratio(given, str(q.get("a") or ""))
        ok = ratio >= 0.5
        total += ratio
        rows.append({"q": q["q"], "given": given, "expected": q["a"],
                     "ratio": round(ratio, 2), "correct": ok})
    score = int(round(100 * total / max(1, len(qs))))
    ds = str(pending.get("date") or (day or datetime.date.today()).isoformat())
    days = state.setdefault("days", {})
    entry = days.get(ds) or {}
    entry.update({"score": score, "answered_at": time.time()})
    days[ds] = entry
    state.pop("pending_test", None)
    _write_state(state)
    verdict = ("🏆 ممتاز — الدرس اتثبّت!" if score >= 80 else
               "👍 كويس — راجع الإجابات اللي ناقصت وهنثبّتها." if score >= 50 else
               "📚 محتاج مراجعة — الإجابات الصح تحت، وذاكرتي هتثبّتها بمرور الوقت.")
    lines = [f"🧪 نتيجة الامتحان: {score}٪ — {verdict}"]
    for r in rows:
        mark = "✅" if r["correct"] else "❌"
        lines.append(f"{mark} {r['q']}")
        lines.append(f"   الجواب الصح: {r['expected']}")
    return {"ok": True, "score": score, "rows": rows,
            "report_ar": "\n".join(lines)}


def status() -> dict[str, Any]:
    state = _read_state()
    topic = topic_for()
    return {"ok": True, "today_topic_ar": topic["title_ar"],
            "to_learn_count": len(state.get("to_learn") or []),
            "pending_test": bool(state.get("pending_test")),
            "days_recorded": len(state.get("days") or {})}
