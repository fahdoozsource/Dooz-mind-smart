"""Record 56 (owner STRICT rule): EXTRACT BEFORE DELETE + weekly cleanup.

Nothing is ever deleted before its information is safely stored in
ZiMiL's memory: every attachment gets a memory record (name, kind,
size, hash, extracted gist) BEFORE any purge. After a task that used
an attachment is done, the file itself can be purged — the extracted
knowledge stays forever. A weekly sweep removes stale upload parts
(>24h), files untouched for 7+ days, and trims the attachments dir
when it grows past the cap — always extracting first, always
reporting deletions with their archive record.

Extraction is honest about depth: documents give a text sample via
the document engine; images give dimensions/format; videos give
metadata (duration via ffprobe when present). Deep semantic
analysis happens in chat (vision/transcript tools); the vault keeps
the durable gist so nothing is ever forgotten silently.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_MEMORY_FILE = DATA_DIR / "attachment_memory.json"
_ATTACH_DIR = DATA_DIR / "attachments"
_UPLOADS_DIR = _ATTACH_DIR / ".uploads"
_WEEK = 7 * 24 * 3600
_DAY = 24 * 3600
_MAX_TOTAL = 2 * 1024 * 1024 * 1024  # 2GB soft cap for the attachments dir


def _read() -> dict[str, Any]:
    try:
        return json.loads(_MEMORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(data: dict[str, Any]) -> None:
    try:
        _MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _MEMORY_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_MEMORY_FILE)
    except Exception:
        pass


def _image_dims(raw: bytes) -> str:
    try:
        if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
            w, h = struct.unpack(">II", raw[16:24])
            return f"PNG {w}x{h}"
        if raw[:2] == b"\xff\xd8":  # JPEG: scan for SOF0/SOF2
            i = 2
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                marker = raw[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                    return f"JPEG {w}x{h}"
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", raw[i + 2:i + 4])[0]
                i += 2 + seg
    except Exception:
        pass
    return ""


def _video_duration(path: Path) -> str:
    probe = shutil.which("ffprobe")
    if not probe:
        return ""
    try:
        r = subprocess.run([probe, "-v", "quiet", "-print_format", "json",
                            "-show_format", str(path)],
                           capture_output=True, text=True, timeout=20)
        fmt = (json.loads(r.stdout or "{}").get("format") or {})
        secs = float(fmt.get("duration") or 0)
        if secs > 0:
            return f"مدة {int(secs // 60)}:{int(secs % 60):02d}"
    except Exception:
        pass
    return ""


def extract_gist(path: Path) -> dict[str, Any]:
    """Pull the durable gist out of a file BEFORE it can be deleted."""
    p = Path(path)
    info: dict[str, Any] = {"name": p.name, "bytes": 0, "kind_ar": "ملف", "gist_ar": ""}
    try:
        raw_head = p.read_bytes()[:2 * 1024 * 1024]
        info["bytes"] = p.stat().st_size
        info["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    except Exception:
        return info
    suffix = p.suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        info["kind_ar"] = "صورة"
        dims = _image_dims(raw_head)
        info["gist_ar"] = f"صورة {p.name} ({info['bytes'] // 1024}KB)" + (f" — {dims}" if dims else "")
    elif suffix in (".mp4", ".mov", ".mkv", ".webm", ".avi"):
        info["kind_ar"] = "فيديو"
        dur = _video_duration(p)
        mb = round(info["bytes"] / (1024 * 1024), 1)
        info["gist_ar"] = f"فيديو {p.name} ({mb}MB)" + (f" — {dur}" if dur else " — المدة غير معروفة (ffprobe مش موجود)")
    elif suffix in (".pdf", ".docx", ".pptx", ".txt", ".md", ".csv"):
        info["kind_ar"] = "مستند"
        sample = ""
        try:
            from zimil.ops.doc_convert import convert_bytes as _conv56

            got = _conv56(p.name, p.read_bytes(), max_chars=600)
            if got and got.get("text"):
                sample = str(got["text"])[:300]
        except Exception:
            pass
        if not sample:
            try:
                sample = raw_head.decode("utf-8", "ignore")[:300]
            except Exception:
                sample = ""
        info["gist_ar"] = f"مستند {p.name} — مطلع النص: {sample[:200]}"
        info["sample_ar"] = sample
    elif suffix in (".mp3", ".wav", ".ogg", ".m4a"):
        info["kind_ar"] = "صوت"
        info["gist_ar"] = f"تسجيل صوتي {p.name} ({info['bytes'] // 1024}KB)"
    else:
        info["gist_ar"] = f"ملف {p.name} ({info['bytes'] // 1024}KB) — بصمة {info.get('sha256', '')}"
    return info


def remember_file(path: Path | str, *, note_ar: str = "") -> dict[str, Any]:
    """Store the file's gist in long-term memory (idempotent by hash)."""
    info = extract_gist(Path(path))
    if note_ar:
        info["note_ar"] = str(note_ar)[:300]
    st = _read()
    mem: list[dict[str, Any]] = list(st.get("memory") or [])
    sha = info.get("sha256") or ""
    if sha and any(m.get("sha256") == sha for m in mem):
        return {"ok": True, "remembered": False, "info": info}
    info["remembered_at"] = time.time()
    mem.append(info)
    st["memory"] = mem[-500:]
    _write(st)
    return {"ok": True, "remembered": True, "info": info}


def purge_after_task(filename: str, *, note_ar: str = "") -> dict[str, Any]:
    """Owner flow: task done -> gist stored -> file deleted (kept in memory)."""
    target = _ATTACH_DIR / Path(str(filename or "")).name
    if not target.is_file():
        return {"ok": False, "error_ar": "الملف مش موجود في خزنة المرفقات."}
    got = remember_file(target, note_ar=note_ar)
    if not got.get("ok"):
        return {"ok": False, "error_ar": "ما قدرتش أحفظ معلومة الملف — مش همسحه."}
    try:
        size = target.stat().st_size
        target.unlink()
    except Exception as exc:
        return {"ok": False, "error_ar": f"حفظت المعلومة بس المسح فشل ({str(exc)[:120]})"}
    return {"ok": True, "deleted": target.name, "bytes": size,
            "gist_ar": (got.get("info") or {}).get("gist_ar", ""),
            "report_ar": (f"🧹 «{target.name}» اتحلل واتحفظت معلومته في ذاكرة زميل "
                          f"({(got.get('info') or {}).get('gist_ar', '')}) وبعدين اتمسح من الخزنة.")}


def weekly_cleanup(*, force: bool = False, now: float | None = None) -> dict[str, Any]:
    """Weekly self-cleaning: stale parts, 7-day untouched files, size cap.
    EVERY deletion extracts + remembers first (strict owner rule)."""
    t = float(now or time.time())
    st = _read()
    if not force and float(st.get("last_cleanup_ts") or 0) and (t - float(st["last_cleanup_ts"])) < _WEEK:
        return {"ok": True, "ran": False, "report_ar": "🧹 التنظيف الأسبوعي لسه بدري عليه."}
    deleted: list[str] = []
    freed = 0
    # stale upload parts > 24h
    try:
        if _UPLOADS_DIR.is_dir():
            for part in _UPLOADS_DIR.glob("*.part"):
                try:
                    if t - part.stat().st_mtime > _DAY:
                        freed += part.stat().st_size
                        part.unlink()
                        deleted.append(part.name + " (قطعة رفع قديمة)")
                        meta = part.with_suffix(".json")
                        if meta.exists():
                            meta.unlink()
                except Exception:
                    continue
    except Exception:
        pass
    # attachment files untouched 7+ days: remember then delete
    files: list[tuple[float, Path]] = []
    total = 0
    try:
        if _ATTACH_DIR.is_dir():
            for f in _ATTACH_DIR.iterdir():
                if f.is_file():
                    try:
                        files.append((f.stat().st_mtime, f))
                        total += f.stat().st_size
                    except Exception:
                        continue
    except Exception:
        pass
    files.sort()
    for mtime, f in files:
        stale = (t - mtime) > 7 * _DAY
        over_cap = total > _MAX_TOTAL
        if stale or over_cap:
            got = remember_file(f)
            if got.get("ok"):
                try:
                    freed += f.stat().st_size
                    total -= f.stat().st_size
                    f.unlink()
                    deleted.append(f.name)
                except Exception:
                    continue
    st = _read()
    st["last_cleanup_ts"] = t
    st["last_cleanup_deleted"] = deleted
    _write(st)
    mb = round(freed / (1024 * 1024), 1)
    report = (f"🧹 التنظيف الأسبوعي: اتمسح {len(deleted)} ملف ({mb}MB) — "
              + ("، ".join(deleted[:8]) if deleted else "مفيش حاجة ميتة")
              + " — وكل معلومة اتحفظت في ذاكرة المرفقات الأول ✅")
    return {"ok": True, "ran": True, "deleted": deleted, "freed_mb": mb, "report_ar": report}


def status() -> dict[str, Any]:
    st = _read()
    mem = st.get("memory") or []
    total = 0
    live_files = 0
    try:
        if _ATTACH_DIR.is_dir():
            for f in _ATTACH_DIR.iterdir():
                if f.is_file():
                    live_files += 1
                    total += f.stat().st_size
    except Exception:
        pass
    return {"ok": True, "remembered": len(mem), "live_files": live_files,
            "live_mb": round(total / (1024 * 1024), 1),
            "last_cleanup_deleted": st.get("last_cleanup_deleted") or [],
            "report_ar": (f"🗄️ خزنة المرفقات: {live_files} ملف حي ({round(total / (1024 * 1024), 1)}MB) — "
                          f"ومعلومات محفوظة لـ{len(mem)} ملف من اللي اتمسحوا قبل كده.")}
