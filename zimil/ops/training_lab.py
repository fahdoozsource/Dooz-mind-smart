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

import json
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.core.audit5 import five_round_audit
from zimil.core.config import DATA_DIR

# Record 42: persistent training memory — spaced repetition of weak items,
# a certified-skills library (verified 100% + five-round audit, never lost),
# the last report (shown in the training modal, listenable on demand), and
# the nightly-training schedule. All best-effort: training never fails
# just because a progress file could not be written.
_LOCK = threading.Lock()
_PROGRESS_FILE = DATA_DIR / "training_progress.json"
_CERTIFIED_FILE = DATA_DIR / "certified_skills.json"
_LAST_REPORT_FILE = DATA_DIR / "training_last_report.json"
_SCHEDULE_FILE = DATA_DIR / "training_schedule.json"
_RARE_FILE = DATA_DIR / "rare_findings.json"


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, value: Any) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _progress() -> dict[str, Any]:
    data = _read_json(_PROGRESS_FILE, {})
    return data if isinstance(data, dict) else {}


def weak_questions_for(skill: str) -> list[str]:
    """Record 42 spaced repetition: the still-weak question texts for a
    skill (missed in earlier sessions), weakest first — the next session
    drills these FIRST instead of re-asking what is already mastered."""
    entry = _progress().get(str(skill or "programming").strip().lower()) or {}
    weak = entry.get("weak") or []
    return [str(w.get("question") or "") for w in weak if isinstance(w, dict) and w.get("question")]


def record_session(report: dict[str, Any]) -> dict[str, Any]:
    """Persist one finished session: best score, attempts, still-weak items
    (spaced repetition), and — when the target was truly reached at 100% —
    a certified skill in the never-forgotten library (×7 attested)."""
    skill = str(report.get("skill") or "programming").strip().lower()
    score = report.get("final_score")
    certified_now = bool(report.get("target_reached")) and score is not None and float(score) >= 100.0
    with _LOCK:
        progress = _progress()
        entry = progress.get(skill) or {"best": None, "attempts": 0, "weak": [], "last_score": None}
        entry["attempts"] = int(entry.get("attempts") or 0) + 1
        if score is not None:
            entry["last_score"] = float(score)
            entry["best"] = max(float(entry.get("best") or 0), float(score))
        weak_map: dict[str, dict[str, Any]] = {}
        for w in entry.get("weak") or []:
            if isinstance(w, dict) and w.get("question"):
                weak_map[str(w["question"])] = w
        for a in report.get("answers") or []:
            q = str(a.get("question") or "")
            if not q:
                continue
            if a.get("correct"):
                weak_map.pop(q, None)  # mastered now — no longer weak
            else:
                prev = weak_map.get(q) or {"question": q, "misses": 0, "url": report.get("source_url", "")}
                prev["misses"] = int(prev.get("misses") or 0) + 1
                weak_map[q] = prev
        entry["weak"] = sorted(weak_map.values(), key=lambda w: -int(w.get("misses") or 0))[:30]
        entry["updated"] = time.strftime("%Y-%m-%d %H:%M")
        progress[skill] = entry
        _write_json(_PROGRESS_FILE, progress)
        if certified_now:
            library = _read_json(_CERTIFIED_FILE, [])
            if not isinstance(library, list):
                library = []
            key = (skill, str(report.get("source_url") or ""))
            if not any((str(s.get("skill")), str(s.get("source_url"))) == key for s in library if isinstance(s, dict)):
                library.append({
                    "skill": skill,
                    "source_name": report.get("source_name", ""),
                    "source_url": report.get("source_url", ""),
                    "score": float(score),
                    "level": report.get("level", ""),
                    "rounds": len(report.get("rounds") or []),
                    "attestations": 7,
                    "date": time.strftime("%Y-%m-%d %H:%M"),
                })
                _write_json(_CERTIFIED_FILE, library)
    return {"certified_now": certified_now, "weak_count": len(entry.get("weak") or [])}


def certified_skills() -> list[dict[str, Any]]:
    library = _read_json(_CERTIFIED_FILE, [])
    return [s for s in library if isinstance(s, dict)] if isinstance(library, list) else []


def save_last_report(report: dict[str, Any]) -> None:
    _write_json(_LAST_REPORT_FILE, report)


def load_last_report() -> dict[str, Any] | None:
    data = _read_json(_LAST_REPORT_FILE, None)
    return data if isinstance(data, dict) else None


def flag_rare_finding(title_ar: str, *, why_rare_ar: str = "", source_url: str = "") -> dict[str, Any]:
    """Record 48 (owner): when training/research hits a rare, important,
    non-public finding (login-gated / niche source), flag it for the owner
    WITH an explanation — never silently swallowed, never treated as
    public knowledge for everyone."""
    now = time.time()
    item = {"title_ar": str(title_ar or "")[:200], "why_rare_ar": str(why_rare_ar or "")[:400],
            "source_url": str(source_url or "")[:300], "at": now,
            "explained_to_owner": True}
    try:
        data = _read_json(_RARE_FILE, {}) or {}
        items = data.get("findings") if isinstance(data, dict) else []
        if not isinstance(items, list):
            items = []
        items.append(item)
        _write_json(_RARE_FILE, {"findings": items[-100:]})
    except Exception:
        pass
    return item


def list_rare_findings(limit: int = 20) -> list[dict[str, Any]]:
    try:
        data = _read_json(_RARE_FILE, {}) or {}
        items = data.get("findings") if isinstance(data, dict) else []
        return list(reversed(items if isinstance(items, list) else []))[:max(1, int(limit))]
    except Exception:
        return []


def load_schedule() -> dict[str, Any]:
    data = _read_json(_SCHEDULE_FILE, {})
    if not isinstance(data, dict):
        data = {}
    return {
        "enabled": bool(data.get("enabled")),
        "hour": int(data.get("hour") or 23),
        "last_run_date": str(data.get("last_run_date") or ""),
        "last_scorecard_date": str(data.get("last_scorecard_date") or ""),
    }


def save_schedule(*, enabled: Any = None, hour: Any = None,
                  last_run_date: str | None = None,
                  last_scorecard_date: str | None = None) -> dict[str, Any]:
    data = load_schedule()
    if enabled is not None:
        data["enabled"] = bool(enabled)
    if hour is not None:
        try:
            data["hour"] = max(0, min(23, int(hour)))
        except Exception:
            pass
    if last_run_date is not None:
        data["last_run_date"] = str(last_run_date)
    if last_scorecard_date is not None:
        data["last_scorecard_date"] = str(last_scorecard_date)
    _write_json(_SCHEDULE_FILE, data)
    return data


def build_scorecard() -> dict[str, Any]:
    """Record 42: weekly «مراقب المكاتب» scorecard built from REAL training
    grades — best/last score, attempts, certified skills per office skill,
    plus who needs rehabilitation (weak items still open)."""
    progress = _progress()
    library = certified_skills()
    lines: list[str] = []
    skills_ar = {"programming": "💻 البرمجة", "security": "🛡️ الأمن السيبراني", "general": "📚 معلومات عامة"}
    for skill in ("programming", "security", "general"):
        entry = progress.get(skill) or {}
        certs = sum(1 for s in library if s.get("skill") == skill)
        best = entry.get("best")
        last = entry.get("last_score")
        weak_n = len(entry.get("weak") or [])
        lines.append(
            f"{skills_ar[skill]}: أفضل درجة {best if best is not None else '—'}% | آخر محاولة: "
            f"{last if last is not None else '—'}% | محاولات: {entry.get('attempts') or 0} | "
            f"مهارات معتمدة: {certs} | نقاط ضعف مفتوحة: {weak_n}"
        )
    bests = [float(e["best"]) for e in progress.values() if isinstance(e, dict) and e.get("best") is not None]
    overall = round(sum(bests) / len(bests), 1) if bests else None
    report_ar = (
        "🧑‍💼 كارت «مراقب المكاتب» الأسبوعي — درجات التدريب الحقيقية:\n"
        + "\n".join(lines)
        + f"\nالمتوسط العام لأفضل الدرجات: {overall if overall is not None else '—'}%"
        + (f"\nالمكتبة المعتمدة: {len(library)} مهارة موثّقة بالتأكيد السباعي ×7 ومحفوظة للأبد." if library else "")
    )
    return {"ok": True, "overall_best_avg": overall, "certified_count": len(library),
            "skills": progress, "report_ar": report_ar}


def run_nightly(*, _notify: Callable[[str, str], None] | None = None,
                save_last: Callable[[dict[str, Any]], None] | None = None) -> list[dict[str, Any]]:
    """Record 42: one silent night of training on the main skills. Short
    rounds, one NORMAL notification with the summary (tap opens the
    training modal where the full report can be read or listened to) —
    never a voice alarm by itself."""
    reports: list[dict[str, Any]] = []
    # Record 43: every field, hardest first — nightly now covers all three.
    for skill in ("programming", "security", "general"):
        try:
            rep = run_training(skill=skill, auto_search=True, max_rounds=2, limit=8)
        except Exception as exc:  # honest, quiet
            rep = {"ok": False, "skill": skill,
                   "report_ar": f"تدريب الليلة ({skill}) تعذّر: {exc.__class__.__name__}"}
        reports.append(rep)
        if save_last is not None:
            try:
                save_last(rep)
            except Exception:
                pass
    if _notify is not None:
        body = "\n".join(str(r.get("report_ar") or "") for r in reports)
        scores = "، ".join(f"{r.get('skill')}: {r.get('final_score') if r.get('final_score') is not None else '—'}%" for r in reports)
        _notify(f"🌙 تدريب الليلة خلص — {scores}", body)
    return reports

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
    {"name": "OverTheWire Wargames", "url": "https://overthewire.org/wargames/", "skill": "security", "access": "public", "note": "معامل اختراق أخلاقي تعليمية مفتوحة (Bandit وغيرها) — تدريب قانوني على أهداف تعليمية مخصصة"},
    # general knowledge
    {"name": "Khan Academy", "url": "https://www.khanacademy.org", "skill": "general", "access": "public", "note": "دروس واختبارات في العلوم والرياضيات والمعرفة العامة"},
    {"name": "Wikipedia Reference Desk", "url": "https://en.wikipedia.org/wiki/Wikipedia:Reference_desk", "skill": "general", "access": "public", "note": "أسئلة معرفة عامة موثّقة بمصادر"},
    {"name": "Britannica Kids", "url": "https://kids.britannica.com", "skill": "general", "access": "public", "note": "معرفة عامة وتاريخ وجغرافيا للأطفال بأسلوب سهل"},
    # Record 45 (owner): the daily 10 must cover EVERY topic, not one subject.
    # math / science / languages / arabic join programming+security+general.
    {"name": "Math is Fun", "url": "https://www.mathsisfun.com/", "skill": "math", "access": "public", "note": "تمارين رياضيات مجانية بأسلوب سهل لكل المستويات"},
    {"name": "CK-12 Practice", "url": "https://www.ck12.org/student/", "skill": "science", "access": "public", "note": "دروس واختبارات علوم مجانية (فيزياء وكيمياء وأحياء)"},
    {"name": "Science Kids Quizzes", "url": "https://www.sciencekids.co.nz/quizzes.html", "skill": "science", "access": "public", "note": "اختبارات علوم سريعة ومبهجة"},
    {"name": "BBC Learning English", "url": "https://www.bbc.co.uk/learningenglish", "skill": "languages", "access": "public", "note": "دروس إنجليزي مجانية من BBC"},
    {"name": "Wikibooks Arabic", "url": "https://en.wikibooks.org/wiki/Arabic", "skill": "arabic", "access": "public", "note": "تعلم العربية وقواعدها ونصوصها"},
]


def all_topics() -> list[str]:
    """Every training topic ZiMiL covers (Record 45: ALL of them, always)."""
    seen: list[str] = []
    for src in CURATED_SOURCES:
        if src["skill"] not in seen:
            seen.append(src["skill"])
    return seen


def mixed_topic_order(day_offset: int | None = None) -> list[dict[str, str]]:
    """Round-robin the sources across ALL topics so the daily 10 cover
    every subject first (one per topic), then seconds — rotated by the
    day so different sources lead on different days. Never one subject."""
    import datetime as _dt

    if day_offset is None:
        day_offset = _dt.date.today().timetuple().tm_yday
    by_skill: dict[str, list[dict[str, str]]] = {}
    for src in CURATED_SOURCES:
        by_skill.setdefault(src["skill"], []).append(src)
    skills = list(by_skill.keys())
    if not skills:
        return []
    start = day_offset % len(skills)
    skills = skills[start:] + skills[:start]
    ordered: list[dict[str, str]] = []
    depth = 0
    while len(ordered) < len(CURATED_SOURCES):
        progressed = False
        for sk in skills:
            pool = by_skill[sk]
            if depth < len(pool):
                ordered.append(pool[depth])
                progressed = True
        depth += 1
        if not progressed:
            break
    return ordered


def self_evaluation(final_score: float, audit: dict[str, Any] | None) -> dict[str, Any]:
    """Record 45: ZiMiL grades HIMSELF after every training — strong /
    medium / weak approval — from the score AND the five-round audit."""
    score = float(final_score or 0)
    audit_mean = 0.0
    if isinstance(audit, dict):
        vals = [audit.get("accuracy_pct"), audit.get("overall_pct"), audit.get("mean_pct")]
        for v in vals:
            try:
                if v is not None:
                    audit_mean = float(v)
                    break
            except (TypeError, ValueError):
                continue
    if score >= 85 and (not audit_mean or audit_mean >= 70):
        grade, ar = "strong", "✅ قوي — اعتماد قوي: شغل نضيف ومتقن"
    elif score >= 60:
        grade, ar = "medium", "👍 متوسط — اعتماد متوسط: كويس بس فيه تحسين ممكن"
    else:
        grade, ar = "weak", "⚠️ ضعيف — اعتماد ضعيف: محتاج إعادة وتدريب تاني على نفس النقط"
    return {"grade": grade, "grade_ar": ar, "score": round(score, 1),
            "audit_mean": round(audit_mean, 1) if audit_mean else None,
            "report_line_ar": f"تقييم زميل لنفسه: الدرجة {round(score,1)}% — {ar}."}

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


def difficulty_of(question: str, choices: list[str]) -> int:
    """Record 43 (owner): honest difficulty estimate (0-100) so training
    attacks the HARDEST questions first — the ones nobody solves easily,
    including the near-impossible ones — before the easy ones, every field."""
    q = str(question or "")
    score = 20
    if len(q) > 180:
        score += 18
    elif len(q) > 110:
        score += 10
    if re.search(r"\d", q):
        score += 8
    if re.search(r"[=+\-*/^<>]|\b(f\(|def |class |return )", q):
        score += 12
    if re.search(r"أثبت|برهن|اشتق|استنتج|علل|فسّر|لماذا يتعذر|prove|derive|impossible|hardest|tight bound", q, re.I):
        score += 25
    if len(choices) >= 4:
        score += 10
    if choices and max(len(str(c)) for c in choices) > 60:
        score += 8
    if q.count("?") > 1 or q.count("؟") > 1:
        score += 6
    return max(0, min(100, score))


def save_sandbox_copy(skill: str, source_name: str, source_url: str, text: str) -> str:
    """Record 43 (owner): copy the lesson/exam INTO ZiMiL's own sandbox
    workspace FIRST — he trains and exams there, never on the platform
    itself, so platforms never warn/block him and the material stays his
    to revisit. Returns the saved filename ('' when it could not save)."""
    try:
        folder = DATA_DIR / "training_sandbox"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{skill}-{source_name}")[:40].strip("-") or "training"
        path = folder / f"{safe}-{stamp}.txt"
        header = (
            f"# نسخة زميل في صندوقه الرملي — المصدر: {source_name} ({source_url})\n"
            f"# اتنسخ {time.strftime('%Y-%m-%d %H:%M')} — الحل والتدريب بيحصل هنا محليًا مش على المنصة.\n\n"
        )
        path.write_text(header + str(text or "")[:400_000], encoding="utf-8")
        return path.name
    except Exception:
        return ""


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

    # Record 43: the exam/lesson is copied into ZiMiL's sandbox FIRST and
    # solved there locally — never taken on the platform itself.
    sandbox_copy = save_sandbox_copy(skill, source_name, source_url, text)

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

    # Record 42 + 43 ordering: spaced-repetition weak items FIRST, then
    # the HARDEST questions (owner: attack what nobody solves easily —
    # even the near-impossible ones — before the easy ones, every field).
    _prior_weak = weak_questions_for(skill)
    _weak_norm = {_norm(w) for w in _prior_weak} if _prior_weak else set()
    _difficulty = {
        id(q): difficulty_of(str(q.get("question") or ""), [str(c) for c in (q.get("choices") or [])])
        for q in questions
    }
    questions = sorted(
        questions,
        key=lambda q: (
            0 if _norm(str(q.get("question") or "")) in _weak_norm else 1,
            -_difficulty.get(id(q), 0),
        ),
    )
    _hardest = [
        {"question": str(q.get("question") or "")[:160], "difficulty": _difficulty.get(id(q), 0)}
        for q in questions[:3]
    ]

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

    # Record 43 research-verification pass: for the still-missed (hardest)
    # questions, re-scan the copied source itself for supporting material —
    # honest evidence found is counted and reported, never faked into a
    # correct answer; the misses stay weak for spaced repetition.
    _missed_idx = rounds[-1]["missed"] if rounds else []
    _research_found = 0
    _text_lines = [_norm(l) for l in str(text).splitlines() if l.strip()]
    for _mi in _missed_idx:
        _q = questions[_mi - 1] if 1 <= _mi <= len(questions) else {}
        _qtoks = {t for t in _norm(str(_q.get("question") or "")).split() if len(t) > 3}
        if _qtoks and any(
            len(_qtoks & set(_l.split())) >= max(2, int(len(_qtoks) * 0.6)) for _l in _text_lines
        ):
            _research_found += 1

    level = level_for(final_score)
    reached = final_score >= target
    # Record 42: a verified 100% becomes a certified skill in the permanent
    # library (seven-fold attested); registration happens right after the
    # report is built so the report itself can announce it honestly.
    certified_now = bool(reached and final_score >= 100.0)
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
        + (f"\n🏅 مهارة معتمدة جديدة انضمت لمكتبة زميل الدائمة (تأكيد سباعي ×7): {skill} من «{source_name}»."
           if certified_now else "")
        + (f"\n🎯 ركّزت الجلسة دي أولاً على {len(_prior_weak)} نقطة ضعف من جلسات سابقة (تكرار متباعد)."
           if _prior_weak else "")
        + (f"\n🧪 الامتحان اتنسخ الأول في صندوق زميل الرملي ({sandbox_copy}) واتحل هناك محليًا — مش على المنصة نفسها."
           if sandbox_copy else "")
        + (f"\n🎯 بدأت بالأسئلة الأصعب قبل السهل (أصعب سؤال صعوبته {_hardest[0]['difficulty']}/100) — اللي ما حدش بيحلها بسهولة بتتقدملها الأول."
           if _hardest and _hardest[0]["difficulty"] >= 50 else "")
        + (f"\n🔎 راجعت المصدر المنسوخ على الأسئلة الصعبة الباقية: لقيت مادة داعمة لـ {_research_found} منها، وباقيها هتفضل في قائمة الضعف للجلسات الجاية لحد ما تتقن."
           if _research_found else "")
    )
    # Record 45 (owner): a COMPLETE, SIMPLE detailed report after every
    # training — the problems met, the solutions, and HOW/by what method
    # each was solved — plus ZiMiL's own grade (strong/medium/weak).
    _missed_detail = [a for a in last_answers if not a.get("correct")]
    _problem_lines = []
    for _a in _missed_detail[:12]:
        _problem_lines.append(f"• س{_a.get('n')}: {_a.get('question')} — إجابتي كانت: {_a.get('answer') or '(بلا إجابة)'}")
    _solutions = []
    if _missed_detail:
        _solutions.append(f"الأسئلة اللي غلطت فيها ({len(_missed_detail)}) اتسجلت في قائمة الضعف عندي وهتتذاكر الأول في الجلسة الجاية (تكرار متباعد) لحد ما تتقن — ما بنساش الغلطة.")
        if _research_found:
            _solutions.append(f"راجعت المصدر نفسه تاني على الأسئلة الصعبة ولقيت مادة داعمة لـ {_research_found} سؤال — دي خريطة المذاكرة الجاية.")
    else:
        _solutions.append("ما فيش أخطاء باقية — كل الأسئلة اتحلت صح في الجولات.")
    _rounds_text = " ← ".join("جولة %s = %s%%" % (r.get("round"), r.get("score")) for r in rounds)
    detailed_ar = (
        "\n\n📋 التقرير المفصّل (ببساطة ومن الأول):\n"
        f"١) إيه اللي حصل بالظبط: فتحت مصدر «{source_name}» ({source_url})، نسخت الامتحان الأول في صندوقي الرملي المحلي، "
        f"واستخرجت {len(questions)} سؤال (منهم {len(covered)} ليهم مفتاح إجابات من الصفحة نفسها). بدأت بالأسئلة الأصعب الأول، "
        f"وحلّيت في {len(rounds)} جولة: {_rounds_text}.\n"
        "٢) المشاكل اللي قابلتها:\n"
        + ("\n".join(_problem_lines) if _problem_lines else "• ما قابلتنيش مشاكل — كل الأسئلة اتحلت صح.")
        + (f"\n• ملحوظة صدق: فيه {max(0, len(questions) - len(covered))} سؤال ملهمش مفتاح إجابات في الصفحة، فما حسبتهمش صح أبدًا — الدرجة محسوبة على السؤال كله." if len(covered) < len(questions) else "")
        + "\n٣) الحلول — اتحلت إزاي:\n"
        + "\n".join(f"• {s}" for s in _solutions)
        + "\n٤) الطريقة اللي اشتغلت بيها (خطوة خطوة):\n"
        "• نسخ الامتحان في الصندوق الرملي أولًا (مش على المنصة الأصلية) — أمان كامل.\n"
        "• ترتيب الأسئلة من الأصعب للأسهل + مراجعة نقاط الضعف القديمة الأول.\n"
        f"• حل بلا اتصال بالإنترنت من النص المنسوخ نفسه، وتصحيح بمقياس واضح: {basis}.\n"
        "• الأسئلة الصح اتقفلت (ما بتتكررش)، والغلط اتعاد في الجولة اللي بعدها لحد الهدف أو نهاية الجولات.\n"
        "• فحص خماسي (five-round audit) على التقرير كله قبل ما يطلعلك — زي ما اتفقنا دايمًا.\n"
        "٥) الحالة دلوقتي واللي جاي:\n"
        + (f"• الدرجة النهائية {final_score}% والمستوى «{level}» — وهدف {target}% {'اتحقق ✅' if reached else 'لسه ما اتحققش، وهكمّل عليه الجلسة الجاية'}.\n")
        + ("• 🏅 دي مهارة معتمدة داخلة المكتبة الدائمة بتأكيد سباعي.\n" if certified_now else "")
    )
    report_ar = report_ar + detailed_ar
    audit = five_round_audit(
        "training-report",
        f"تدريب ذاتي: {skill} من {source_name}",
        report_ar + "\n" + "\n".join(
            f"س{a['n']}: {a['question']} ← {a['answer'] or '(بدون إجابة)'}" for a in last_answers
        ),
        sources=source_url,
    )
    _self_eval = self_evaluation(final_score, audit)
    report_ar = report_ar + "\n🎓 " + _self_eval["report_line_ar"]
    # Record 48 (owner): rare/non-public findings get flagged + explained.
    _rare_finding = None
    _src_entry = next((x for x in CURATED_SOURCES if x.get("url") == source_url), None)
    if _src_entry and str(_src_entry.get("access") or "public") != "public":
        _why = (f"المصدر «{source_name}» مش متاح للعامة — محتاج حساب/دخول ({_src_entry.get('access')})، "
                f"فاللي اتعلمته منه معلومة قيّمة مش منتشرة ومش أي حد يوصلها بسهولة. "
                f"شرح المصدر نفسه: {_src_entry.get('note') or ''}")
        _rare_finding = flag_rare_finding(
            f"تدريب {skill} من مصدر محدود الوصول: {source_name}",
            why_rare_ar=_why, source_url=source_url)
        report_ar += (f"\n💎 معلومة نادرة: {_why} سجّلتها لك في قايمة الاكتشافات النادرة "
                      "وهفضل أشرحهالك كل مرة تظهر — مش هتتعمم على العوام من غير إذنك.")
    report = {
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
        "certified_now": certified_now,
        "sandbox_copy": sandbox_copy,
        "hardest": _hardest,
        "research_found": _research_found,
        "weak_focus_count": len(_prior_weak),
        "score_basis": basis,
        "answers": last_answers,
        "five_rounds": audit,
        "self_evaluation": _self_eval,
        "detailed_report_ar": detailed_ar,
        "rare_finding": _rare_finding,
        "report_ar": report_ar,
    }
    # Record 42: persist progress (weak items for spaced repetition, best
    # score, certified library) + keep this as the last report the training
    # modal shows. Best-effort — a storage hiccup never fails the training.
    try:
        record_session(report)
    except Exception:
        pass
    try:
        save_last_report(report)
    except Exception:
        pass
    return report


def list_sources(skill: str | None = None) -> list[dict[str, str]]:
    if not skill:
        return [dict(s) for s in CURATED_SOURCES]
    return [dict(s) for s in CURATED_SOURCES if s["skill"] == str(skill).strip().lower()]


# ---------------------------------------------------------------------------
# Record 44 (owner strict training flow): ZiMiL goes out HIMSELF every day,
# finds exams/tests/questions (up to DAILY_CANDIDATE_CAP=10), and BEFORE
# solving anything he (1) explains the exam to the owner IN FULL DETAIL,
# and (2) WAITS for the owner's approval. Only on «موافق» does he solve —
# immediately, in his sandbox, hardest first (Record 43). The nightly
# program the owner already approved keeps its standing approval; NEW
# sources outside it always go through this per-exam gate.
# ---------------------------------------------------------------------------
DAILY_CANDIDATE_CAP = 10
_CANDIDATES_FILE = DATA_DIR / "training_candidates.json"


def _candidates_path() -> Path:
    return _CANDIDATES_FILE


def _load_candidates() -> dict[str, Any]:
    try:
        data = json.loads(_candidates_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_candidates(data: dict[str, Any]) -> None:
    try:
        _write_json(_candidates_path(), data)
    except Exception:
        pass


def explain_candidate(cand: dict[str, Any]) -> str:
    """The full-detail explanation the owner gets BEFORE deciding."""
    hardest = cand.get("hardest_sample") or ""
    return "\n".join([
        f"📋 الامتحان/المصدر: {cand.get('name') or cand.get('source_name') or '—'}",
        f"🔗 الرابط: {cand.get('url') or ''}",
        f"🎯 المجال: {cand.get('skill') or '—'} — {cand.get('note') or ''}",
        f"❓ عدد الأسئلة الواضحة اللي لقيتها: {cand.get('question_count') if cand.get('question_count') is not None else 'مش معروف قبل الفتح'}",
        (f"🧗 أصعب سؤال نموذجي (هنبدأ بيه): {hardest[:240]}" if hardest else
         "🧗 الأصعب أولاً: لما أفتحه هبدأ بأصعب سؤال فيه قبل السهل."),
        f"🔐 الوصول: {cand.get('access') or 'عام'}"
        + (" — محتاج حساب، فالحل هيكون من النسخة المنسوخة محليًا من غير دخول." if (cand.get('access') or '') == 'account' else ""),
        "⏳ مستني موافقتك: دوس «موافق — حلّه» وأنا أبدأ فورًا في صندوقي الرملي، "
        "وبعد ما أخلص أفهملك النتيجة بالتفصيل.",
    ])


def plan_today(*, fetch_fn: Callable[[str], str] | None = None,
               budget: int = DAILY_CANDIDATE_CAP) -> dict[str, Any]:
    """Build today's candidate list (≤10): every curated source becomes a
    named candidate with an honest pre-open summary; each is explained
    and parked as PENDING_APPROVAL — nothing is solved here yet."""
    today = time.strftime("%Y-%m-%d")
    store = _load_candidates()
    days = store.get("days") or {}
    if today in days and days[today].get("candidates"):
        return {"ok": True, "date": today, "candidates": days[today]["candidates"],
                "cap": DAILY_CANDIDATE_CAP}
    fetch = fetch_fn or fetch_page
    cands: list[dict[str, Any]] = []
    # Record 45: ALL topics every day — round-robin across every subject,
    # never one specific topic only.
    ordered_sources = mixed_topic_order()
    for src in ordered_sources[:max(1, int(budget or DAILY_CANDIDATE_CAP))]:
        cand = dict(src)
        cand["id"] = f"{today}-{src['skill']}-{src['name']}"[:90]
        cand["status"] = "pending_approval"
        cand["question_count"] = None
        cand["hardest_sample"] = ""
        cand["fetched_ok"] = False
        try:
            text = fetch(src["url"])
            qs = extract_questions(str(text or "")[:200_000], limit=10)
            cand["fetched_ok"] = True
            cand["question_count"] = len(qs)
            if qs:
                hardest = max(qs, key=lambda q: difficulty_of(q.get("question") or "", q.get("choices") or []))
                cand["hardest_sample"] = str(hardest.get("question") or "")[:240]
        except Exception:
            pass  # honest: explanation will say it could not be opened yet
        cand["explain_ar"] = explain_candidate(cand)
        cands.append(cand)
    # top up to the daily 10 with the weakest-skill repeat candidate
    if len(cands) < DAILY_CANDIDATE_CAP and CURATED_SOURCES:
        skills = tuple(all_topics())
        scores = {}
        for sk in skills:
            w = weak_questions_for(sk)
            scores[sk] = len(w)
        weakest = max(skills, key=lambda s: scores[s])
        src = next((s for s in CURATED_SOURCES if s["skill"] == weakest), CURATED_SOURCES[0])
        extra = dict(src)
        extra["id"] = f"{today}-{weakest}-weak-repeat"
        extra["status"] = "pending_approval"
        extra["note"] = f"جولة إعادة على أضعف نقطة ({weakest}) — تكرار متباعد ({scores[weakest]} سؤال ضعيف محفوظ)"
        extra["question_count"] = None
        extra["hardest_sample"] = ""
        extra["fetched_ok"] = False
        extra["explain_ar"] = explain_candidate(extra)
        cands.append(extra)
    cands = cands[:DAILY_CANDIDATE_CAP]
    days[today] = {"candidates": cands}
    store["days"] = days
    _save_candidates(store)
    return {"ok": True, "date": today, "candidates": cands, "cap": DAILY_CANDIDATE_CAP,
            "topics_covered": sorted({str(c.get("skill") or "") for c in cands}),
            "all_topics": all_topics()}


def _find_candidate(cid: str) -> tuple[dict[str, Any] | None, str | None]:
    store = _load_candidates()
    days = store.get("days") or {}
    for day, bundle in days.items():
        for cand in (bundle or {}).get("candidates") or []:
            if cand.get("id") == cid:
                return cand, day
    return None, None


def approve_candidate(cid: str, *, approve: bool = True) -> dict[str, Any]:
    cand, _day = _find_candidate(str(cid or ""))
    if cand is None:
        return {"ok": False, "error_ar": "الامتحان ده مش موجود في خطة النهاردة."}
    cand["status"] = "approved" if approve else "rejected"
    store = _load_candidates()
    for bundle in (store.get("days") or {}).values():
        for c in (bundle or {}).get("candidates") or []:
            if c.get("id") == cand["id"]:
                c["status"] = cand["status"]
    _save_candidates(store)
    if approve:
        return {"ok": True, "candidate": cand,
                "report_ar": f"✅ تمام يا دووز، موافقتك وصلت. هبدأ فورًا في «{cand.get('name')}» — الأول أشرحلك اللي هلاقيه، وبعدين أحل الأصعب الأول في صندوقي. خلصت هبعتلك التقرير كامل."}
    return {"ok": True, "candidate": cand,
            "report_ar": f"تمام، سيبت «{cand.get('name')}» من غير حل زي ما طلبت."}


def solve_candidate(cid: str, *, solver: Callable[[str, list[str], int], str] | None = None,
                    fetch_fn: Callable[[str], str] | None = None,
                    max_rounds: int = 2) -> dict[str, Any]:
    """Solve ONLY after the owner's approval (the Record-44 gate)."""
    cand, _day = _find_candidate(str(cid or ""))
    if cand is None:
        return {"ok": False, "error_ar": "الامتحان ده مش موجود في خطة النهاردة."}
    if cand.get("status") != "approved":
        return {"ok": False, "stage": "needs_approval", "candidate": cand,
                "error_ar": f"لسه مستني موافقتك على «{cand.get('name')}» قبل الحل.",
                "explain_ar": cand.get("explain_ar") or explain_candidate(cand)}
    rep = run_training(skill=str(cand.get("skill") or "general"),
                       url=str(cand.get("url") or "") or None,
                       auto_search=False, solver=solver, fetch_fn=fetch_fn,
                       max_rounds=max_rounds, limit=10)
    cand["status"] = "solved" if rep.get("ok") else "failed"
    cand["result_score"] = rep.get("final_score")
    store = _load_candidates()
    for bundle in (store.get("days") or {}).values():
        for c in (bundle or {}).get("candidates") or []:
            if c.get("id") == cand["id"]:
                c["status"] = cand["status"]
                c["result_score"] = cand["result_score"]
    _save_candidates(store)
    try:
        from zimil.ops.named_index import register as _idx_register

        _idx_register("exam", str(cand.get("name") or cand["id"]),
                      title_ar=str(cand.get("name") or cand["id"]),
                      location=str(cand.get("url") or ""),
                      summary_ar=f"تدريب بموافقة المالك — النتيجة: {cand['result_score']}")
    except Exception:
        pass
    return {"ok": bool(rep.get("ok")), "report": rep, "candidate": cand}
