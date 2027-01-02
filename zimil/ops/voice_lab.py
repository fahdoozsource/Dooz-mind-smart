"""Record 38: Egyptian own-voice lab (phase 2 preparation, owner-gated).

The honest free-on-phone path, split into what CAN run on the phone now and
what needs owner review + bigger compute:
- NOW (phone): prepare a licensed training manifest (wav + transcript
  pairs) with a basic audio screen plus separate owner attestations for
  rights, audio quality and transcript accuracy; build the Egyptian lexicon
  (word → pronunciation → meaning), and run LOCAL Piper offline once a model exists
  in data/voice_lab/models/ (inference is light and phone-friendly).
- REVIEW-GATED (not executed here): training/fine-tuning a brand-new voice
  model needs a GPU-class machine and licensed recordings (never cloned
  from real people). This module prepares everything and reports readiness;
  the actual training run stays an explicit owner decision.

Nothing here downloads media or voices from the internet on its own.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import time
import wave
from pathlib import Path
from typing import Any

from zimil.core import config
from zimil.core.router_text_utils import atomic_write_json, atomic_write_text

VOICE_POLICY = (
    "سياسة صوت زميل: يُبنى صوت النطق الخاص بزميل من الصفر كهوية صوتية اصطناعية مستقلة، "
    "ولا يُنسخ أو يُستنسخ أو يُحوّل صوت المالك أو أي مستخدم أو أي شخص حقيقي إلى صوت زميل. "
    "ممنوع منعاً باتاً تقليد أو انتحال صوت أي شخص. "
    "بصمة المتحدث والتحقق من هوية المالك مسار أمني منفصل تماماً ولا تُستخدم بياناته لتدريب صوت النطق. "
    "يُدرّب نموذج النطق على بيانات متعددة المتحدثين ومرخّصة بوضوح لهذا الغرض، "
    "مع تصميم خصائص صوتية أصلية ومراجعة التشابه قبل اعتماد كل إصدار؛ لا ندّعي ضمان التفرد المطلق "
    "من دون اختبار مقارن موثق. تُحفظ حقوق المصادر والموافقات والنصوص وجودة المقاطع وسجل كل إصدار، "
    "ولا تُرسل بيانات التدريب إلى مزود خارجي. لا يبدأ تدريب فعلي أو نشر نموذج إلا بموافقة المالك."
)


def voice_lab_dir(base_dir: Path | None = None) -> Path:
    root = Path(base_dir).resolve() if base_dir is not None else config.DATA_DIR
    return root / "voice_lab"


def _models_dir(base: Path) -> Path:
    return voice_lab_dir(base) / "models"


def _manifest_path(base: Path) -> Path:
    return voice_lab_dir(base) / "manifest.jsonl"


def _lexicon_path(base: Path) -> Path:
    return voice_lab_dir(base) / "lexicon.json"


def _wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 0
            return round(frames / rate, 2) if rate else 0.0
    except Exception:
        return 0.0


def _wav_quality(path: Path) -> dict[str, Any]:
    """Conservative PCM screen; it cannot identify speakers or prove transcript accuracy."""
    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            width = wf.getsampwidth()
            rate = wf.getframerate()
            frames = wf.getnframes()
            duration = frames / float(rate or 1)
            if wf.getcomptype() != "NONE" or width != 2 or channels not in (1, 2):
                return {"passed": False, "reasons": ["unsupported_pcm_format"], "duration_s": round(duration, 2)}
            if rate < 8000 or rate > 48000:
                return {"passed": False, "reasons": ["sample_rate_out_of_range"], "duration_s": round(duration, 2)}
            if duration < 0.5 or duration > 15.0:
                return {"passed": False, "reasons": ["segment_duration_out_of_range"], "duration_s": round(duration, 2)}
            raw = wf.readframes(frames)
        count = len(raw) // 2
        if count <= 0:
            return {"passed": False, "reasons": ["empty_audio"], "duration_s": round(duration, 2)}
        samples = struct.unpack("<" + ("h" * count), raw[: count * 2])
        normalized = [value / 32768.0 for value in samples]
        rms = math.sqrt(sum(value * value for value in normalized) / count)
        peak = max(abs(value) for value in normalized)
        clipped = sum(1 for value in samples if abs(value) >= 32700) / count
        window = max(1, int(rate * channels * 0.02))
        active = 0
        windows = 0
        for start in range(0, count, window):
            segment = normalized[start : start + window]
            if not segment:
                continue
            windows += 1
            segment_rms = math.sqrt(sum(value * value for value in segment) / len(segment))
            if segment_rms >= 0.012:
                active += 1
        active_ratio = active / max(1, windows)
        reasons = []
        if rms < 0.006 or peak < 0.025:
            reasons.append("too_quiet_or_silent")
        if active_ratio < 0.12:
            reasons.append("insufficient_active_audio")
        if clipped > 0.01:
            reasons.append("clipping_detected")
        return {
            "passed": not reasons,
            "reasons": reasons,
            "duration_s": round(duration, 2),
            "rms": round(rms, 5),
            "peak": round(peak, 5),
            "active_ratio": round(active_ratio, 3),
            "clipped_ratio": round(clipped, 4),
            "manual_review_required": True,
            "limitations": ["screening does not prove clear speech, single speaker, or transcript accuracy"],
        }
    except (OSError, ValueError, EOFError, struct.error, wave.Error):
        return {"passed": False, "reasons": ["unreadable_wav"]}


def _read_manifest(base: Path) -> list[dict[str, Any]]:
    p = _manifest_path(base)
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return out


def _read_lexicon(base: Path) -> dict[str, Any]:
    p = _lexicon_path(base)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def voice_lab_status(base_dir: Path | None = None) -> dict[str, Any]:
    """Readiness report: piper binary, local model files, dataset size,
    lexicon size, and the free phone path + the review-gated training plan."""
    base = Path(base_dir).resolve() if base_dir is not None else config.DATA_DIR
    models = sorted(_models_dir(base).glob("*.onnx")) if _models_dir(base).exists() else []
    manifest = _read_manifest(base)
    # Re-measure audio from files; never trust seconds copied into JSONL.
    measured_seconds = 0.0
    valid_audio = 0
    missing_audio = 0
    licensed_seconds = 0.0
    transcript_chars = 0
    quality_rejected = 0
    awaiting_manual_review = 0
    for item in manifest:
        rel = str(item.get("audio") or "")
        target = (voice_lab_dir(base) / rel).resolve()
        if voice_lab_dir(base).resolve() not in target.parents or not target.is_file():
            missing_audio += 1
            continue
        quality = _wav_quality(target)
        seconds = float(quality.get("duration_s") or _wav_seconds(target))
        if seconds <= 0:
            missing_audio += 1
            continue
        valid_audio += 1
        measured_seconds += seconds
        transcript_chars += len(str(item.get("text") or "").strip())
        if not quality.get("passed"):
            quality_rejected += 1
        elif not (
            item.get("quality_approved") is True
            and item.get("transcript_verified") is True
            and str(item.get("reviewer") or "").strip()
        ):
            awaiting_manual_review += 1
        if (
            item.get("license") and item.get("source")
            and item.get("consent") is True and item.get("rights_verified") is True
            and quality.get("passed") and item.get("quality_approved") is True
            and item.get("transcript_verified") is True
            and str(item.get("reviewer") or "").strip()
        ):
            licensed_seconds += seconds
    total_seconds = round(measured_seconds, 1)
    licensed_seconds = round(licensed_seconds, 1)
    lexicon = _read_lexicon(base)
    piper = shutil.which("piper")
    try:
        from zimil.voice.local_piper import local_piper_status

        local_status = local_piper_status()
    except Exception as exc:
        local_status = {"available": False, "engine": "piper", "reason": str(exc)[:180]}
    readiness = (30 if piper else 0) + (35 if models else 0) + (20 if len(manifest) >= 50 else 8 if manifest else 0) + (15 if lexicon else 0)
    steps = [
        "1) على الهاتف دلوقتي: ثبّت Piper (محرك نطق محلي خفيف): pkg install -y piper-tts أو pip install piper-tts.",
        "2) نزّل نموذج صوت عربي من piper voices (ملف .onnx + .onnx.json) وحطه في data/voice_lab/models/ — التشغيل المحلي بيشتغل فوراً.",
        "3) جهّز ملفات WAV والنص عبر voice_lab action=prepare؛ يلزم إثبات مصدر/ترخيص وموافقة المتحدث، ثم اعتماد المالك لجودة الصوت ومطابقة النص بعد الاستماع. فحص الصوت الآلي لا يثبت وحده وضوح الكلام أو عدد المتحدثين.",
        "4) ابنِ المعجم المصري (action=lexicon_add): الكلمة + النطق + المعنى — زميل بيستخدمه في النطق الصحيح ولمّا يسمع كلمات جديدة.",
        "5) بعد الاكتمال (مراجعة المالك أولاً): تدريب/ضبط نموذج صوت خاص بيحتاج جهاز GPU — الانضباط: ممنوع تقليد أي شخص حقيقي، وبيانات مرخّصة بس.",
    ]
    return {
        "ok": True,
        "piper_installed": bool(piper),
        "piper_path": piper or "",
        "local_models": [str(m.name) for m in models],
        "manifest_pairs": len(manifest),
        "manifest_audio_seconds": total_seconds,
        "manifest_valid_audio_files": valid_audio,
        "manifest_missing_or_invalid_audio": missing_audio,
        "quality_rejected_audio_files": quality_rejected,
        "awaiting_manual_quality_review": awaiting_manual_review,
        "licensed_consent_audio_seconds": licensed_seconds,
        "transcript_characters": transcript_chars,
        "lexicon_words": len(lexicon),
        "readiness_pct": int(readiness),
        "readiness_pct_note": "تقدير تجهيز تقني فقط، وليس نسبة اكتمال أو جودة الصوت المتدرّب.",
        "local_piper": local_status,
        "local_inference_ready": bool(local_status.get("available")),
        "custom_voice_training_ready": False,
        "custom_voice_training_note": "وجود بصمة المتحدث أو 120 دقيقة لا يعني تدريب صوت ناطق. تدريب صوت زميل الأصلي يحتاج بيانات مرخّصة وموافقة صريحة ومرحلة تدريب GPU منفصلة.",
        "workflow_steps": steps,
        "verdict": (
            "✅ جاهز للنطق المحلي بصوت النموذج الموجود (Piper على الهاتف)." if (piper and models)
            else "التشغيل المحلي ناقصه خطوة أو اتنين (Piper و/أو ملف نموذج) — الخطوات بالأعلى."
        ),
        "note": "التدريب الكامل لصوت جديد خاص بيحتاج قرار المالك وبيانات مرخّصة وجهاز GPU — المعمل بيجهّز كل حاجة ومش بيقّلد أشخاص حقيقيين أبداً.",
        "voice_policy": VOICE_POLICY,
    }


def prepare_manifest(pairs: list[dict[str, Any]], base_dir: Path | None = None) -> dict[str, Any]:
    """Append validated {audio, text} pairs (wav files inside the lab dir)
    to the training manifest. Paths outside voice_lab/ are refused."""
    base = Path(base_dir).resolve() if base_dir is not None else config.DATA_DIR
    lab = voice_lab_dir(base)
    lab.mkdir(parents=True, exist_ok=True)
    existing = _read_manifest(base)
    seen = {str(m.get("audio") or "") for m in existing}
    added = 0
    skipped: list[str] = []
    new_lines: list[str] = []
    for pair in pairs or []:
        if not isinstance(pair, dict):
            continue
        audio_rel = str(pair.get("audio") or "").strip()
        text = str(pair.get("text") or "").strip()
        if not audio_rel or not text:
            skipped.append("pair ناقص صوت/نص")
            continue
        target = (lab / audio_rel).resolve()
        if lab.resolve() not in target.parents and target != lab.resolve():
            skipped.append(f"خارج المعمل: {audio_rel}")
            continue
        if not target.exists() or target.suffix.lower() != ".wav":
            skipped.append(f"مش موجود أو مش wav: {audio_rel}")
            continue
        if audio_rel in seen:
            skipped.append(f"مكرر: {audio_rel}")
            continue
        seen.add(audio_rel)
        license_name = str(pair.get("license") or "").strip()[:160]
        source = str(pair.get("source") or "").strip()[:300]
        consent = pair.get("consent") is True
        quality = _wav_quality(target)
        reviewer = str(pair.get("reviewer") or "").strip()[:100]
        quality_approved = pair.get("quality_approved") is True and bool(reviewer)
        transcript_verified = pair.get("transcript_verified") is True and bool(reviewer)
        rights_verified = pair.get("rights_verified") is True and bool(license_name and source and reviewer)
        new_lines.append(json.dumps({
            "audio": audio_rel, "text": text[:500],
            "seconds": _wav_seconds(target), "source": source,
            "license": license_name, "consent": consent,
            "rights_verified": rights_verified,
            "quality_screen": quality,
            "quality_approved": quality_approved,
            "transcript_verified": transcript_verified,
            "reviewer": reviewer,
            "training_eligible": bool(
                license_name and source and consent and rights_verified
                and quality.get("passed") and quality_approved and transcript_verified
            ),
            "added_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }, ensure_ascii=False))
        added += 1
    if new_lines:
        mp = _manifest_path(base)
        prev = mp.read_text(encoding="utf-8") if mp.exists() else ""
        atomic_write_text(mp, prev + "\n".join(new_lines) + "\n")
    return {"ok": True, "added": added, "skipped": skipped, "manifest_pairs": len(_read_manifest(base))}


def add_lexicon_entry(word: str, pronunciation: str, meaning: str, base_dir: Path | None = None) -> dict[str, Any]:
    """Add/update one Egyptian lexicon entry (word → pronunciation/meaning)."""
    base = Path(base_dir).resolve() if base_dir is not None else config.DATA_DIR
    w = str(word or "").strip()[:80]
    if not w:
        return {"ok": False, "error": "الكلمة مطلوبة."}
    lex = _read_lexicon(base)
    lex[w] = {
        "pronunciation": str(pronunciation or "").strip()[:160],
        "meaning": str(meaning or "").strip()[:240],
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    voice_lab_dir(base).mkdir(parents=True, exist_ok=True)
    atomic_write_json(_lexicon_path(base), lex)
    return {"ok": True, "word": w, "lexicon_words": len(lex)}
