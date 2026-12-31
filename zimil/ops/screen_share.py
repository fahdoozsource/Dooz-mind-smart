"""Record 54 (owner): «زميل لايف» phase 2 server side — real screen
frames and real attachments from the ZiMiL APK's own overlay.

Loopback-only by design (the routes enforce it): the APK overlay on
the same phone POSTs JPEG frames (after the system's per-use consent
dialog — Android forces it every time) and picked files here. Files
land under data/ (runtime, never committed): screen_frames/ and
attachments/. Validation is strict: magic bytes for frames, size
caps, sanitized names, base64 decoded defensively.
"""
from __future__ import annotations

import base64
import re
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_FRAMES_DIR = DATA_DIR / "screen_frames"
_ATTACH_DIR = DATA_DIR / "attachments"

MAX_FRAME_BYTES = 5 * 1024 * 1024
MAX_ATTACH_BYTES = 20 * 1024 * 1024  # single-shot legacy path
MAX_ATTACH_TOTAL = 1024 * 1024 * 1024  # Record 55: chunked uploads up to 1GB
MAX_CHUNK_BYTES = 512 * 1024


def _decode_b64(data: Any, cap: int) -> bytes:
    raw = str(data or "")
    if not raw:
        return b""
    try:
        if len(raw) > (cap * 4 // 3) + 4096:
            return b""
        out = base64.b64decode(raw, validate=False)
    except Exception:
        return b""
    return out if len(out) <= cap else b""


def save_frame(image_b64: Any) -> dict[str, Any]:
    """One JPEG screen frame from the overlay's consented capture."""
    data = _decode_b64(image_b64, MAX_FRAME_BYTES)
    if not data or not data[:3] == b"\xff\xd8\xff":
        return {"ok": False, "error_ar": "الصورة مش JPEG صالحة أو أكبر من الحد."}
    try:
        _FRAMES_DIR.mkdir(parents=True, exist_ok=True)
        name = f"frame-{int(time.time() * 1000)}.jpg"
        path = _FRAMES_DIR / name
        path.write_bytes(data)
        return {"ok": True, "file": name, "bytes": len(data)}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أحفظ اللقطة ({str(exc)[:120]})"}


def _safe_name(name: Any) -> str:
    raw = str(name or "file").replace("\\", "/").split("/")[-1]
    raw = re.sub(r"[^0-9A-Za-z._\-؀-ۿ ]+", "_", raw).strip(" .")
    return (raw or "file")[:100]


def save_attachment(name: Any, data_b64: Any) -> dict[str, Any]:
    """One picked file (video/photo/document) from the overlay's ＋ menu."""
    data = _decode_b64(data_b64, MAX_ATTACH_BYTES)
    if not data:
        return {"ok": False, "error_ar": "الملف فاضي أو أكبر من ٢٠ ميجا."}
    safe = _safe_name(name)
    try:
        _ATTACH_DIR.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time())
        stem = Path(safe).stem or "file"
        suffix = Path(safe).suffix or ""
        final = _ATTACH_DIR / f"{stem}-{stamp}{suffix}"
        final.write_bytes(data)
        return {"ok": True, "file": final.name, "bytes": len(data)}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أحفظ المرفق ({str(exc)[:120]})"}


def latest(n: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for folder, kind in ((_FRAMES_DIR, "frame"), (_ATTACH_DIR, "attachment")):
        try:
            files = sorted(folder.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)[:n]
            out += [{"kind": kind, "name": p.name, "bytes": p.stat().st_size,
                     "ts": p.stat().st_mtime} for p in files]
        except Exception:
            pass
    return sorted(out, key=lambda d: -d["ts"])[:n]


# ---------------------------------------------------------------------------
# Record 55 (owner): chunked uploads up to 1GB. The JSON body cap is
# 1MB, so the APK sends <=512KB raw chunks (base64 ~683KB) one by one:
#   begin {name, size} -> {upload_id}
#   chunk {upload_id, offset, data_b64} (sequential, appended to .part)
#   finish {upload_id} -> rename to final name (size verified)
# ---------------------------------------------------------------------------
import hashlib as _hashlib55
import json as _json55
import re as _re55

_UPLOADS_DIR = DATA_DIR / "attachments" / ".uploads"


def _upload_meta(upload_id: str) -> Path:
    return _UPLOADS_DIR / f"{upload_id}.json"


def _safe_upload_id(raw: Any) -> str:
    uid = _re55.sub(r"[^0-9a-zA-Z_\-]", "", str(raw or ""))[:40]
    return uid


def begin_upload(name: Any, size: Any) -> dict[str, Any]:
    try:
        total = int(size or 0)
    except Exception:
        total = 0
    if total <= 0 or total > MAX_ATTACH_TOTAL:
        return {"ok": False, "error_ar": "حجم الملف لازم يكون بين ١ بايت و١ جيجا."}
    uid = _hashlib55.sha256(f"{_safe_name(name)}:{time.time()}:{total}".encode()).hexdigest()[:20]
    try:
        _UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        (_UPLOADS_DIR / f"{uid}.part").write_bytes(b"")
        _upload_meta(uid).write_text(_json55.dumps(
            {"name": _safe_name(name), "size": total, "received": 0, "ts": time.time()}),
            encoding="utf-8")
        return {"ok": True, "upload_id": uid}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أبدأ الرفع ({str(exc)[:120]})"}


def append_chunk(upload_id: Any, offset: Any, data_b64: Any) -> dict[str, Any]:
    uid = _safe_upload_id(upload_id)
    meta_p = _upload_meta(uid)
    part_p = _UPLOADS_DIR / f"{uid}.part"
    if not uid or not meta_p.exists() or not part_p.exists():
        return {"ok": False, "error_ar": "جلسة الرفع مش موجودة — ابدأ من الأول."}
    try:
        meta = _json55.loads(meta_p.read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "error_ar": "بيانات جلسة الرفع تالفة — ابدأ من الأول."}
    try:
        off = int(offset or 0)
    except Exception:
        off = -1
    if off != int(meta.get("received") or 0):
        return {"ok": False, "error_ar": f"الترتيب غلط: متوقع offset={meta.get('received')} — الرفع بيكمل بالترتيب بس."}
    data = _decode_b64(data_b64, MAX_CHUNK_BYTES)
    if not data:
        return {"ok": False, "error_ar": "قطعة فاضية أو أكبر من الحد."}
    if int(meta["received"]) + len(data) > int(meta["size"]):
        return {"ok": False, "error_ar": "القطعة بتعدي الحجم المعلن — الرفع اتوقف."}
    try:
        with part_p.open("ab") as fh:
            fh.write(data)
        meta["received"] = int(meta["received"]) + len(data)
        meta_p.write_text(_json55.dumps(meta), encoding="utf-8")
        return {"ok": True, "received": meta["received"], "size": meta["size"],
                "done": meta["received"] >= int(meta["size"])}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أكتب القطعة ({str(exc)[:120]})"}


def finish_upload(upload_id: Any) -> dict[str, Any]:
    uid = _safe_upload_id(upload_id)
    meta_p = _upload_meta(uid)
    part_p = _UPLOADS_DIR / f"{uid}.part"
    if not uid or not meta_p.exists() or not part_p.exists():
        return {"ok": False, "error_ar": "جلسة الرفع مش موجودة."}
    try:
        meta = _json55.loads(meta_p.read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "error_ar": "بيانات جلسة الرفع تالفة."}
    if int(meta.get("received") or 0) != int(meta.get("size") or 0):
        return {"ok": False, "error_ar": "الملف لسه ما اكتملش — كمّل القطع الأول."}
    try:
        _ATTACH_DIR.mkdir(parents=True, exist_ok=True)
        safe = _safe_name(meta.get("name"))
        stem = Path(safe).stem or "file"
        suffix = Path(safe).suffix or ""
        final = _ATTACH_DIR / f"{stem}-{int(time.time())}{suffix}"
        part_p.replace(final)
        meta_p.unlink(missing_ok=True)
        # Record 56 (owner STRICT rule): gist into memory BEFORE the
        # file can ever be purged — remember first, delete later.
        # Record 57 (owner STRICT): compress BEFORE ZiMiL works on it;
        # the gist is remembered from the compressed copy when smaller.
        _to_remember57 = final
        try:
            from zimil.ops.media_compress import compress_file as _compress57

            _c57 = _compress57(final)
            _dst57 = str(_c57.get("dst_path") or "")
            if _dst57 and Path(_dst57).is_file():
                _to_remember57 = Path(_dst57)
        except Exception:
            pass
        try:
            from zimil.ops.attachment_vault import remember_file as _remember56

            _remember56(_to_remember57)
        except Exception:
            pass
        return {"ok": True, "file": final.name, "bytes": final.stat().st_size}
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أختم الملف ({str(exc)[:120]})"}
