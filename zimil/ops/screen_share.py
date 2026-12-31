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
MAX_ATTACH_BYTES = 20 * 1024 * 1024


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
