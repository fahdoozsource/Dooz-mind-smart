"""Record 54 (owner): every report passes FIVE rounds before it is
trusted — the owner's standing verification envelope.

Round 1: collect the material (what the agent actually saw/did).
Round 2: cross-check with independent sources / measurements.
Round 3: analysis and ordering (what matters, what doesn't).
Round 4: conflict + gap check (alternatives, objections, missing).
Round 5: final scoring — a percentage and a plain verdict the owner
can act on: «موافق» / «يحتاج مراجعة المالك» / «مش جاهز».

Each round carries a score 0..100 (or None when honestly unknown) and
a one-line note. The final percentage is the mean of scored rounds;
unknown rounds are listed, never silently filled. Reports from the
creature linguist, the model watch, the daily design review and
research findings all attach this footer (strict rule seed, Record 54).
"""
from __future__ import annotations

from typing import Any

ROUND_NAMES_AR = (
    "الجولة ١ — جمع المادة",
    "الجولة ٢ — تقاطع المصادر والتحقق المستقل",
    "الجولة ٣ — التحليل والترتيب",
    "الجولة ٤ — فحص التعارض والبدائل والثغرات",
    "الجولة ٥ — التقييم النهائي والحكم",
)


def _clamp(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return max(0, min(100, int(round(float(v)))))
    except Exception:
        return None


def score_rounds(rounds: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Normalize up to 5 rounds {name_ar?, score?, note_ar?} -> scored envelope."""
    items: list[dict[str, Any]] = []
    src = list(rounds or [])[:5]
    for i in range(5):
        raw = src[i] if i < len(src) else {}
        items.append({
            "round": i + 1,
            "name_ar": str(raw.get("name_ar") or ROUND_NAMES_AR[i]),
            "score": _clamp(raw.get("score")),
            "note_ar": str(raw.get("note_ar") or "")[:220],
        })
    scored = [r["score"] for r in items if r["score"] is not None]
    pct = int(round(sum(scored) / len(scored))) if scored else -1
    if pct < 0:
        verdict = "مش معروف — مفيش درجات كافية للحكم"
    elif pct >= 80:
        verdict = "موافق — المادة جاهزة للعرض والاعتماد"
    elif pct >= 60:
        verdict = "يحتاج مراجعة المالك قبل الاعتماد"
    else:
        verdict = "مش جاهز — لسه فيه شغل ناقص قبل العرض"
    return {"rounds": items, "percent": pct, "verdict_ar": verdict,
            "scored_rounds": len(scored)}


def footer_ar(rounds: list[dict[str, Any]] | None, *, title_ar: str = "فحص الخمس جولات") -> str:
    """The verification footer appended to a report body."""
    env = score_rounds(rounds)
    lines = [f"🔎 {title_ar}:"]
    for r in env["rounds"]:
        sc = f"{r['score']}/100" if r["score"] is not None else "مش معروفة"
        note = f" — {r['note_ar']}" if r["note_ar"] else ""
        lines.append(f"• {r['name_ar']}: {sc}{note}")
    pct = env["percent"]
    lines.append(f"• النتيجة النهائية: {pct if pct >= 0 else '—'}/100 — الحكم: {env['verdict_ar']}")
    return "\n".join(lines)


def attach(report_ar: str, rounds: list[dict[str, Any]] | None, *,
           title_ar: str = "فحص الخمس جولات") -> str:
    return (str(report_ar or "").rstrip() + "\n\n" + footer_ar(rounds, title_ar=title_ar)).strip()


# ---------------------------------------------------------------------------
# Domain round-builders (deterministic, honest — unknowns stay None).
# ---------------------------------------------------------------------------

def animal_rounds(*, meanings: int = 0, high_conf: int = 0, sources: int = 0,
                  spectrogram: bool = False, frames: int = 0,
                  context: bool = False) -> list[dict[str, Any]]:
    """Rounds for a creature-sound analysis conclusion."""
    collect = 100 if meanings > 0 else 40
    cross = 90 if sources >= 2 else (60 if sources == 1 else 30)
    analysis = 85 if high_conf >= 1 else 55
    gaps = 80 if (spectrogram and (frames > 0 or not context)) else 50
    if context and frames == 0:
        gaps = 45  # reaction chain unobserved — honest penalty
    final = int(round((collect + cross + analysis + gaps) / 4))
    return [
        {"score": collect, "note_ar": f"{meanings} معنى موثق من ملف الكائن" if meanings else "لا معنى موثقًا بعد"},
        {"score": cross, "note_ar": f"{sources} مصدر موثق" if sources else "مصدر واحد أو لا مصدر — يحتاج تقاطع"},
        {"score": analysis, "note_ar": f"{high_conf} معنى بثقة عالية" if high_conf else "الثقة متوسطة أو أقل"},
        {"score": gaps, "note_ar": "فيه سبيكتروغرام ولقطات رد فعل" if (spectrogram and frames) else ("فيه سبيكتروغرام" if spectrogram else "لا سبيكتروغرام — أدوات الصوت غائبة")},
        {"score": final, "note_ar": "متوسط الجولات الأربع"},
    ]


def model_rounds(*, total: int = 0, verified_ok: int = 0, missing: int = 0,
                 suggestions: int = 0, telemetry: bool = False) -> list[dict[str, Any]]:
    collect = 100 if total else 0
    cross = int(round(100 * verified_ok / total)) if total else 0
    analysis = 85 if (missing or suggestions) else 90  # changes found = work done
    gaps = 70 if telemetry else 50
    final = int(round((collect + cross + analysis + gaps) / 4))
    return [
        {"score": collect, "note_ar": f"{total} موديل في الكتالوج اتفحصوا"},
        {"score": cross, "note_ar": f"{verified_ok} مؤكدين عند مزودهم" + (f" — و{missing} مش موجودين دلوقتي" if missing else " — مفيش مفقودين")},
        {"score": analysis, "note_ar": f"{suggestions} توصية (أضف/استبدل)" if suggestions else "مفيش توصيات تغيير"},
        {"score": gaps, "note_ar": "بيانات صحة المزودين متاحة" if telemetry else "بيانات الاستخدام لسه قليلة"},
        {"score": final, "note_ar": "متوسط الجولات الأربع"},
    ]


def design_rounds(*, score: int = 0, library_errors: int = 0,
                  screenshots: int = 0) -> list[dict[str, Any]]:
    collect = 100
    cross = 100 if library_errors == 0 else max(0, 100 - 15 * library_errors)
    analysis = int(score or 0)
    gaps = 85 if screenshots > 0 else 55
    final = int(round((collect + cross + analysis + gaps) / 4))
    return [
        {"score": collect, "note_ar": "فحص بنائي كامل لكل السطوح"},
        {"score": cross, "note_ar": "المكتبة المرجعية بلا أخطاء" if library_errors == 0 else f"{library_errors} خطأ في المكتبة"},
        {"score": analysis, "note_ar": f"نتيجة الفحص البنائي {score}/100"},
        {"score": gaps, "note_ar": f"{screenshots} لقطة حقيقية اتفحصت" if screenshots else "لقطات حقيقية مش متاحة هنا — الفحص البنائي بس"},
        {"score": final, "note_ar": "متوسط الجولات الأربع"},
    ]


def finding_rounds(*, sources: int = 0, general: bool = True,
                   conflict: bool = False) -> list[dict[str, Any]]:
    """Rounds for one research finding before it may be trusted/saved."""
    collect = 90 if sources else 30
    cross = 90 if sources >= 2 else (55 if sources == 1 else 20)
    analysis = 80 if general else 65
    gaps = 20 if conflict else 75
    final = int(round((collect + cross + analysis + gaps) / 4))
    return [
        {"score": collect, "note_ar": f"{sources} مصدر" if sources else "من غير مصدر"},
        {"score": cross, "note_ar": "تقاطع مستقل" if sources >= 2 else "مصدر واحد — تقاطع ناقص"},
        {"score": analysis, "note_ar": "معلومة عامة" if general else "معلومة غير عامة — مراجعة مالك"},
        {"score": gaps, "note_ar": "فيه تعارض مفتوح" if conflict else "مفيش تعارض ظاهر"},
        {"score": final, "note_ar": "متوسط الجولات الأربع"},
    ]
