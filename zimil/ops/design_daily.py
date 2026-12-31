"""Record 53 (owner): the design reviewer's DAILY periodic review.

Once a day (first owner activity triggers it; also on demand) the
design reviewer re-checks ZiMiL's own design everywhere — sizes,
colors, buttons, layout, organization, graphic-design rules — plus
the freshness of its classified reference library. Real screenshots
run when a Chromium binary is available (server/CI side); without it
the structural audit still runs in full and says so honestly.

Stored as the day's design report (المقرّ shows it). Findings that
need fixes are reported with proposed fixes — applying design changes
still waits for the owner (design-preservation rule, Record 49).
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "design_daily.json"


def _read() -> dict[str, Any]:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _today() -> str:
    return _dt.date.today().isoformat()


def daily_design_review(*, force: bool = False, runner: Any = None) -> dict[str, Any]:
    """Today's full design review (cached per day unless forced)."""
    today = _today()
    state = _read()
    if not force and state.get("date") == today and state.get("report_ar"):
        return {"ok": True, "cached": True, "date": today,
                "score": state.get("score"), "report_ar": state["report_ar"]}

    from zimil.ops.design_audit import audit_design
    from zimil.ops.design_reference import validate_library

    audit = audit_design()
    lib_errors = validate_library()
    score = int(audit.get("overall_score") or 0)
    shots_note = ""
    chromium = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
    if chromium or runner is not None:
        # Record 55 (owner): the design reviewer actually VIEWs the live
        # UI whenever a browser exists here (real screenshots + structure).
        try:
            from zimil.ops.design_shots import capture_screenshots

            shots = capture_screenshots("http://127.0.0.1:8765/",
                                        DATA_DIR / "design_shots",
                                        runner_fn=runner)
            n = len(shots.get("shots") or []) if isinstance(shots, dict) else 0
            shots_note = f"لقطات حقيقية بمتصفح: {n} لقطة اتاخدت واتفحصت بصريًا."
            # Record 56 (owner): before/after — register today's desktop
            # shot so tomorrow compares against it (score delta included).
            try:
                from zimil.ops.ui_snapshots import record_existing as _rec56

                _items56 = (shots.get("shots") or []) if isinstance(shots, dict) else []
                _desk56 = next((x for x in _items56
                                if isinstance(x, dict) and "desktop" in str(x.get("path") or "")),
                               _items56[0] if _items56 else None)
                if _desk56 is not None:
                    _dp56 = _desk56.get("path") if isinstance(_desk56, dict) else _desk56
                    _got56 = _rec56(_dp56, "zimil-ui", url="http://127.0.0.1:8765/", score=score)
                    if _got56.get("ok"):
                        from zimil.ops.ui_snapshots import compare as _cmp56

                        shots_note += "\n• " + str(_cmp56("zimil-ui").get("report_ar") or "").replace("\n", " ")
            except Exception:
                pass
        except Exception:
            shots_note = "اللقطات الحقيقية تعذّرت — الفحص البنائي الكامل اتعمل."
    elif chromium:
        shots_note = "Chromium موجود — اللقطات الحقيقية هتتاخد في جولة CI القادمة (أو بطلبك «لقطات التصميم»)."
    else:
        shots_note = ("من غير Chromium على الجهاز ده اللقطات الحقيقية مش متاحة هنا — "
                      "الفحص البنائي الكامل شغال دايمًا، واللقطات بتتعمل على سيرفر/CI.")

    lines = [
        f"📐 المراجعة اليومية للتصميم — {today} (مراجع التصميم): النتيجة {score}/100.",
        f"• الفحص البنائي: {audit.get('verdict_ar') or 'تم'}"
        + (" — المكتبة المرجعية سليمة بلا أخطاء" if not lib_errors
           else f" — أخطاء مكتبة: {len(lib_errors)} (تفاصيلها في تقرير المراجعة الكامل)"),
        f"• {shots_note}",
        "• أي إصلاح مقترح بيستنى موافقتك قبل التنفيذ — قاعدة حفظ التصميم بدقة فوق الكل.",
    ]
    if not chromium:
        lines.append("• مقترح من زميل نفسه: نزّل «متصفح الفحص» (Chromium) عشان اللقطات الحقيقية تشتغل زي البشر بالظبط — قول: «نزّل متصفح الفحص» وأنا أثبّته وأتحقق منه.")
    try:
        from zimil.ops.five_rounds import attach as _attach54d
        from zimil.ops.five_rounds import design_rounds as _drounds54

        _shots54 = 0
        try:
            _shots54 = int((shots_note.split(":")[1].split(" ")[0] if ":" in shots_note else "0") or 0)
        except Exception:
            _shots54 = 0
        report = _attach54d("\n".join(lines), _drounds54(
            score=score, library_errors=len(lib_errors), screenshots=_shots54))
    except Exception:
        report = "\n".join(lines)
    state = {"date": today, "ts": time.time(), "score": score,
             "audit": {k: audit.get(k) for k in ("overall_score", "verdict_ar")},
             "library_errors": lib_errors, "report_ar": report}
    _write(state)
    return {"ok": True, "cached": False, "date": today, "score": score,
            "report_ar": report, "audit": audit}


def status() -> dict[str, Any]:
    st = _read()
    return {"ok": True, "date": st.get("date", ""), "score": st.get("score"),
            "report_ar": str(st.get("report_ar") or "")[:800]}
