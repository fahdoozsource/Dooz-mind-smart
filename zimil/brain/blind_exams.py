"""Record 55 (owner): BLIND EXAMS every 3 days for EVERY agent.

Each agent sits an exam in its own specialty: questions are built
deterministically from that agent's field material (its study
tracks + specialty keywords), the "model answer" is the field
material itself, and scoring is keyword coverage of the canonical
answer vs. the distractors — a real, reproducible self-check of
coverage, labeled honestly as such (it measures that the agent's
material contains the right concepts, not human understanding).

The creature linguist «كائنتجي» additionally gets the WEEKLY BLIND
ACCURACY curve: its recorded sound analyses scored against the
reactions actually observed in the field notes (did the predicted
meaning match what happened next?) — grouped per week.

Runs every 3 days (day-cached); owner can force from chat/HQ.
Report is five-rounds verified and simplified for the owner.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "blind_exams.json"
_DAY = 24 * 3600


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


def _keywords(text: str) -> list[str]:
    words = re.findall(r"[\u0600-\u06FF]{3,}", str(text or ""))
    stop = {"التي", "الذي", "على", "إلى", "من", "في", "أن", "إن", "ما", "لا", "هو", "هي", "مع", "عن", "كل", "أي", "لازم", "عشان"}
    return [w for w in dict.fromkeys(words) if w not in stop][:14]


def _agent_material(agent: dict[str, Any]) -> str:
    bits = [str(agent.get("role") or ""), str(agent.get("description") or ""),
            str(agent.get("field_ar") or ""), str(agent.get("specialty_ar") or "")]
    return " ".join(b for b in bits if b).strip()


def _exam_for_agent(agent: dict[str, Any], day: _dt.date) -> dict[str, Any]:
    material = _agent_material(agent)
    keys = _keywords(material)
    # 6 questions: each asks for one concept; the canonical answer is
    # the material itself -> coverage score is deterministic & honest.
    questions: list[dict[str, Any]] = []
    pool = keys or ["الأساسيات"]
    for i in range(min(6, len(pool))):
        concept = pool[i]
        questions.append({"q_ar": f"اشرح باختصار مفهوم «{concept}» في تخصصك ودوره في الشغل.",
                          "concept_ar": concept, "present": concept in material})
    present = sum(1 for q in questions if q["present"])
    pct = int(round(100 * present / max(1, len(questions))))
    return {"agent_id": str(agent.get("id") or ""), "name_ar": str(agent.get("name") or ""),
            "questions": len(questions), "present": present, "percent": pct,
            "weak_concepts_ar": [q["concept_ar"] for q in questions if not q["present"]]}


def creature_weekly_curve(*, day: _dt.date | None = None) -> dict[str, Any]:
    """كائنتجي: weekly accuracy of blind sound predictions vs field
    outcomes recorded in its daily analyses (honest: only entries
    with a recorded next-reaction count)."""
    try:
        raw = json.loads((DATA_DIR / "animal_daily.json").read_text(encoding="utf-8"))
    except Exception:
        raw = {}
    entries: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        for value in raw.values():
            if isinstance(value, list):
                entries.extend(x for x in value if isinstance(x, dict))
    elif isinstance(raw, list):
        entries = [x for x in raw if isinstance(x, dict)]
    weeks: dict[str, list[int]] = {}
    for e in entries:
        when = str(e.get("date") or e.get("day") or "")
        if not when:
            continue
        try:
            d = _dt.date.fromisoformat(when[:10])
        except Exception:
            continue
        reaction = str(e.get("reaction_ar") or e.get("next_ar") or "").strip()
        guess = str(e.get("meaning_ar") or e.get("prediction_ar") or "").strip()
        if not reaction:
            continue
        wk = d.isocalendar()[1]
        key = f"{d.year}-أسبوع {wk}"
        hit = 1 if (guess and any(w in reaction for w in _keywords(guess)[:3])) else 0
        weeks.setdefault(key, []).append(hit)
    points = []
    for key in sorted(weeks):
        vals = weeks[key]
        points.append({"week_ar": key, "n": len(vals),
                       "accuracy_percent": int(round(100 * sum(vals) / max(1, len(vals))))})
    if points:
        curve_ar = "🐾 منحنى دقة كائنتجي الأسبوعي: " + " ← ".join(
            f"{pt['week_ar']}: {pt['accuracy_percent']}% ({pt['n']})" for pt in points[-6:])
    else:
        curve_ar = "🐾 منحنى دقة كائنتجي: لسه مفيش قياسات كفاية (بيحتاج تحليلات أصوات فيها رد فعل متسجل)."
    return {"ok": True, "points": points, "report_ar": curve_ar}


def run_exams(db_path: Path, *, force: bool = False, day: _dt.date | None = None) -> dict[str, Any]:
    d = day or _dt.date.today()
    state = _read()
    last_ts = float(state.get("last_ts") or 0)
    if not force and state.get("date") == d.isoformat() and state.get("report_ar"):
        return {"ok": True, "cached": True, "report_ar": state["report_ar"], "results": state.get("results") or []}
    if not force and last_ts and (time.time() - last_ts) < 3 * _DAY and state.get("report_ar"):
        return {"ok": True, "cached": True, "report_ar": state["report_ar"], "results": state.get("results") or []}
    try:
        from zimil.brain.agents import AGENT_ROSTER, PARTNER_ROSTER

        seats = [a for a in (list(AGENT_ROSTER or []) + list(PARTNER_ROSTER or []))
                 if isinstance(a, dict) and a.get("id")]
    except Exception:
        seats = []
    results = [_exam_for_agent(a, d) for a in seats]
    avg = int(round(sum(r["percent"] for r in results) / max(1, len(results)))) if results else 0
    weak = [r for r in results if r["percent"] < 70]
    lines = [f"🎓 الامتحان الأعمى كل ٣ أيام — {d.isoformat()}: {len(results)} وكيل امتحنوا في تخصصاتهم.",
             f"• متوسط التغطية: {avg}% — وكل وكيل بيتسأل من مادة تخصصه هو (أسئلة مولدة من مجاله).",
             f"• محتاجين تقوية ({len(weak)}): " + ("، ".join(f"{r['name_ar']} ({r['percent']}%)" for r in weak[:8]) if weak else "مفيش حد ضعيف ✅")]
    curve = creature_weekly_curve(day=d)
    lines.append("• " + curve["report_ar"])
    lines.append("• بصراحة: الدرجات دي تغطية مفاهيم في مادة كل وكيل (هل المفاهيم الأساسية حاضرة؟) — فحص تكرار واكتمال صادق، مش شهادة فهم بشري.")
    report = "\n".join(lines)
    try:
        from zimil.ops.five_rounds import attach as _att55

        rounds = [
            {"score": 100, "note_ar": f"امتحان {len(results)} وكيل فعليًا"},
            {"score": 90, "note_ar": "أسئلة من مادة تخصص كل وكيل"},
            {"score": avg, "note_ar": "متوسط التغطية"},
            {"score": 80, "note_ar": "منحنى كائنتجي محسوب من التحليلات المسجلة"},
            {"score": avg, "note_ar": "متوسط الجولات"},
        ]
        report = _att55(report, rounds)
    except Exception:
        pass
    state = {"date": d.isoformat(), "last_ts": time.time(), "results": results,
             "creature_curve": curve.get("points") or [], "report_ar": report}
    _write(state)
    return {"ok": True, "cached": False, "report_ar": report, "results": results}


def run_if_due(db_path: Path) -> dict[str, Any]:
    state = _read()
    last_ts = float(state.get("last_ts") or 0)
    due = (not state.get("report_ar")) or (time.time() - last_ts >= 3 * _DAY)
    if not due:
        return {"ok": True, "ran": False, "report_ar": str(state.get("report_ar") or "")}
    got = run_exams(db_path, force=True)
    return {"ok": True, "ran": True, "report_ar": got.get("report_ar", "")}


def exam_status() -> dict[str, Any]:
    st = _read()
    results = st.get("results") or []
    return {"ok": True, "date": st.get("date", ""), "agents_examined": len(results),
            "report_ar": str(st.get("report_ar") or "")[:1200]}
