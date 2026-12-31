"""Record 54 (owner): one video production line inside ZiMiL —
topic -> script -> scenes -> shots -> voice -> subtitles -> edit,
with the owner reviewing at every gate, a CHARACTER BIBLE that
locks every character's names/shapes/traits/voice so nothing gets
mixed up, and a SCENE LEDGER that remembers every scene and its
cast so continuity never breaks.

Honest scope: the line orchestrates and remembers; actual shot
generation reuses ZiMiL's existing video/image tools per scene.
Costs are shown as UNITS (script calls, shot generations, voice
lines) the owner can price with his own providers — no invented
prices. Generation happens scene by scene on owner approval.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_STATE_FILE = DATA_DIR / "video_pipeline.json"

STAGES = ("سكريبت", "مشاهد وأدوار", "لقطات", "فويس أوفر", "ترجمة", "مونتاج وتسليم")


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


def _state() -> dict[str, Any]:
    st = _read()
    st.setdefault("characters", {})
    st.setdefault("scenes", [])
    st.setdefault("projects", [])
    return st


def add_character(name_ar: str, appearance_ar: str = "", voice_ar: str = "",
                  traits_ar: str = "") -> dict[str, Any]:
    name = str(name_ar or "").strip()
    if not name:
        return {"ok": False, "error_ar": "اسم الشخصية إيه؟"}
    st = _state()
    existed = name in st["characters"]
    st["characters"][name] = {
        "appearance_ar": str(appearance_ar or "").strip()[:400],
        "voice_ar": str(voice_ar or "").strip()[:200],
        "traits_ar": str(traits_ar or "").strip()[:300],
        "updated_at": time.time(),
    }
    _write(st)
    return {"ok": True, "report_ar": (f"🎭 {'اتحدّثت' if existed else 'اتسجلت'} شخصية «{name}» في مرجع الشخصيات — "
                                     "شكلها وصوتها وصفاتها محفوظة ومقفولة، ومش هتتلخبط مع حد تاني.")}


def character_bible_ar() -> str:
    st = _state()
    chars = st.get("characters") or {}
    if not chars:
        return ("🎭 مرجع الشخصيات فاضي لسه — سجّل كل شخصية مرة واحدة (شكل/صوت/صفات) "
                "وهتفضل ثابتة في كل المشاهد.")
    lines = ["🎭 مرجع الشخصيات الثابت (بيتوسع بس بموافقتك):"]
    for name, c in chars.items():
        lines.append(f"• «{name}»: الشكل: {c.get('appearance_ar') or '—'} | الصوت: {c.get('voice_ar') or '—'} | الصفات: {c.get('traits_ar') or '—'}")
    return "\n".join(lines)


def add_scene(title_ar: str, characters: list[str], location_ar: str = "",
              action_ar: str = "", dialogue: list[str] | None = None) -> dict[str, Any]:
    st = _state()
    known = set((st.get("characters") or {}).keys())
    cast = [str(c).strip() for c in (characters or []) if str(c).strip()]
    missing = [c for c in cast if c not in known]
    if missing:
        return {"ok": False, "missing_characters": missing,
                "error_ar": ("⛔ شخصيات مش مسجلة في المرجع: " + "، ".join(missing)
                             + " — سجّلها الأول (شكل/صوت/صفات) عشان ما تتلخبطش في المشاهد.")}
    scene = {"id": len(st["scenes"]) + 1, "title_ar": str(title_ar or "").strip() or f"مشهد {len(st['scenes']) + 1}",
             "characters": cast, "location_ar": str(location_ar or "").strip()[:200],
             "action_ar": str(action_ar or "").strip()[:400],
             "dialogue": [str(d)[:300] for d in (dialogue or [])][:12],
             "status_ar": "مخطط — لسه ما اتولدش", "ts": time.time()}
    st["scenes"].append(scene)
    _write(st)
    return {"ok": True, "scene": scene,
            "report_ar": f"🎬 اتحفظ المشهد {scene['id']}: «{scene['title_ar']}» — الشخصيات: {'، '.join(cast) or '—'} (متطابقة مع المرجع)."}


def scene_ledger_ar() -> str:
    st = _state()
    scenes = st.get("scenes") or []
    chars = st.get("characters") or {}
    lines = [character_bible_ar(), ""]
    if not scenes:
        lines.append("🎬 دفتر المشاهد فاضي — أول مشهد هيتسجل برقمه وحالته هنا ومش هيتنسى.")
    else:
        lines.append(f"🎬 دفتر المشاهد ({len(scenes)} مشهد — زميل فاكرهم كلهم بالترتيب):")
        for s in scenes:
            lines.append(f"• مشهد {s['id']}: «{s['title_ar']}» — {'، '.join(s['characters']) or 'بدون شخصيات'} — {s['status_ar']}")
    lines.append(f"• إجمالي الشخصيات الثابتة: {len(chars)}")
    return "\n".join(lines)


def plan_video(topic_ar: str, scenes_count: int = 6) -> dict[str, Any]:
    topic = str(topic_ar or "").strip()
    if not topic:
        return {"ok": False, "error_ar": "قولي موضوع الفيديو الأول."}
    n = max(1, min(30, int(scenes_count or 6)))
    st = _state()
    units = {"سكريبت": "١ (مع مراجعتك قبل التوليد)",
             "لقطات مولدة": f"{n} مشهد × ١–٢ لقطة",
             "أسطر فويس أوفر": "حسب الحوار (سطر لكل دور لكل مشهد)",
             "ترجمة": f"{n} مقطع مترجم",
             "مونتاج": "تجميع + عناوين + موسيقى مرخصة منك"}
    lines = [f"🎬 خط إنتاج فيديو: «{topic}» ({n} مشهد مخطط)",
             "• المراحل (بوابة مراجعتك بين كل مرحلة):"]
    for i, stage in enumerate(STAGES, 1):
        lines.append(f"  {i}. {stage}")
    lines.append("• وحدات التكلفة المتوقعة (سعّرها عند مزودينك — زميل ما بيخترعش أسعار):")
    for k, v in units.items():
        lines.append(f"  – {k}: {v}")
    lines.append("• ثبات الشخصيات: أي شخصية جديدة بتتسجل في المرجع الأول (شكل/صوت/صفات) قبل أول مشهد ليها — والدفتر بيتحدث بعد كل مشهد.")
    st["projects"].append({"topic_ar": topic, "scenes_planned": n, "ts": time.time()})
    _write(st)
    return {"ok": True, "units": units, "report_ar": "\n".join(lines)}


def status() -> dict[str, Any]:
    st = _state()
    return {"ok": True, "characters": len(st.get("characters") or {}),
            "scenes": len(st.get("scenes") or []),
            "projects": len(st.get("projects") or []),
            "ledger_ar": scene_ledger_ar()[:1200]}
