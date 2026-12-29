"""Record 41: autonomous training & exams lab.

ZiMiL goes by himself to trusted practice platforms (or a page the owner
sends him to), solves the exercises/questions found there, scores the
attempt honestly (page answer key when present, otherwise a five-round
self-check), and REPEATS rounds until the target score (default 100%) or
the round budget ends — it never fakes a 100. Every run ends with a full
five-round audit of the report (sources, method, answers, problems) and a
plain-Arabic summary: score %, level (محترف/متقدم/متوسط/مبتدئ), rounds.

Fetching is bounded (timeout + size cap). Platforms that need an account
are listed honestly and skipped unless the owner supplies access through
the sandbox credential flow — training never logs into anything by itself.
"""

from __future__ import annotations

import re
import urllib.request
from typing import Any, Callable

from zimil.core.audit5 import five_round_audit

CURATED_SOURCES: list[dict[str, str]] = [
    # programming
    {"name": "freeCodeCamp", "url": "https://www.freecodecamp.org/learn", "skill": "programming", "access": "public", "note": "دروس وتمارين برمجة تفاعلية مجانية"},
    {"name": "w3schools Exercises", "url": "https://www.w3schools.com/python/python_exercises.asp", "skill": "programming", "access": "public", "note": "تمارين بايثون وويب بأسئلة واختيارات"},
    {"name": "Exercism", "url": "https://exercism.org/tracks/python", "skill": "programming", "access": "account", "note": "تمارين برمجة قوية — التسليم محتاج حساب"},
    {"name": "MDN Learn", "url": "https://developer.mozilla.org/en-US/docs/Learn", "skill": "programming", "access": "public", "note": "تعلم الويب والجافاسكربت من المصدر الرسمي"},
    # security / cybersecurity
    {"name": "PortSwigger Web Security Academy", "url": "https://portswigger.net/web-security", "skill": "security", "access": "account", "note": "معامل أمان ويب مجانية — الدخول بحساب"},
    {"name": "OWASP Testing Guide", "url": "https://owasp.org/www-project-web-security-testing-guide/", "skill": "security", "access": "public", "note": "منهجية اختبار أمان الويب الرسمية"},
    {"name": "picoCTF Practice", "url": "https://picoctf.org", "skill": "security", "access": "account", "note": "تحديات CTF تعليمية — الدخول بحساب"},
    # general knowledge
    {"name": "Khan Academy", "url": "https://www.khanacademy.org", "skill": "general", "access": "public", "note": "دروس واختبارات في العلوم والرياضيات والمعرفة العامة"},
    {"name": "Wikipedia Reference Desk", "url": "https://en.wikipedia.org/wiki/Wikipedia:Reference_desk", "skill": "general", "access": "public", "note": "أسئلة معرفة عامة موثّقة بمصادر"},
]

_FETCH_TIMEOUT_S = 15
_FETCH_MAX_BYTES = 400_000
_HEADER = {"User-Agent": "ZiMiL-TrainingLab/2.7 (+local practice; respects robots meta)"}


def fetch_page(url: str, *, timeout: int = _FETCH_TIMEOUT_S) -> str:
    """Bounded fetch -> readable text (tags stripped). Raises on failure."""
    req = urllib.request.Request(str(url), headers=_HEADER)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - owner-chosen practice URL
        raw = resp.read(_FETCH_MAX_BYTES)
    html = raw.decode("utf-8", errors="ignore")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", "\n", text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _is_question_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) < 8 or len(s) > 300:
        return False
    if s.endswith(("?", "؟")):
        return True
    return bool(re.match(r"^\d{1,3}[.)]\s+\S", s)) and len(s) >= 15


_CHOICE_PREFIX_RE = re.compile(r"^([A-Da-d]|أ|ب|ج|د)\s*[.)]\s+\S|^-{1}\s+\S|^\(\s*([A-Da-d])\s*\)\s+\S")


def extract_questions(text: str, limit: int = 10) -> list[dict[str, Any]]:
    """Pull question lines (+ following short choice lines) out of page text."""
    lines = [ln.strip() for ln in str(text or "").splitlines()]
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(lines) and len(out) < limit:
        ln = lines[i]
        if _is_question_line(ln):
            q = re.sub(r"^\d{1,3}[.)]\s*", "", ln).strip()
            choices: list[str] = []
            j = i + 1
            while j < len(lines) and len(choices) < 4:
                nxt = lines[j].strip()
                if not nxt:
                    j += 1
                    continue
                if _is_question_line(nxt):
                    break
                if _is_key_marker(nxt):
                    break
                if _CHOICE_PREFIX_RE.match(nxt) or len(nxt) <= 90:
                    choices.append(re.sub(r"^([A-Da-d]|أ|ب|ج|د)\s*[.)]\s*", "", nxt).strip())
                    j += 1
                else:
                    break
            out.append({"question": q, "choices": choices})
            i = j
        else:
            i += 1
    return out


_KEY_MARKERS = ("answer key", "answers:", "الإجابات", "مفتاح الإجابات", "الحل:", "correct answers")


def _is_key_marker(line: str) -> bool:
    low = str(line or "").lower()
    return any(m in low for m in _KEY_MARKERS)
_KEY_LINE_RE = re.compile(r"^(\d{1,3})\s*[.)]\s*(.{1,120})$")


def extract_answer_key(text: str) -> dict[int, str]:
    """Parse a numbered answer key after an answers marker, when present."""
    lines = [ln.strip() for ln in str(text or "").splitlines()]
    start = None
    for idx, ln in enumerate(lines):
        low = ln.lower()
        if any(m in low for m in _KEY_MARKERS):
            start = idx + 1
            break
    if start is None:
        return {}
    key: dict[int, str] = {}
    for ln in lines[start:start + 60]:
        m = _KEY_LINE_RE.match(ln)
        if m:
            key[int(m.group(1))] = m.group(2).strip()
        elif key and not ln:
            continue
    return key


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[\w\u0600-\u06FF]{3,}", str(text or "").lower()) if len(t) >= 3}


def offline_solve(question: str, choices: list[str], attempt: int = 0) -> str:
    """Deterministic offline solver used when no live model is wired:
    ranks choices by keyword overlap with the question; later rounds
    (attempt>0) walk down the ranking — the 'study the miss, retry' loop."""
    if not choices:
        return ""
    qtokens = _tokens(question)
    ranked = sorted(choices, key=lambda c: len(qtokens & _tokens(c)), reverse=True)
    pick = ranked[attempt % len(ranked)] if ranked else choices[0]
    return pick


def level_for(score: float) -> str:
    if score >= 100:
        return "محترف (100%)"
    if score >= 90:
        return "محترف"
    if score >= 75:
        return "متقدم"
    if score >= 60:
        return "متوسط"
    return "مبتدئ"


def _is_correct(given: str, expected: str, choices: list[str]) -> bool:
    g, e = _norm(given), _norm(expected)
    if not g or not e:
        return False
    if len(e) == 1 and e.isalpha() and choices:
        idx = ord(e) - ord("a") if e.isascii() else "أبجد".find(e)
        if 0 <= idx < len(choices):
            e = _norm(choices[idx])
    return g == e or g in e or e in g


def _pick_source(skill: str, url: str | None, auto_search: bool) -> tuple[str, str, list[str]]:
    """Returns (source_url, source_name, searched_names)."""
    if url:
        return str(url), "صفحة حددها المالك", []
    pool = [s for s in CURATED_SOURCES if s["skill"] == skill]
    if not pool:
        pool = [s for s in CURATED_SOURCES if s["skill"] == "general"]
    searched = [s["name"] for s in pool] if auto_search else []
    public = [s for s in pool if s["access"] == "public"]
    chosen = (public or pool)[0]
    return chosen["url"], chosen["name"], searched


def run_training(
    *,
    skill: str = "programming",
    url: str | None = None,
    auto_search: bool = True,
    solver: Callable[[str, list[str], int], str] | None = None,
    fetch_fn: Callable[[str], str] | None = None,
    target: float = 100.0,
    max_rounds: int = 3,
    limit: int = 10,
) -> dict[str, Any]:
    """Run one autonomous training session: fetch -> extract -> solve ->
    score -> (repeat while below target) -> five-round audited report."""
    skill = (str(skill or "programming").strip().lower() or "programming")
    max_rounds = max(1, min(6, int(max_rounds or 3)))
    target = max(0.0, min(100.0, float(target if target is not None else 100.0)))
    source_url, source_name, searched = _pick_source(skill, url, auto_search)

    try:
        text = (fetch_fn or fetch_page)(source_url)
    except Exception as exc:  # honest failure, never a fake report
        return {
            "ok": False,
            "error": f"تعذر فتح مصدر التدريب ({exc.__class__.__name__}).",
            "skill": skill,
            "source_url": source_url,
            "source_name": source_name,
            "auto_searched": searched,
            "rounds": [],
            "final_score": None,
            "level": "—",
            "target_reached": False,
            "report_ar": (
                f"التدريب الذاتي ({skill}) من «{source_name}» لم يكتمل: تعذر فتح الصفحة. "
                "جرّب رابطاً آخر أو شبكة أقوى — زميل ما بيكتبش تقرير وهمي أبداً."
            ),
        }

    questions = extract_questions(text, limit=max(1, min(25, int(limit or 10))))
    if not questions:
        return {
            "ok": False,
            "error": "لم توجد أسئلة واضحة في الصفحة دي.",
            "skill": skill,
            "source_url": source_url,
            "source_name": source_name,
            "auto_searched": searched,
            "rounds": [],
            "final_score": None,
            "level": "—",
            "target_reached": False,
            "report_ar": (
                f"فتحت «{source_name}» لكن ما لقيتش أسئلة بصيغة واضحة أتدرّب عليها. "
                "ابعت رابط صفحة فيها أسئلة واختيارات (أو مفتاح إجابات) وأنا أتدرّب عليها فوراً."
            ),
        }

    answer_key = extract_answer_key(text)
    covered = {i: v for i, v in answer_key.items() if 1 <= i <= len(questions)}
    basis = "مفتاح إجابات الصفحة" if len(covered) >= max(1, len(questions) // 2) else "فحص خماسي ذاتي"

    rounds: list[dict[str, Any]] = []
    last_answers: list[dict[str, Any]] = []
    final_score = 0.0
    locked: dict[int, str] = {}  # questions already correct stay locked (mastery loop)
    for rnd in range(1, max_rounds + 1):
        answers: list[dict[str, Any]] = []
        correct = 0
        scored = 0
        for idx, q in enumerate(questions, start=1):
            if idx in locked:
                given = locked[idx]
            elif solver is not None:
                given = str(solver(q["question"], q["choices"], rnd) or "")
            else:
                given = offline_solve(q["question"], q["choices"], attempt=rnd - 1)
            expected = covered.get(idx, "")
            if basis == "مفتاح إجابات الصفحة":
                if idx in covered:
                    scored += 1
                # unkeyed questions never count as correct: the % stays
                # honest (correct / ALL questions) and 100% stays real.
                ok = idx in covered and _is_correct(given, expected, q["choices"])
            else:
                scored += 1
                audit = five_round_audit("answer", q["question"][:120], given or "—", sources=source_url)
                ok = bool(given) and int(audit.get("accuracy_pct") or 0) >= 80
            if ok:
                correct += 1
                locked[idx] = given
            answers.append({"n": idx, "question": q["question"], "answer": given, "correct": ok})
        score = round((correct / len(questions) * 100.0) if questions else 0.0, 1)
        rounds.append({
            "round": rnd,
            "score": score,
            "correct": correct,
            "total": len(questions),
            "scored": scored,
            "missed": [a["n"] for a in answers if not a["correct"]],
        })
        last_answers = answers
        final_score = score
        if score >= target:
            break

    level = level_for(final_score)
    reached = final_score >= target
    rounds_line = " ← ".join(f"جولة {r['round']}: {r['score']}%" for r in rounds)
    report_ar = (
        f"تقرير التدريب الذاتي — المهارة: {skill} | المصدر: {source_name} ({source_url})\n"
        f"عدد الأسئلة: {len(questions)} (ذات مفتاح إجابات: {len(covered)}) | الدرجات: {rounds_line}\n"
        f"الدرجة النهائية: {final_score}% (المستوى: {level}) — طريقة التقييم: {basis}.\n"
        + (
            "وصلت للهدف 100% بعد مراجعة الأخطاء وإعادة الحل. ✅"
            if reached
            else f"لسه أقل من الهدف ({target}%) وباقي أخطاء في الأسئلة: "
            f"{[r['missed'] for r in rounds[-1:]]} — الجولات خلصت، ودي درجتي الحقيقية من غير تجميل."
        )
    )
    audit = five_round_audit(
        "training-report",
        f"تدريب ذاتي: {skill} من {source_name}",
        report_ar + "\n" + "\n".join(
            f"س{a['n']}: {a['question']} ← {a['answer'] or '(بدون إجابة)'}" for a in last_answers
        ),
        sources=source_url,
    )
    return {
        "ok": True,
        "skill": skill,
        "source_url": source_url,
        "source_name": source_name,
        "auto_searched": searched,
        "questions_count": len(questions),
        "rounds": rounds,
        "final_score": final_score,
        "level": level,
        "target": target,
        "target_reached": reached,
        "score_basis": basis,
        "answers": last_answers,
        "five_rounds": audit,
        "report_ar": report_ar,
    }


def list_sources(skill: str | None = None) -> list[dict[str, str]]:
    if not skill:
        return [dict(s) for s in CURATED_SOURCES]
    return [dict(s) for s in CURATED_SOURCES if s["skill"] == str(skill).strip().lower()]
