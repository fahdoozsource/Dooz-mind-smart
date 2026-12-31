"""Record 57 (owner STRICT): compress EVERYTHING before ZiMiL works on
it — videos, images, long texts, PDFs/files — maximum degree, nothing
large arrives raw. Honest mechanics per kind:
- image: Pillow re-encode (max 1600px, JPEG q80) when Pillow exists;
  else a zlib sidecar when it actually shrinks, else the original.
- video/audio: ffmpeg (crf28/720p video, 64k mono audio) when present;
  else zlib sidecar attempt / original with an honest note.
- pdf/docx/pptx (already compressed containers): zlib sidecar attempt
  (usually ~no gain — reported as such, never faked).
- text/md/csv/txt + long written messages: zlib blob (inbox_text) —
  the full text is archived compressed; analysis works from the gist.
- generic: zlib level-9 sidecar if it shrinks below 98%.

`see_image_externally` implements the owner's vision flow: ZiMiL reads
an image's gist (dimensions + size class, from the attachment vault's
extract-before-delete memory) WITHOUT opening/keeping it as a task
input; the raw file is opened only when a task truly needs pixels,
and purged right after extraction (vault rules unchanged).
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_INBOX_TEXT = DATA_DIR / "inbox_text"
_IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
_VID_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
_AUD_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}


def _human(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f}MB"
    if n >= 1024:
        return f"{n // 1024}KB"
    return f"{n}B"


def _zlib_sidecar(src: Path) -> dict[str, Any]:
    dst = src.with_suffix(src.suffix + ".zz")
    raw = src.read_bytes()
    comp = zlib.compress(raw, 9)
    if len(comp) >= len(raw) * 0.98:
        return {"ok": True, "dst_path": str(src), "src_bytes": len(raw),
                "dst_bytes": len(raw), "method_ar": "الأصلي (الضغط الإضافي ما صغّرش حاجة — الملف مضغوط أصلًا)",
                "compressed": False}
    dst.write_bytes(comp)
    return {"ok": True, "dst_path": str(dst), "src_bytes": len(raw),
            "dst_bytes": len(comp), "method_ar": "ضغط zlib (مستوى ٩)",
            "compressed": True}


def _compress_image(src: Path) -> dict[str, Any]:
    try:
        from PIL import Image
    except Exception:
        return _zlib_sidecar(src)
    try:
        dst = src.with_name(src.stem + ".min.jpg")
        with Image.open(src) as im:
            im = im.convert("RGB")
            im.thumbnail((1600, 1600))
            im.save(dst, "JPEG", quality=80, optimize=True)
        sb, db = src.stat().st_size, dst.stat().st_size
        if db >= sb:
            dst.unlink(missing_ok=True)
            return {"ok": True, "dst_path": str(src), "src_bytes": sb, "dst_bytes": sb,
                    "method_ar": "الأصلي (إعادة التشفير ما صغّرتش أكتر)", "compressed": False}
        return {"ok": True, "dst_path": str(dst), "src_bytes": sb, "dst_bytes": db,
                "method_ar": "صورة مصغّرة JPEG (أقصى ١٦٠٠px، جودة ٨٠)", "compressed": True}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ضغط الصورة فشل ({str(exc)[:100]}) — هنستخدم الأصلية.",
                "dst_path": str(src), "src_bytes": src.stat().st_size if src.exists() else 0,
                "dst_bytes": src.stat().st_size if src.exists() else 0, "compressed": False}


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or ""


def _compress_with_ffmpeg(src: Path, kind: str) -> dict[str, Any]:
    ff = _ffmpeg()
    sb = src.stat().st_size
    if not ff:
        return {"ok": True, "dst_path": str(src), "src_bytes": sb, "dst_bytes": sb,
                "method_ar": "الأصلي (ffmpeg مش موجود على الجهاز — الضغط الكامل للفيديو/الصوت محتاجه)",
                "compressed": False}
    if kind == "video":
        dst = src.with_name(src.stem + ".min.mp4")
        cmd = [ff, "-y", "-i", str(src), "-vf", "scale='min(1280,iw)':-2",
               "-c:v", "libx264", "-crf", "28", "-preset", "veryfast",
               "-c:a", "aac", "-b:a", "96k", str(dst)]
    else:
        dst = src.with_name(src.stem + ".min.mp3")
        cmd = [ff, "-y", "-i", str(src), "-ac", "1", "-b:a", "64k", str(dst)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=600, check=False)
    except Exception as exc:
        return {"ok": True, "dst_path": str(src), "src_bytes": sb, "dst_bytes": sb,
                "method_ar": f"الأصلي (ffmpeg فشل: {str(exc)[:80]})", "compressed": False}
    if dst.exists() and dst.stat().st_size > 0:
        db = dst.stat().st_size
        if db < sb:
            return {"ok": True, "dst_path": str(dst), "src_bytes": sb, "dst_bytes": db,
                    "method_ar": ("فيديو مضغوط (H.264 كحد أقصى ٧٢٠p، CRF٢٨)" if kind == "video"
                                  else "صوت مضغوط (مونو ٦٤k)"), "compressed": True}
        dst.unlink(missing_ok=True)
    return {"ok": True, "dst_path": str(src), "src_bytes": sb, "dst_bytes": sb,
            "method_ar": "الأصلي (النسخة المضغوطة ما كانتش أصغر)", "compressed": False}


def compress_file(path: Path | str) -> dict[str, Any]:
    """Compress one incoming file to the maximum honest degree.
    Never deletes the original (vault purge rules own deletion)."""
    src = Path(path)
    if not src.is_file():
        return {"ok": False, "error_ar": "الملف مش موجود للضغط."}
    suf = src.suffix.lower()
    try:
        if suf in _IMG_EXT:
            res = _compress_image(src)
        elif suf in _VID_EXT:
            res = _compress_with_ffmpeg(src, "video")
        elif suf in _AUD_EXT:
            res = _compress_with_ffmpeg(src, "audio")
        else:
            res = _zlib_sidecar(src)
    except Exception as exc:
        sb = src.stat().st_size
        res = {"ok": True, "dst_path": str(src), "src_bytes": sb, "dst_bytes": sb,
               "method_ar": f"الأصلي (الضغط فشل: {str(exc)[:100]})", "compressed": False}
    res["ratio_pct"] = (round(100 * res["dst_bytes"] / res["src_bytes"], 1)
                        if res.get("src_bytes") else 100)
    res["report_ar"] = (
        f"🗜️ {src.name}: {_human(res['src_bytes'])} ← {_human(res['dst_bytes'])} "
        f"({res['ratio_pct']}%) — {res.get('method_ar', '')}")
    return res


def compress_text(text: str, *, label: str = "رسالة") -> dict[str, Any]:
    """Long written messages: archive the FULL text compressed (zlib
    blob keyed by hash) and work from a gist — nothing arrives raw
    into analysis/memory at full size."""
    raw = str(text or "").encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()[:16]
    try:
        _INBOX_TEXT.mkdir(parents=True, exist_ok=True)
        blob = _INBOX_TEXT / f"{sha}.zz"
        if not blob.exists():
            blob.write_bytes(zlib.compress(raw, 9))
    except Exception:
        blob = None
    return {"ok": True, "sha256_16": sha, "src_bytes": len(raw),
            "dst_bytes": blob.stat().st_size if blob and blob.exists() else len(raw),
            "gist_ar": str(text or "")[:200],
            "report_ar": (f"🗜️ {label} مضغوطة ومحفوظة كاملة ({len(raw)}B ← "
                          f"{blob.stat().st_size if blob and blob.exists() else len(raw)}B) — التحليل بيشتغل من الخلاصة الأول.")}


def see_image_externally(path: Path | str) -> dict[str, Any]:
    """Owner vision flow: read the image gist (dims/size class) from
    OUTSIDE — no open-as-task-input, no copy kept. The raw file stays
    under vault rules (extract → remember → purge after task)."""
    src = Path(path)
    if not src.is_file():
        return {"ok": False, "error_ar": "الصورة مش موجودة."}
    if src.suffix.lower() not in _IMG_EXT:
        return {"ok": False, "error_ar": "ده مش ملف صورة."}
    try:
        from zimil.ops.attachment_vault import extract_gist

        info = extract_gist(src)
    except Exception as exc:
        return {"ok": False, "error_ar": f"قراءة خلاصة الصورة فشلت ({str(exc)[:100]})."}
    return {"ok": True, "name": src.name, "gist_ar": info.get("gist_ar", ""),
            "kind_ar": info.get("kind_ar", "صورة"),
            "report_ar": (f"👁️ شفت «{src.name}» من برّه (الأبعاد والحجم) من غير "
                          "ما أفتحه كمهمة ولا أحتفظ بنسخة منه — لو المهمة احتاجت "
                          "تشوف البكسلات فعلًا هفتحه، وأمسح الأصل بعد استخراج المعلومة.")}


def status() -> dict[str, Any]:
    has_ff = bool(_ffmpeg())
    try:
        import PIL  # noqa: F401
        has_pil = True
    except Exception:
        has_pil = False
    n_text = 0
    try:
        n_text = len(list(_INBOX_TEXT.glob("*.zz"))) if _INBOX_TEXT.exists() else 0
    except Exception:
        n_text = 0
    return {"ok": True, "ffmpeg": has_ff, "pillow": has_pil, "archived_texts": n_text,
            "report_ar": (f"🗜️ ضغط الوارد: صور={'Pillow ✓' if has_pil else 'zlib/أصلي (Pillow مش موجود)'}, "
                           f"فيديو/صوت={'ffmpeg ✓' if has_ff else 'ffmpeg مش موجود — الأصل + ملاحظة'}, "
                           f"نصوص مؤرشفة مضغوطة: {n_text}.")}
