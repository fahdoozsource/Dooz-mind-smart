"""Record 55 (owner-approved): Microsoft MarkItDown as the document
engine — PDF/Word/PowerPoint/YouTube links become clean, light
Markdown (up to ~70% fewer tokens for the models).

Engine order (honest fallback chain):
1. `markitdown` package if installed (the real Microsoft tool).
2. The pre-existing extractors in tools/builtin (pypdf/python-docx).
3. Plain-text decode for .txt/.md/.html-ish payloads.
The returned dict always names the engine that actually ran, so
nothing pretends. When MarkItDown is missing, the self-proposals
system offers to install it (owner approval first).
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any


def markitdown_available() -> bool:
    try:
        import markitdown  # noqa: F401

        return True
    except Exception:
        return False


def convert_bytes(filename: str, raw: bytes, *, max_chars: int = 20000) -> dict[str, Any] | None:
    """Try MarkItDown first; None means 'fall back to the old path'."""
    if not markitdown_available():
        return None
    try:
        from markitdown import MarkItDown

        md = MarkItDown()
        suffix = Path(filename or "doc.bin").suffix.lower()
        # MarkItDown converts from a stream with a filename hint.
        result = md.convert_stream(io.BytesIO(raw), file_extension=suffix.lstrip(".") or None)
        text = str(getattr(result, "text_content", "") or "").strip()
        if not text:
            return None
        return {"ok": True, "engine": "markitdown", "format": suffix.lstrip(".") or "doc",
                "chars": len(text), "truncated": len(text) > max_chars,
                "text": text[:max_chars]}
    except Exception:
        return None


def convert_path(path: Path | str, *, max_chars: int = 20000) -> dict[str, Any]:
    p = Path(path)
    try:
        raw = p.read_bytes()
    except Exception as exc:
        return {"ok": False, "error_ar": f"ما قدرتش أفتح الملف ({str(exc)[:160]})"}
    got = convert_bytes(p.name, raw, max_chars=max_chars)
    if got is not None:
        return got
    return {"ok": False, "engine": "none",
            "error_ar": "MarkItDown مش مثبّت هنا — المحرك القديم في أداة قراءة المستندات بيكمل."}
