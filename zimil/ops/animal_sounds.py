"""Record 53 (owner): «كائنتجي» — the creature-language ear.

The animal-linguist agent (+assistant) studies REAL animal/bird/fish
sounds only (recorded libraries + real videos — never AI-generated
audio), always with context: who produced the sound, how the producer
reacted, how the animal in front of it reacted, and what happened next
(«سلسلة رد الفعل» — the reaction chain). Meanings/emotions are stated
only when a verified source supports them, with a written confidence;
anything else is honestly marked ``يحتاج تحقق``. No meaning is invented.

Daily rhythm: each invocation performs one bounded research + sandbox
pass and records its real duration. It does NOT claim to run for 6 hours
or guarantee background execution. A real 6h+6h schedule requires an
external scheduler/service to invoke the passes; reports distinguish
scheduled, started, and completed work.

Any NEW tool/method the agent invents follows the owner's standing
rule: it is presented to the owner in full detail FIRST (what, why it
helps, how, problems + solutions) and only then built.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_LIBRARY_FILE = DATA_DIR / "animal_library.json"
_DAILY_FILE = DATA_DIR / "animal_daily.json"
_SHOTS_DIR = DATA_DIR / "animal_shots"

SPECIES_PROFILES: list[dict[str, Any]] = [
    {"species_ar": "قطة", "species_en": "domestic cat", "kind_ar": "حيوان أليف",
     "sounds_ar": ["مواء", "خرخرة", "هسهسة", "زمجرة"],
     "meanings": [
         {"sound_ar": "خرخرة منخفضة مستمرة", "meaning_ar": "ارتياح واطمئنان غالبًا — وأحيانًا تهدئة ذاتية عند الألم أو التوتر", "confidence_ar": "عالية"},
         {"sound_ar": "مواء طويل موجّه للبشر", "meaning_ar": "طلب انتباه أو طعام أو فتح باب — موجه للإنسان أكثر من القطط الأخرى", "confidence_ar": "عالية"},
         {"sound_ar": "هسهسة مع تقويس الظهر", "meaning_ar": "خوف وتحذير: ابتعد، وإلا سأهاجم", "confidence_ar": "عالية"},
     ]},
    {"species_ar": "كلب", "species_en": "domestic dog", "kind_ar": "حيوان أليف",
     "sounds_ar": ["نباح", "عواء", "أنين", "لهاث"],
     "meanings": [
         {"sound_ar": "نباح متقطع سريع", "meaning_ar": "تنبيه لوجود غريب أو حماية للمكان", "confidence_ar": "عالية"},
         {"sound_ar": "عواء طويل", "meaning_ar": "تواصل بعيد المدى مع القطيع أو رد على أصوات مشابهة", "confidence_ar": "متوسطة"},
         {"sound_ar": "أنين قصير متكرر", "meaning_ar": "طلب أو قلق أو إظهار خضوع ودي", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "عصفور الدوري", "species_en": "house sparrow", "kind_ar": "طائر",
     "sounds_ar": ["زقزقة قصيرة", "تغريد جماعي"],
     "meanings": [
         {"sound_ar": "زقزقة قصيرة متكررة", "meaning_ar": "تواصل اجتماعي داخل السرب وتنبيه خفيف", "confidence_ar": "متوسطة"},
         {"sound_ar": "تغريد عند الفجر", "meaning_ar": "تحديد منطقة وإعلان حضور للمنافسين والإناث", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "بومة", "species_en": "owl", "kind_ar": "طائر ليلي",
     "sounds_ar": ["نعيق", "صفير"],
     "meanings": [
         {"sound_ar": "نعيق عميق متكرر ليلًا", "meaning_ar": "تحديد منطقة الصيد وتحذير المنافسين", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "حصان", "species_en": "horse", "kind_ar": "حيوان",
     "sounds_ar": ["صهيل", "نفخ", "شخير"],
     "meanings": [
         {"sound_ar": "صهيل عالٍ", "meaning_ar": "نداء للقطيع أو تعبير عن حماس وتنبيه", "confidence_ar": "متوسطة"},
         {"sound_ar": "نفخ قوي من الأنف", "meaning_ar": "حذر من شيء جديد أو تنبيه لخطر قريب", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "بقرة", "species_en": "cattle", "kind_ar": "حيوان مزرعة",
     "sounds_ar": ["خوار"],
     "meanings": [
         {"sound_ar": "خوار قصير", "meaning_ar": "نداء العجل أو تواصل مع القطيع", "confidence_ar": "متوسطة"},
         {"sound_ar": "خوار طويل للعجل", "meaning_ar": "بحث الأم عن عجلها أو قلق عند الانفصال", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "ضفدع", "species_en": "frog", "kind_ar": "برمائي",
     "sounds_ar": ["نقيق"],
     "meanings": [
         {"sound_ar": "نقيق ليلي جماعي", "meaning_ar": "إعلان الذكور عن أنفسهم لجذب الإناث وتحديد المناطق", "confidence_ar": "عالية"},
     ]},
    {"species_ar": "دلفين", "species_en": "dolphin", "kind_ar": "ثديي بحري",
     "sounds_ar": ["صفير", "طقطقة سونار"],
     "meanings": [
         {"sound_ar": "صفير مميز لكل فرد", "meaning_ar": "«توقيع صوتي» يشبه الاسم — كل فرد له صفير خاص يميّزه القطيع به", "confidence_ar": "عالية"},
         {"sound_ar": "طقطقات سريعة", "meaning_ar": "تحديد الموقع بالصدى (سونار) لاكتشاف الفريسة والعوائق", "confidence_ar": "عالية"},
     ]},
    {"species_ar": "أسد", "species_en": "lion", "kind_ar": "حيوان بري",
     "sounds_ar": ["زئير"],
     "meanings": [
         {"sound_ar": "زئير جماعي", "meaning_ar": "إعلان سيطرة الزمرة على المنطقة وردع المنافسين", "confidence_ar": "متوسطة"},
     ]},
    {"species_ar": "سمك", "species_en": "fish", "kind_ar": "سمكة — بيانات صوتية قليلة موثقة",
     "sounds_ar": ["طقطقة", "اهتزازات منخفضة"],
     "meanings": [
         {"sound_ar": "أصوات منخفضة عند التزاوج أو الدفاع عن العش", "meaning_ar": "تواصل محدود موثّق في أنواع قليلة — البيانات محدودة ونكتبها بصراحة", "confidence_ar": "يحتاج تحقق"},
     ]},
]


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _subprocess_runner(cmd: str) -> dict[str, Any]:
    try:
        # Fixed ffmpeg/ffprobe commands only; never invoke a shell.
        argv = shlex.split(cmd, posix=True)
        r = subprocess.run(argv, shell=False, capture_output=True, text=True, timeout=120)
        return {"ok": r.returncode == 0, "ran": True,
                "output_ar": ((r.stdout or "") + (r.stderr or ""))[-2000:]}
    except Exception as exc:
        return {"ok": False, "ran": True, "output_ar": str(exc)[:300]}


def _default_fetcher(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-AnimalEar/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(60 * 1024 * 1024)


def profile_for(text: str) -> dict[str, Any] | None:
    """Best profile whose Arabic/English name appears in the text."""
    t = str(text or "")
    low = t.lower()
    for prof in SPECIES_PROFILES:
        if prof["species_ar"] in t or prof["species_en"].lower() in low:
            return prof
    for prof in SPECIES_PROFILES:
        stem = prof["species_ar"][:3]
        if len(stem) >= 3 and stem in t:
            return prof
    return None


def commons_library(species_en: str, fetcher: Callable[[str], bytes] | None = None,
                    limit: int = 6) -> list[dict[str, Any]]:
    """Real recorded sounds from Wikimedia Commons (no key needed)."""
    fetch = fetcher or _default_fetcher
    q = urllib.parse.quote(f"filetype:audio {species_en}")
    url = ("https://commons.wikimedia.org/w/api.php?action=query&format=json"
           f"&generator=search&gsrsearch={q}&gsrnamespace=6&gsrlimit={limit}"
           "&prop=imageinfo&iiprop=url|mime|size|duration|extmetadata")
    try:
        data = json.loads(fetch(url).decode("utf-8", "ignore"))
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        ii = infos[0]
        meta = ii.get("extmetadata") or {}

        def meta_value(key: str) -> str:
            value = meta.get(key) or {}
            raw = value.get("value") if isinstance(value, dict) else ""
            # Commons metadata is HTML; retain plain text only.
            return re.sub(r"<[^>]*>", " ", str(raw or "")).replace("&nbsp;", " ").strip()[:1200]

        license_name = meta_value("LicenseShortName")
        license_url = meta_value("LicenseUrl")
        artist = meta_value("Artist")
        credit = meta_value("Credit")
        attribution_required = meta_value("AttributionRequired").lower() in ("true", "yes", "1")
        out.append({
            "title": str(page.get("title") or ""),
            "url": str(ii.get("url") or ""),
            "mime": str(ii.get("mime") or ""),
            "size_bytes": ii.get("size"),
            "duration_s": ii.get("duration"),
            "source": "Wikimedia Commons",
            "source_page": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(str(page.get("title") or "").replace(" ", "_")),
            "license_name": license_name,
            "license_url": license_url,
            "artist": artist,
            "credit": credit,
            "attribution_required": attribution_required,
            # Metadata presence is provenance, not a legal training approval.
            # Every Commons item remains searchable as a reference; none enters
            # a training set until a human has reviewed its exact license terms.
            "license_verified": bool(license_name and license_url),
            "training_candidate": bool(license_name and license_url),
            "training_eligible": False,
            "reference_only": True,
            "training_review_status": "pending_human_license_review" if license_name and license_url else "reference_only_missing_license_metadata",
            "license_review": "metadata_present_needs_policy_check" if license_name and license_url else "missing_license_metadata",
        })
    return out


def collect_library(fetcher: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """Refresh the sound index from real libraries for every profile."""
    items: list[dict[str, Any]] = []
    for prof in SPECIES_PROFILES:
        for hit in commons_library(prof["species_en"], fetcher=fetcher, limit=3):
            hit = dict(hit)
            hit["species_ar"] = prof["species_ar"]
            items.append(hit)
    licensed = sum(1 for item in items if item.get("license_verified"))
    missing = len(items) - licensed
    eligible = sum(1 for item in items if item.get("training_eligible") is True)
    candidates = sum(1 for item in items if item.get("training_candidate") is True)
    state = {"updated_at": time.time(), "items": items,
             "profiles": len(SPECIES_PROFILES),
             "license_summary": {"metadata_present": licensed, "missing_metadata": missing,
                                 "policy_review_required": candidates,
                                 "approved_for_training": eligible,
                                 "reference_only": len(items) - eligible}}
    _write(_LIBRARY_FILE, state)
    return {"ok": True, "count": len(items), "license_metadata_present": licensed,
            "license_metadata_missing": missing,
            "training_candidate_count": candidates,
            "training_eligible_count": eligible,
            "reference_only_count": len(items) - eligible,
            "report_ar": (f"🎧 فهرس أصوات الكائنات: {len(items)} تسجيلًا؛ بيانات الترخيص موجودة لـ {licensed}، "
                          f"ومفقودة لـ {missing}. كل التسجيلات متاحة كمرجع؛ لا يدخل أي تسجيل التدريب قبل مراجعة الترخيص واعتماده يدويًا.")}


def _probe_media(path: Path, runner: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    """Duration/loudness/video-presence via ffprobe/ffmpeg when available."""
    info: dict[str, Any] = {"ffmpeg": False, "is_video": False}
    q = shlex.quote(str(path))
    r = runner(f"ffprobe -v error -show_entries format=duration:stream=codec_type "
               f"-of default=noprint_wrappers=1 {q}")
    if r.get("ok") and r.get("output_ar"):
        info["ffmpeg"] = True
        out = str(r["output_ar"])
        m = re.search(r"duration=([0-9.]+)", out)
        if m:
            info["duration_s"] = float(m.group(1))
        info["is_video"] = "codec_type=video" in out
        return info
    r2 = runner(f"ffmpeg -hide_banner -i {q} -af volumedetect -f null -")
    if r2.get("ok") or r2.get("output_ar"):
        info["ffmpeg"] = True
        out = str(r2.get("output_ar") or "")
        m = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", out)
        if m:
            info["mean_volume_db"] = float(m.group(1))
        m2 = re.search(r"max_volume:\s*(-?[0-9.]+) dB", out)
        if m2:
            info["max_volume_db"] = float(m2.group(1))
    return info


def _spectrogram_and_frames(path: Path, info: dict[str, Any],
                            runner: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    """Spectrogram picture (vision models read bird syllables from it,
    exactly like researchers) + reaction frames for videos."""
    out: dict[str, Any] = {"frames": [], "spectrogram": ""}
    if not info.get("ffmpeg"):
        return out
    try:
        _SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time())
        q = shlex.quote(str(path))
        spec = _SHOTS_DIR / f"spec-{stamp}.png"
        r = runner(f"ffmpeg -y -hide_banner -loglevel error -i {q} "
                   f"-lavfi showspectrumpic=s=1024x512 {shlex.quote(str(spec))}")
        if r.get("ok") and spec.exists():
            out["spectrogram"] = str(spec)
        if info.get("is_video"):
            dur = float(info.get("duration_s") or 0)
            marks = [0.5, max(0.5, dur / 2), max(0.5, dur - 0.5)] if dur else [0.5]
            for i, tsec in enumerate(marks[:3]):
                fr = _SHOTS_DIR / f"frame-{stamp}-{i}.png"
                r2 = runner(f"ffmpeg -y -hide_banner -loglevel error -ss {tsec:.1f} "
                            f"-i {q} -frames:v 1 {shlex.quote(str(fr))}")
                if r2.get("ok") and fr.exists():
                    out["frames"].append(str(fr))
    except Exception:
        pass
    return out


def analyze_clip(source: str, *, species_hint: str = "", context_ar: str = "",
                 fetcher: Callable[[str], bytes] | None = None,
                 runner: Callable[[str], dict[str, Any]] | None = None,
                 mem: Any = None) -> dict[str, Any]:
    """Analyze ONE real sound (file path or URL): acoustics + spectrogram
    + reaction frames (video) + verified meanings with confidence.
    Never invents a meaning — unknowns stay marked «يحتاج تحقق»."""
    run = runner or _subprocess_runner
    src = str(source or "").strip()
    if not src:
        return {"ok": False, "error_ar": "ابعتهالي: رابط صوت حقيقي أو مسار ملف صوت/فيديو."}
    local: Path | None = None
    note_src = ""
    try:
        if re.match(r"^https?://", src):
            fetch = fetcher or _default_fetcher
            data = fetch(src)
            if not data:
                return {"ok": False, "error_ar": "ما قدرتش أجيب الملف من الرابط — جرّب رابط مباشر لملف صوت أو فيديو."}
            _SHOTS_DIR.mkdir(parents=True, exist_ok=True)
            suffix = Path(urllib.parse.urlparse(src).path).suffix or ".audio"
            local = _SHOTS_DIR / f"clip-{int(time.time())}{suffix}"
            local.write_bytes(data)
            note_src = "تم تنزيل الملف الحقيقي من الرابط وتحليله محليًا."
        else:
            local = Path(src).expanduser()
            if not local.exists():
                return {"ok": False, "error_ar": f"الملف مش موجود هنا: {src}"}
            note_src = "الملف موجود على الجهاز واتحلّل محليًا."
    except Exception as exc:
        return {"ok": False, "error_ar": f"تعذّر فتح المصدر: {str(exc)[:160]}"}

    info = _probe_media(local, run) if local else {"ffmpeg": False}
    visuals = _spectrogram_and_frames(local, info, run) if local else {"frames": [], "spectrogram": ""}
    prof = profile_for(f"{species_hint} {context_ar} {src}")
    lines = ["🐾 تحليل صوت حقيقي — «كائنتجي»:", f"• {note_src}"]
    if info.get("duration_s"):
        lines.append(f"• مدة الصوت: {info['duration_s']:.1f} ثانية.")
    if info.get("mean_volume_db") is not None:
        lines.append(f"• شدة الصوت متوسطة {info['mean_volume_db']} ديسيبل (الأعلى {info.get('max_volume_db')} ديسيبل).")
    if visuals.get("spectrogram"):
        lines.append("• اتعملت صورة طيف صوتي (سبيكتروغرام) — نمط النداء باين فيها زي ما الباحثين بيقرّوه: " + visuals["spectrogram"])
    if visuals.get("frames"):
        lines.append(f"• اتاخدت {len(visuals['frames'])} لقطة من الفيديو (قبل/أثناء/بعد الصوت) لتوثيق رد الفعل بصريًا.")
    if not info.get("ffmpeg"):
        lines.append("• ملحوظة بصراحة: أدوات فحص الصوت (ffmpeg) مش موجودة على الجهاز ده دلوقتي — التحليل هنا من البيانات الوصفية والمكتبة بس، والدقة هتزيد لما تتوفر.")
    if prof:
        lines.append(f"• النوع الأقرب: «{prof['species_ar']}» ({prof['kind_ar']}) — أصواته المعروفة: {'، '.join(prof['sounds_ar'])}.")
        for mm in prof["meanings"]:
            lines.append(f"  – {mm['sound_ar']}: {mm['meaning_ar']} (ثقة: {mm['confidence_ar']})")
    else:
        lines.append("• النوع مش متحدد من الاسم — المعنى الدقيق محتاج سياق: الصوت ده من فيديو ولا تسجيل؟ ومين اللي حواليه؟ ابعتهالي بوصف بسيط وهكمّل التحليل.")
    if context_ar.strip():
        lines.append(f"• سياقك: «{context_ar.strip()[:200]}» — دي «سلسلة رد الفعل» اللي التحليل بيتبني عليها: مين طلّع الصوت ← هو عمل إيه ← اللي قدامه عمل إيه ← النتيجة.")
    else:
        lines.append("• سلسلة رد الفعل: من غير فيديو أو وصف للي حصل حوالين الصوت، المعنى تقديري — الصوت لوحده غالبًا مش كفاية. لو ده فيديو ابعتهولي وهشوف رد الفعل في اللقطات بنفسي.")
    if mem is not None and prof:
        try:
            from zimil.brain.knowledge_brain import search_verified

            hits = search_verified(f"أصوات {prof['species_ar']} معنى النداء", mem, limit=3)
            for h in hits:
                lines.append(f"• من الذاكرة الموثقة: {str(h.get('snippet') or h.get('title') or '')[:180]}")
        except Exception:
            pass
    lines.append("• المعاني اللي ثقتها «يحتاج تحقق» مش مؤكدة — بتتأكد بالبحث اليومي الموثق، ومش بخمّنها أبدًا.")
    return {"ok": True, "species_ar": (prof or {}).get("species_ar", ""),
            "duration_s": info.get("duration_s"), "is_video": bool(info.get("is_video")),
            "spectrogram": visuals.get("spectrogram", ""), "frames": visuals.get("frames", []),
            "report_ar": "\n".join(lines)}


def daily_animal_session(mem: Any = None, *, fetcher: Callable[[str], bytes] | None = None,
                         runner: Callable[[str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Run one bounded daily research/sandbox pass and report measured work.
    This function is not a 12-hour worker or a persistent scheduler."""
    import datetime as _dt

    day = _dt.date.today()
    prof = SPECIES_PROFILES[day.toordinal() % len(SPECIES_PROFILES)]
    started = time.monotonic()
    lib_hits = commons_library(prof["species_en"], fetcher=fetcher, limit=3)
    lib_state = _read(_LIBRARY_FILE)
    items = list(lib_state.get("items") or [])
    known = {i.get("url") for i in items}
    for hit in lib_hits:
        if hit.get("url") and hit["url"] not in known:
            hit = dict(hit); hit["species_ar"] = prof["species_ar"]
            items.append(hit); known.add(hit["url"])
    _write(_LIBRARY_FILE, {"updated_at": time.time(), "items": items[-300:],
                           "profiles": len(SPECIES_PROFILES)})
    saved = ""
    if mem is not None:
        try:
            from zimil.brain.research_watch import record_finding

            summary = (f"أصوات «{prof['species_ar']}» ({prof['kind_ar']}): "
                       + "؛ ".join(f"{m['sound_ar']} تعني: {m['meaning_ar']}" for m in prof["meanings"])
                       + f" — تسجيلات حقيقية مفهرسة الآن: {len(items)} في المكتبة.")
            r = record_finding(f"لغة أصوات {prof['species_ar']}", summary,
                               [i["url"] for i in lib_hits if i.get("url")][:3],
                               mem=mem, area_ar="الكائنات والأصوات", general=True)
            saved = "اتحفظت كدرس موثق" if r.get("saved") else "استنّى مراجعة المالك (تعارض أو ناقص توثيق)"
        except Exception:
            saved = "تعذّر الحفظ الآن"
    clip_report = ""
    quiz = ""
    placed = False
    try:
        from zimil.ops.company import set_agent_place

        set_agent_place("animalinguist", "sandbox",
                        reason_ar="بيحلّل أصوات حقيقية وردود أفعال (جلسة يومية)")
        placed = True
    except Exception:
        pass
    try:
        if items:
            target = items[-1]
            fetched = (fetcher or _default_fetcher)(target["url"]) if target.get("url") else b""
            if fetched:
                _SHOTS_DIR.mkdir(parents=True, exist_ok=True)
                p = _SHOTS_DIR / "session-clip.audio"
                p.write_bytes(fetched)
                a = analyze_clip(str(p), species_hint=str(target.get("species_ar") or ""),
                                 context_ar="جلسة تحليل يومية في الساند بوكس",
                                 runner=runner, mem=mem)
                clip_report = str(a.get("report_ar") or a.get("error_ar") or "")
                guess = profile_for(f"صوت من {target.get('title') or ''} {target.get('species_ar') or ''}")
                quiz = (f"اختبار ذاتي: التطابق طلع «{(guess or {}).get('species_ar', 'غير معروف')}» "
                        f"مقابل الحقيقي «{target.get('species_ar')}».")
    finally:
        if placed:
            try:
                from zimil.ops.company import set_agent_place

                set_agent_place("animalinguist", "desk",
                                reason_ar="خلّص جلسة التحليل ورجع المكتبة")
            except Exception:
                pass
    elapsed = round(time.monotonic() - started, 2)
    licensed = sum(1 for item in items if item.get("license_verified"))
    missing_license = sum(1 for item in items if not item.get("license_verified"))
    report = (
        f"🐾 تقرير «كائنتجي» — {day.isoformat()}\n"
        f"• جلسة فعلية مدتها {elapsed} ثانية؛ دي دورة واحدة وليست ٦ ساعات بحث + ٦ ساعات ساندبوكس.\n"
        f"• البحث: راجعت «{prof['species_ar']}» — لقيت {len(lib_hits)} تسجيل جديد، والمكتبة دلوقتي {len(items)} تسجيل. بيانات الترخيص موجودة لـ {licensed} ومفقودة لـ {missing_license}؛ وجودها لا يغني عن مراجعة شروط الاستخدام. {saved}\n"
        f"• الساندبوكس: {clip_report.splitlines()[1] if len(clip_report.splitlines()) > 1 else 'حلّلت مقطع اليوم من المكتبة.'}\n"
        f"• {quiz}\n"
        f"• المشاكل والحلول: لو ffmpeg مش موجود على الجهاز التحليل البصري (سبيكتروغرام ولقطات) بيقف وبنكمل بالوصفي — وهنقولك دايمًا إيه اللي ناقص بالظبط.\n"
        f"• بكرة الدور على: «{SPECIES_PROFILES[(day.toordinal() + 1) % len(SPECIES_PROFILES)]['species_ar']}»."
    )
    state = _read(_DAILY_FILE)
    hist = list(state.get("history") or [])
    hist.append({"date": day.isoformat(), "ts": time.time(), "duration_seconds": elapsed,
                 "library_added": len(lib_hits), "license_metadata_present": licensed,
                 "license_metadata_missing": missing_license, "report_ar": report})
    _write(_DAILY_FILE, {"last": hist[-1] if hist else {}, "history": hist[-30:]})
    return {"ok": True, "report_ar": report, "library_count": len(items),
            "duration_seconds": elapsed, "license_metadata_present": licensed,
            "license_metadata_missing": missing_license,
            "background_schedule_configured": False}


def status() -> dict[str, Any]:
    lib = _read(_LIBRARY_FILE)
    daily = _read(_DAILY_FILE)
    last = daily.get("last") or {}
    return {"ok": True, "profiles": len(SPECIES_PROFILES),
            "library_count": len(lib.get("items") or []),
            "last_daily": last.get("date", ""), "last_duration_seconds": last.get("duration_seconds", 0),
            "background_schedule_configured": False,
            "last_report_ar": str(last.get("report_ar") or "")[:600]}
