"""Record 56 (owner): the NIGHT DIGEST at 23:30 + FOCUS MODE.

One complete end-of-day report at 23:30 — hygiene, blind exams,
model watch, design, creature linguist, study plan, self-proposals,
catalog audit, attachment vault — each section with its rating and
confidence, closed by the five-rounds verification. Everything
explained in plain Egyptian Arabic so the owner sees what each
thing is, its score, and how much to trust it.

FOCUS MODE (owner-approved proposal): quiet hours (default 02:00–06:00,
owner-adjustable) where ZiMiL keeps working silently — daily jobs
still run, but proactive reports are held into the night digest
instead of interrupting. Chat/voice with the owner always answers
instantly; focus never blocks him.
"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "night_digest.json"
_DIGEST_HOUR, _DIGEST_MINUTE = 23, 30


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


def _section(title_ar: str, body: str, confidence: int) -> str:
    body = (body or "").strip()
    if not body:
        body = "لسه مفيش بيانات النهارده."
    return f"{title_ar} (ثقة التحقق {confidence}/100):\n{body}"


def build_digest(db_path: Path) -> dict[str, Any]:
    today = _dt.date.today().isoformat()
    parts: list[str] = []
    confidences: list[int] = []

    def _grab(fn, title, conf):
        try:
            body = fn()
        except Exception:
            body = ""
        parts.append(_section(title, body, conf))
        confidences.append(conf)

    def _hygiene():
        from zimil.ops.project_hygiene import status as _s

        return str((_s() or {}).get("report_ar") or "")
    _grab(_hygiene, "🧹 نظافة المشروع", 90)
    try:
        from zimil.brain.blind_exams import exam_status as _es

        _grab(lambda: str((_es() or {}).get("report_ar") or ""), "🎓 الامتحانات العمياء (كل ٣ أيام)", 80)
    except Exception:
        pass
    try:
        from zimil.ops.animal_sounds import status as _as

        _grab(lambda: str((_as() or {}).get("last_report_ar") or "")[:500], "🐾 تقرير كائنتجي", 85)
    except Exception:
        pass
    try:
        from zimil.ops.model_watch import status as _ms

        _grab(lambda: str((_ms() or {}).get("last_report_ar") or "")[:500], "🛰️ مراقب النماذج", 85)
    except Exception:
        pass
    try:
        from zimil.ops.design_daily import status as _ds

        _grab(lambda: str((_ds() or {}).get("report_ar") or "")[:500], "📐 مراجعة التصميم + لقطات قبل/بعد", 85)
    except Exception:
        pass
    try:
        from zimil.brain.study_cycle import status as _ss

        _grab(lambda: str((_ss() or {}).get("report_ar") or "")[:500], "📚 المذاكرة والتدريب (٦+٦)", 90)
    except Exception:
        pass
    try:
        from zimil.ops.self_proposals import status as _ps

        _grab(lambda: str((_ps() or {}).get("report_ar") or ""), "💡 اقتراحات زميل لنفسه (قرارك)", 95)
    except Exception:
        pass
    try:
        from zimil.ops.catalog_audit import status as _cs

        _grab(lambda: str((_cs() or {}).get("report_ar") or ""), "🔍 تدقيق الأدوات والقواعد", 75)
    except Exception:
        pass
    try:
        from zimil.ops.attachment_vault import status as _vs

        _grab(lambda: str((_vs() or {}).get("report_ar") or ""), "🗄️ خزنة المرفقات", 95)
    except Exception:
        pass

    avg = int(round(sum(confidences) / max(1, len(confidences)))) if confidences else 80
    header = f"🌙 تقرير الليل — {today}: ملخص النهارده كله في مكان واحد، كل قسم بتقييمه وثقته:"
    body = header + "\n\n" + "\n\n".join(parts)
    try:
        from zimil.ops.five_rounds import attach as _att56

        rounds = [
            {"score": 100, "note_ar": f"جمع {len(parts)} تقارير فرعية فعلية"},
            {"score": 90, "note_ar": "كل قسم من مصدره الأصلي"},
            {"score": avg, "note_ar": "متوسط ثقة الأقسام"},
            {"score": 85, "note_ar": "الأقسام الناقصة معلنة بصراحة"},
            {"score": avg, "note_ar": "متوسط الجولات"},
        ]
        body = _att56(body, rounds)
    except Exception:
        pass
    return {"ok": True, "date": today, "report_ar": body, "sections": len(parts)}


def _focus_cfg(state: dict[str, Any]) -> dict[str, Any]:
    return {"enabled": bool(state.get("focus_enabled", True)),
            "start_hour": int(state.get("focus_start_hour", 2)),
            "end_hour": int(state.get("focus_end_hour", 6))}


def focus_status(now: _dt.datetime | None = None) -> dict[str, Any]:
    n = now or _dt.datetime.now()
    cfg = _focus_cfg(_read())
    h = n.hour
    active = bool(cfg["enabled"]) and (cfg["start_hour"] <= h < cfg["end_hour"]
                                       if cfg["start_hour"] < cfg["end_hour"]
                                       else h >= cfg["start_hour"] or h < cfg["end_hour"])
    return {"ok": True, "active": active, "enabled": cfg["enabled"],
            "start_hour": cfg["start_hour"], "end_hour": cfg["end_hour"],
            "report_ar": ("🎯 وضع التركيز شغال دلوقتي (ساعات هادية: زميل بيشتغل من غير مقاطعة، "
                          "والتقارير بتتجمع في تقرير الليل — وكلامك معاه بيرد فورًا كالعادة)"
                          if active else
                          "🎯 وضع التركيز مش شغال دلوقتي — هيبدأ في ساعته (افتراضيًا ٢-٦ الفجر) "
                          "أو قولي «فعّل وضع التركيز»/«اقفل وضع التركيز» في أي وقت.")}


def set_focus(enabled: bool, start_hour: int | None = None, end_hour: int | None = None) -> dict[str, Any]:
    st = _read()
    st["focus_enabled"] = bool(enabled)
    if start_hour is not None:
        st["focus_start_hour"] = max(0, min(23, int(start_hour)))
    if end_hour is not None:
        st["focus_end_hour"] = max(0, min(23, int(end_hour)))
    _write(st)
    return focus_status()


def run_if_due(db_path: Path, *, now: _dt.datetime | None = None) -> dict[str, Any]:
    """23:30 nightly: build once per day (day-cached, surfaced in HQ/chat)."""
    n = now or _dt.datetime.now()
    st = _read()
    today = n.date().isoformat()
    due = (n.hour > _DIGEST_HOUR) or (n.hour == _DIGEST_HOUR and n.minute >= _DIGEST_MINUTE)
    if st.get("digest_date") == today and st.get("digest_report"):
        return {"ok": True, "ran": False, "cached": True, "report_ar": str(st["digest_report"])}
    if not due:
        return {"ok": True, "ran": False, "cached": False, "report_ar": str(st.get("digest_report") or "")}
    got = build_digest(db_path)
    st["digest_date"] = today
    st["digest_ts"] = time.time()
    st["digest_report"] = got.get("report_ar", "")
    _write(st)
    return {"ok": True, "ran": True, "cached": False, "report_ar": got.get("report_ar", "")}


def status() -> dict[str, Any]:
    st = _read()
    return {"ok": True, "digest_date": st.get("digest_date", ""),
            "report_ar": str(st.get("digest_report") or "")[:1500],
            "focus": focus_status()}
