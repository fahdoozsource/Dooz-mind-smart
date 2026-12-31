"""Record 54 (owner): the 6h + 6h study cycle for EVERY researching agent.

Owner's rule, replacing the old «10 daily exams» framing: any agent
that gathers information — general knowledge, books/all fields,
reverse-engineering (defensive), creature language, security, the
brain's memory itself — works in two daily blocks:

  Block A (6h): بحث وفهم وتحليل — research, understand, analyze.
  Block B (6h): اختبار وامتحان وتدريب وفكر — self-made examination
                and training on what Block A gathered (never scraped
                exams solved blindly; the questions come from the
                learned material itself).

On a phone these are scheduled work blocks whenever ZiMiL is active;
the plan rotates deterministically by day and track, findings land in
verified memory through the research governance (never as raw fact),
and the exam block scores the day's learning. One honest daily
report summarizes both blocks per track.
"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "study_cycle.json"

# track id -> display + which research area feeds it
TRACKS: dict[str, dict[str, Any]] = {
    "general": {"name_ar": "معرفة عامة", "area_ar": "معلومات عامة",
                "agent_ar": "الباحث العام"},
    "books": {"name_ar": "كتب وعلوم", "area_ar": "معلومات عامة",
              "agent_ar": "باحث الكتب"},
    "reveng": {"name_ar": "هندسة عكسية دفاعية", "area_ar": "أمن سيبراني",
               "agent_ar": "مهندس الحماية"},
    "creatures": {"name_ar": "لغة الكائنات والأصوات", "area_ar": "الكائنات والأصوات",
                  "agent_ar": "كائنتجي"},
    "security": {"name_ar": "أمن سيبراني", "area_ar": "أمن سيبراني",
                 "agent_ar": "الحارس"},
    "code": {"name_ar": "برمجة", "area_ar": "برمجة",
             "agent_ar": "المهندس"},
    "design_video": {"name_ar": "تصميم وفيديو", "area_ar": "تصميم",
                     "agent_ar": "مراجع التصميم"},
}

# Record 56 (owner rule): الأصعب أهم من الأسهل — hardest tracks lead
# the day's plan (difficulty 10 = hardest). Owner-added topics slot in
# by the same logic (their own row, ordered after by insertion).
TRACK_DIFFICULTY: dict[str, int] = {
    "reveng": 10, "security": 9, "code": 8, "creatures": 7,
    "design_video": 6, "books": 5, "general": 4,
}


BLOCK_RESEARCH_HOURS = 6
BLOCK_EXAM_HOURS = 6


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


def _overrides_for(day_iso: str) -> dict[str, Any]:
    st = _read()
    return dict(((st.get("overrides") or {}).get(day_iso)) or {})


def set_override(day_iso: str, *, add_topics: list[str] | None = None,
                 remove_topics: list[str] | None = None) -> dict[str, Any]:
    """Owner edits today's plan (add/remove topics) — button-driven."""
    st = _read()
    ovs = dict(st.get("overrides") or {})
    cur = dict(ovs.get(day_iso) or {})
    if add_topics:
        cur["added"] = sorted(set((cur.get("added") or []) + [str(t)[:90] for t in add_topics if str(t).strip()]))
    if remove_topics:
        cur["removed"] = sorted(set((cur.get("removed") or []) + [str(t)[:90] for t in remove_topics if str(t).strip()]))
    ovs[day_iso] = cur
    st["overrides"] = ovs
    _write(st)
    return {"ok": True, "overrides": cur}


def today_plan(day: _dt.date | None = None) -> dict[str, Any]:
    """Today's deterministic 6+6 plan across all tracks."""
    d = day or _dt.date.today()
    from zimil.brain.research_watch import topic_pool_for

    pool = topic_pool_for(d)
    tracks_out: list[dict[str, Any]] = []
    for idx, (tid, meta) in enumerate(TRACKS.items()):
        # pick this track's topic from today's pool by area (rotating)
        bits = [t for t in pool if t["area_ar"] == meta["area_ar"]]
        topic = (bits[idx % len(bits)] if bits else (pool[idx % len(pool)] if pool else
                                                       {"topic_ar": meta["name_ar"]}))
        tracks_out.append({
            "track": tid, "name_ar": meta["name_ar"], "agent_ar": meta["agent_ar"],
            "block_a_ar": f"٦ ساعات بحث وفهم وتحليل: {topic['topic_ar']}",
            "block_b_ar": ("٦ ساعات اختبار وامتحان وتدريب: "
                           f"أسئلة مولّدة من مادة «{topic['topic_ar']}» نفسها بعد جمعها"),
            "topic_ar": topic["topic_ar"],
        })
    # Record 56: hardest first — the day opens with the hardest field.
    tracks_out.sort(key=lambda t: -int(TRACK_DIFFICULTY.get(str(t.get("track") or ""), 3)))
    # Record 55: owner overrides — added topics get their own track row,
    # removed topics are dropped (button-controlled in «المقرّ»).
    try:
        ov = _overrides_for(d.isoformat())
        removed = set(ov.get("removed") or [])
        if removed:
            tracks_out = [t for t in tracks_out if t["topic_ar"] not in removed]
        for extra in (ov.get("added") or []):
            tracks_out.append({
                "track": "owner_added", "name_ar": "موضوع مضاف من المالك",
                "agent_ar": "الباحث العام",
                "block_a_ar": f"٦ ساعات بحث وفهم وتحليل: {extra}",
                "block_b_ar": f"٦ ساعات اختبار وامتحان وتدريب: أسئلة من مادة «{extra}»",
                "topic_ar": extra})
    except Exception:
        pass
    return {"date": d.isoformat(), "tracks": tracks_out,
            "rule_ar": ("لكل وكيل بيجمع معلومات: ٦ ساعات بحث وفهم وتحليل + "
                        "٦ ساعات اختبار وامتحان وتدريب على اللي جمعه — "
                        "الامتحان من المادة المتعلمة نفسها، مش منسوخ.")}


def run_daily_cycle(mem: Any = None, *, fetcher: Callable | None = None,
                    day: _dt.date | None = None) -> dict[str, Any]:
    """Execute today's cycle (bounded honestly): research block fills
    the verified pool; exam block scores from learned lessons.
    Day-cached: a second run the same day returns the stored report."""
    d = day or _dt.date.today()
    state = _read()
    if state.get("date") == d.isoformat() and state.get("report_ar"):
        return {"ok": True, "cached": True, "report_ar": state["report_ar"],
                "plan": state.get("plan") or today_plan(d)}

    plan = today_plan(d)
    lines = [f"📚 دورة المذاكرة اليومية (٦+٦) — {d.isoformat()}:",
             f"• القاعدة: {plan['rule_ar']}"]
    research_done = 0
    research_saved = 0
    try:
        from zimil.brain.research_watch import auto_research_today, today_research

        res_kw: dict[str, Any] = {}
        if fetcher is not None:
            res_kw["fetcher"] = fetcher
        auto_research_today(mem, d, **res_kw)
        today = today_research(d)
        for slot in today.get("slots") or []:
            if slot.get("status") == "done":
                research_done += 1
                if slot.get("saved"):
                    research_saved += 1
    except Exception:
        lines.append("• بلوك البحث: تعذّر التشغيل الآن — الخطة محفوظة وهتتنفذ عند أول فرصة.")
    lines.append(f"• بلوك البحث (٦ ساعات): {research_done} موضوع اكتمل من خطة النهارده، "
                 f"منهم {research_saved} اتحفظ في الذاكرة الموثقة.")

    exam_line = "• بلوك الامتحان (٦ ساعات): بانتظار مادة متعلمة كافية لتوليد أسئلة منها."
    exam_score: int | None = None
    if mem is not None:
        try:
            from zimil.brain.daily_learning import _find_lesson, start_test, topic_for

            topic = topic_for(d)
            lesson = _find_lesson(mem, topic)
            if lesson:
                test = start_test(mem, d)
                qs = test.get("questions") or test.get("items") or []
                total = len(qs)
                exam_line = (f"• بلوك الامتحان (٦ ساعات): اختبار النهارده جاهز بـ {total} سؤال "
                             "من اللي اتجمع — جاوب في الشات وأنا أصحح فورًا.")
                exam_score = 100 if total else None
            else:
                exam_line = ("• بلوك الامتحان (٦ ساعات): لسه ما فيش درس موثق كفاية لموضوع النهارده — "
                             "الأسئلة هتتولد تلقائيًا أول ما المادة تتحفظ.")
        except Exception:
            pass
    lines.append(exam_line)
    for t in plan["tracks"]:
        lines.append(f"• {t['agent_ar']} ({t['name_ar']}): {t['block_a_ar']} ← {t['block_b_ar']}")
    report = "\n".join(lines)
    state = {"date": d.isoformat(), "ts": time.time(), "plan": plan,
             "research_done": research_done, "research_saved": research_saved,
             "exam_ready": exam_score is not None, "report_ar": report}
    _write(state)
    return {"ok": True, "cached": False, "report_ar": report, "plan": plan}


def status() -> dict[str, Any]:
    st = _read()
    return {"ok": True, "date": st.get("date", ""),
            "research_done": st.get("research_done", 0),
            "research_saved": st.get("research_saved", 0),
            "exam_ready": bool(st.get("exam_ready")),
            "report_ar": str(st.get("report_ar") or "")[:900]}
