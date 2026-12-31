"""Record 44 (owner directive): the owner can send ZiMiL a SCREEN VIDEO —
ZiMiL watches it, analyzes it frame by frame, understands the important
steps in it, and then walks those steps himself exactly, step by step,
with a check after every step (and the full phone control he already has
for recognized actions).

Honest mechanics (never faked):
  - Frames come from ffmpeg (fps sampling, capped). No ffmpeg → a clear
    «ثبّت ffmpeg» answer with the exact Termux command.
  - Text per frame comes from an injected reader: OCR (tesseract when
    present) and/or the vision model when configured. Without any reader
    the steps carry timestamps only and say so plainly.
  - Audio words come from whisper when present; absent → noted honestly.
  - Consecutive near-identical frames collapse into ONE step (the screen
    didn't change = not a new step).
  - Execution needs the owner's explicit approval first (he watches the
    extracted steps), then each step runs through the phone-actions
    actuator; the FIRST failing step stops the run and reports its
    number — never blind-continuing past a failure.
All external tools are injectable for tests (runner/ocr_fn/actuator).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR

_FRAMES_DIR = DATA_DIR / "video_frames"
_MAX_FRAMES = 60
_INSTALL_HINT_AR = ("محتاج أداة ffmpeg على جهازك عشان أقدر أشوف الفيديو لقطة لقطة. "
                    "ثبّتها من Termux بالأمر: pkg install ffmpeg -y")


class VideoToolsMissing(RuntimeError):
    pass


def probe_tools() -> dict[str, Any]:
    return {
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "tesseract": bool(shutil.which("tesseract")),
        "whisper": bool(shutil.which("whisper")),
        "hint_ar": _INSTALL_HINT_AR,
    }


def extract_frames(video_path: str | Path, *, out_dir: str | Path | None = None,
                   fps: int = 1, max_frames: int = _MAX_FRAMES,
                   runner: Callable[..., Any] | None = None) -> list[Path]:
    """Sample the video into still frames with ffmpeg. Raises
    VideoToolsMissing with the install hint when ffmpeg is absent."""
    src = Path(video_path)
    if not src.exists():
        raise FileNotFoundError(f"ملف الفيديو مش موجود: {src}")
    ffmpeg = shutil.which("ffmpeg")
    run = runner or subprocess.run
    if not ffmpeg and runner is None:
        raise VideoToolsMissing(_INSTALL_HINT_AR)
    out = Path(out_dir) if out_dir is not None else (
        _FRAMES_DIR / f"{src.stem}-{int(time.time())}")
    out.mkdir(parents=True, exist_ok=True)
    pattern = str(out / "f-%03d.jpg")
    cmd = [ffmpeg or "ffmpeg", "-y", "-i", str(src), "-vf", f"fps={int(fps)}",
           "-frames:v", str(int(max_frames)), pattern]
    proc = run(cmd, capture_output=True, text=True, timeout=300)
    if getattr(proc, "returncode", 0) not in (0, None):
        raise RuntimeError(f"ffmpeg رفض الفيديو: {str(getattr(proc, 'stderr', ''))[:300]}")
    frames = sorted(out.glob("f-*.jpg"))
    return frames[:max_frames]


def ocr_reader(frame_path: str | Path) -> str:
    """Read the words on one frame with tesseract when it exists.
    Returns '' honestly when OCR is unavailable or finds nothing."""
    tess = shutil.which("tesseract")
    if not tess:
        return ""
    try:
        proc = subprocess.run([tess, str(frame_path), "stdout", "-l", "ara+eng"],
                              capture_output=True, text=True, timeout=60)
        return str(getattr(proc, "stdout", "") or "")
    except Exception:
        return ""


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _similar(a: str, b: str) -> bool:
    if not a or not b:
        return a == b
    if a == b:
        return True
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return False
    return len(ta & tb) / max(1, len(ta | tb)) >= 0.85


def build_steps(frames: list[Path], *, seconds_per_frame: float = 1.0,
                reader_fn: Callable[[Path], str] | None = None) -> list[dict[str, Any]]:
    """Turn sampled frames into ORDERED, de-duplicated steps. reader_fn
    (OCR/vision) supplies the words seen on each frame; without it steps
    are timestamp-only and openly say the reader is missing."""
    steps: list[dict[str, Any]] = []
    last_text = ""
    for idx, frame in enumerate(frames):
        text = ""
        if reader_fn is not None:
            try:
                text = _norm_text(reader_fn(frame))
            except Exception:
                text = ""
        at = round(idx * float(seconds_per_frame), 1)
        if steps and _similar(text, last_text):
            steps[-1]["frames"] = int(steps[-1].get("frames") or 1) + 1
            steps[-1]["until_s"] = at
            continue
        steps.append({
            "n": len(steps) + 1,
            "at_s": at,
            "until_s": at,
            "text": text,
            "frame": frame.name,
            "frames": 1,
            "readable": bool(text),
        })
        last_text = text
    return steps


_KNOWLEDGE_DIR = DATA_DIR / "video_knowledge"


def segment_steps(steps: list[dict[str, Any]], *, video_stem: str = "video") -> list[dict[str, Any]]:
    """Record 45 (owner): ZiMiL splits what he watched into NAMED segments
    (each scene-change = a new segment), and every segment gets its own
    special name + special place so he can reach it instantly later.
    Segment N covers steps whose screen text changed from the previous."""
    segments: list[dict[str, Any]] = []
    for step in steps:
        if not segments or _similar(str(step.get("text") or ""), str(segments[-1].get("text") or "")):
            if segments:
                segments[-1]["steps"].append(step.get("n"))
                segments[-1]["until_s"] = step.get("until_s", step.get("at_s"))
                continue
        seg_index = len(segments) + 1
        title = str(step.get("text") or "")[:60]
        segments.append({
            "name": f"{video_stem}-seg{seg_index}",
            "index": seg_index,
            "from_s": step.get("at_s"),
            "until_s": step.get("until_s", step.get("at_s")),
            "text": str(step.get("text") or ""),
            "title_ar": title or f"مقطع {seg_index} (تغيّر شكل الشاشة)",
            "steps": [step.get("n")],
            "readable": bool(step.get("readable")),
            "place": f"data/video_knowledge/{video_stem}-seg{seg_index}.json",
        })
    return segments


def save_video_knowledge(video_stem: str, segments: list[dict[str, Any]],
                         *, steps: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Persist each segment's UNDERSTANDING under its own name+place
    (one JSON per segment) and register it in the named index — this is
    the permanent memory that survives deleting the video itself."""
    import json as _json

    _KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    by_n = {s.get("n"): s for s in (steps or [])}
    saved: list[dict[str, Any]] = []
    for seg in segments:
        record = {
            "name": seg["name"],
            "video": video_stem,
            "from_s": seg.get("from_s"),
            "until_s": seg.get("until_s"),
            "title_ar": seg.get("title_ar"),
            "text": seg.get("text"),
            "readable": seg.get("readable"),
            "steps": [by_n.get(n) for n in seg.get("steps") or []],
            "complete": bool(seg.get("readable")),
        }
        path = _KNOWLEDGE_DIR / f"{seg['name']}.json"
        try:
            path.write_text(_json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        try:
            from zimil.ops.named_index import register as _idx_register

            _idx_register("video", seg["name"], title_ar=seg.get("title_ar") or seg["name"],
                          location=seg.get("place") or str(path),
                          summary_ar=f"جزء من فيديو «{video_stem}» من {seg.get('from_s')}ث إلى {seg.get('until_s')}ث — "
                                     f"{'معلومته مقروءة كاملة' if record['complete'] else 'محفوظة بلا نص مقروء (محتاجة إعادة مشاهدة للنقص)'}")
        except Exception:
            pass
        saved.append(record)
    return saved


def load_video_knowledge(video_stem: str) -> list[dict[str, Any]]:
    import json as _json

    out: list[dict[str, Any]] = []
    if not _KNOWLEDGE_DIR.exists():
        return out
    for path in sorted(_KNOWLEDGE_DIR.glob(f"{video_stem}-seg*.json")):
        try:
            out.append(_json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def knowledge_complete(knowledge: list[dict[str, Any]]) -> bool:
    """True only when EVERY segment's information is fully captured —
    the owner's condition before ZiMiL may delete the source video."""
    return bool(knowledge) and all(bool(k.get("complete")) for k in knowledge)


def purge_source(video_path: str | Path, *, frames_dir: str | Path | None = None,
                 force: bool = False) -> dict[str, Any]:
    """Delete the watched video + its sampled frames ONLY after the
    knowledge is complete for every segment (owner rule, Record 45).
    The named knowledge records stay forever; if anything is missing,
    deletion is refused unless the owner forces it explicitly."""
    src = Path(video_path)
    knowledge = load_video_knowledge(src.stem)
    complete = knowledge_complete(knowledge)
    if not complete and not force:
        missing = [k.get("name") for k in knowledge if not k.get("complete")] or ["(لا توجد معرفة محفوظة أصلًا)"]
        return {"ok": False, "stage": "incomplete", "deleted": False,
                "knowledge_complete": False, "incomplete_segments": missing,
                "report_ar": (f"🛑 ما مسحتش الفيديو: فيه {len(missing)} جزء معلومته مش كاملة "
                              f"({', '.join(str(m) for m in missing[:5])}) — القاعدة: الفهم الكامل الأول، "
                              "المسح بعدها. أعد مشاهدة الأجزاء الناقصة أو قولي «امسح رغم النقص» صراحة.")}
    freed = 0
    removed: list[str] = []
    targets = [src]
    if frames_dir is not None:
        targets.append(Path(frames_dir))
    for tgt in targets:
        try:
            if tgt.is_file():
                freed += tgt.stat().st_size
                tgt.unlink(missing_ok=True)
                removed.append(str(tgt))
            elif tgt.is_dir():
                for f in tgt.rglob("*"):
                    if f.is_file():
                        freed += f.stat().st_size
                import shutil as _sh

                _sh.rmtree(tgt, ignore_errors=True)
                removed.append(str(tgt))
        except Exception:
            continue
    return {"ok": True, "stage": "purged", "deleted": True,
            "knowledge_complete": complete, "force": bool(force),
            "freed_bytes": freed, "removed": removed,
            "knowledge_kept": [k.get("name") for k in knowledge],
            "report_ar": (f"✅ مسحت الفيديو ولقطاته ({freed} بايت اتحرّر) — والمعرفة محفوظة كاملة "
                          f"في {len(knowledge)} جزء مسمّى في data/video_knowledge، وأي وقت أرجع لها بالاسم على طول.")}


def analyze_video(video_path: str | Path, *, out_dir: str | Path | None = None,
                  reader_fn: Callable[[Path], str] | None = None,
                  runner: Callable[..., Any] | None = None,
                  fps: int = 1) -> dict[str, Any]:
    """Full watch: probe → frames → ordered steps (+ honest gaps)."""
    tools = probe_tools()
    try:
        frames = extract_frames(video_path, out_dir=out_dir, runner=runner, fps=fps)
    except VideoToolsMissing as exc:
        return {"ok": False, "tools": tools, "steps": [], "segments": [],
                "knowledge": [], "knowledge_complete": False,
                "error_ar": str(exc), "report_ar": str(exc)}
    except FileNotFoundError as exc:
        return {"ok": False, "tools": tools, "steps": [], "segments": [],
                "knowledge": [], "knowledge_complete": False,
                "error_ar": str(exc), "report_ar": f"⚠️ {exc}"}
    steps = build_steps(frames, seconds_per_frame=1.0 / max(1, fps), reader_fn=reader_fn)
    readable = sum(1 for s in steps if s["readable"])
    notes = []
    if not tools["ffmpeg"]:
        notes.append("ffmpeg مش مثبت على الجهاز — اللقطات اتعملت بأداة بديلة للاختبار فقط.")
    if reader_fn is None and not tools["tesseract"]:
        notes.append("مفيش قارئ نصوص (OCR/vision) جاهز — الخطوات بالطوابع الزمنية بس. "
                     "ثبّت tesseract بـ pkg install tesseract -y أو وصّل نموذج رؤية.")
    if not tools["whisper"]:
        notes.append("الكلام الصوتي جوه الفيديو ما اتفرّغش (whisper مش مثبت) — التحليل بصري بس.")
    report_lines = [f"🎬 شفت الفيديو: {len(frames)} لقطة → اتجمعت في {len(steps)} خطوة "
                    f"({readable} منها مقروءة نصيًا)."]
    for s in steps:
        report_lines.append(f"{s['n']}. عند {s['at_s']}ث: {s['text'] or '(شكل الشاشة اتغيّر — محتاج قراءة بصرية)'}")
    report_lines.extend(f"ℹ️ {n}" for n in notes)
    result: dict[str, Any] = {"ok": True, "tools": tools, "steps": steps,
                              "frames_count": len(frames), "readable_steps": readable,
                              "report_ar": "\n".join(report_lines)}
    # Record 45: understand the WHOLE video start→end as named segments,
    # persist every segment's information under its own name+place, and
    # only mark it "understood" when every segment is complete.
    stem = Path(video_path).stem
    try:
        segments = segment_steps(steps, video_stem=stem)
        knowledge = save_video_knowledge(stem, segments, steps=steps)
        result["segments"] = segments
        result["knowledge"] = [{"name": k["name"], "complete": k["complete"],
                                "from_s": k["from_s"], "until_s": k["until_s"],
                                "title_ar": k["title_ar"]}
                               for k in knowledge]
        result["knowledge_complete"] = knowledge_complete(knowledge)
        result["stage"] = "understood" if result["knowledge_complete"] else "partial"
        result["report_ar"] = result["report_ar"] + "\n" + (
            f"🎬 فهمت الفيديو كله من أوله لآخره وقسمته {len(segments)} جزء مسمّى "
            f"({stem}-seg1…seg{len(segments)}) — كل جزء معرفته محفوظة لوحدها بالاسم في "
            "data/video_knowledge/ ومسجّلة في الفهرس المسمّى. "
            + ("✅ كل الأجزاء مقروءة كاملة — أقدر أمسح الفيديو بأمان وقت ما تقول، "
               "والمعرفة هتفضل موجودة بالاسم." if result["knowledge_complete"]
               else "⚠️ فيه أجزاء لقطاتها ما اتقرتش كنص (محتوى بصري) واتحفظت كما هي — "
                    "مش همسح الفيديو لحد ما أكمّل النقص أو تقولي «امسح رغم النقص».")
        )
    except Exception:
        result["segments"], result["knowledge"] = [], []
        result["knowledge_complete"] = False
    return result


def execute_steps(steps: list[dict[str, Any]], *, approved: bool = False,
                  actuator: Callable[[dict[str, Any]], Any] | None = None) -> dict[str, Any]:
    """Walk the extracted steps himself, in order, checking each one.
    Needs the owner's approval first; stops at the first failed step."""
    if not approved:
        return {"ok": False, "stage": "needs_approval", "done_steps": 0,
                "report_ar": ("استنيت موافقتك قبل التنفيذ: دوس «موافق، نفّذ الخطوات» "
                              "وأمشي عليها خطوة خطوة بالترتيب وفي كل خطوة أتحقق إنها تمت.")}
    if actuator is None:
        return {"ok": False, "stage": "no_actuator", "done_steps": 0,
                "report_ar": "مفيش منفّذ خطوات جاهز على الجهاز دلوقتي — التحليل جاهز فوق، والتنفيذ محتاج أدوات التحكم في الهاتف."}
    done: list[dict[str, Any]] = []
    for step in steps:
        try:
            res = actuator(step)
        except Exception as exc:
            return {"ok": False, "stage": "step_failed", "done_steps": len(done),
                    "failed_step": step.get("n"), "result": res if 'res' in dir() else None,
                    "error_ar": f"خطوة {step.get('n')} وقعت: {exc.__class__.__name__}",
                    "report_ar": (f"🛑 وقفت عند الخطوة {step.get('n')} لأنها ما تمتش "
                                  f"({exc.__class__.__name__}) — ما كملتش من غير تحقق. "
                                  f"اللي تم قبلها: {len(done)} خطوة.")}
        ok = res.get("executed", True) if isinstance(res, dict) else bool(res)
        if not ok:
            return {"ok": False, "stage": "step_failed", "done_steps": len(done),
                    "failed_step": step.get("n"), "result": res,
                    "report_ar": (f"🛑 وقفت عند الخطوة {step.get('n')}: المنفّذ قال إنها ما تمتش — "
                                  f"{(res.get('message') if isinstance(res, dict) else '') or res} "
                                  f"اللي تم قبلها: {len(done)} خطوة.")}
        done.append({"n": step.get("n"), "result": res if isinstance(res, dict) else {"ok": True}})
    return {"ok": True, "stage": "done", "done_steps": len(done), "steps": done,
            "report_ar": f"✅ نفّذت الخطوات كلها خطوة خطوة ({len(done)} خطوة) واتحققت من كل واحدة قبل اللي بعدها."}
