"""Record 44 (owner strict rule): EVERY mistake, rule, piece of info,
addition and problem ZiMiL ever meets gets a SPECIFIC NAME and a FIXED
PLACE in this index — so he finds it instantly by name (lightning fast)
instead of searching everywhere, and knows exactly where to look for
exactly what.

Kinds: rule / mistake / problem / fix / info / addition / tool / feature /
exam / video / agent. Each entry: name (the key he asks by), title_ar,
kind, location (where it lives: module, endpoint, modal, file...),
summary_ar, audience (owner|all), stamped times. Lookup normalizes
Arabic lightly (tatweel/diacritics/yes-hamza variants) so «نسخه» finds
«نسخة». Storage: DATA_DIR/named_index.json (best-effort, never fatal).
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_INDEX_FILE = DATA_DIR / "named_index.json"
_LOCK = threading.Lock()

KINDS = ("rule", "mistake", "problem", "fix", "info", "addition", "tool",
         "feature", "exam", "video", "agent")


def _norm(text: str) -> str:
    t = str(text or "").strip().lower()
    t = t.replace("ـ", "")
    t = re.sub(r"[\u064b-\u0652]", "", t)
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي")
    t = re.sub(r"\s+", " ", t)
    return t


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


class NameIndex:
    """A named registry: name -> where it lives. One per file path so
    tests can use a temp file while production uses DATA_DIR."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path is not None else _INDEX_FILE

    def register(self, kind: str, name: str, *, title_ar: str = "",
                 location: str = "", summary_ar: str = "",
                 audience: str = "owner") -> dict[str, Any]:
        name = str(name or "").strip()
        if not name:
            return {"ok": False, "error": "الاسم فاضي — كل حاجة لازم ليها اسم محدد."}
        kind = str(kind or "info").strip().lower()
        if kind not in KINDS:
            kind = "info"
        audience = "all" if str(audience or "").strip().lower() == "all" else "owner"
        with _LOCK:
            data = _read(self._path)
            key = _norm(name)
            now = time.time()
            prev = data.get(key) or {}
            entry = {
                "name": name,
                "kind": kind,
                "title_ar": str(title_ar or name),
                "location": str(location or ""),
                "summary_ar": str(summary_ar or ""),
                "audience": audience,
                "registered_at": prev.get("registered_at") or now,
                "updated_at": now,
            }
            data[key] = entry
            _write(self._path, data)
        return {"ok": True, "entry": entry}

    def find(self, query: str) -> dict[str, Any] | None:
        q = _norm(query)
        if not q:
            return None
        with _LOCK:
            data = _read(self._path)
        if q in data:
            return dict(data[q])
        # substring both ways (finds «نسخه» inside «فحص النسخ الاحتياطي»)
        for entry in data.values():
            en = _norm(entry.get("name") or "")
            et = _norm(entry.get("title_ar") or "")
            if q in en or en in q or q in et or et in q:
                return dict(entry)
        return None

    def list_all(self, *, kind: str | None = None) -> list[dict[str, Any]]:
        with _LOCK:
            data = _read(self._path)
        items = sorted(data.values(), key=lambda e: float(e.get("registered_at") or 0))
        if kind:
            items = [e for e in items if e.get("kind") == kind]
        return [dict(e) for e in items]

    def where(self, query: str) -> str:
        """Instant answer: أين أجد كذا؟ — the name, its kind and its place."""
        entry = self.find(query)
        if not entry:
            return f"«{query}» مش مسجل في سجل الأسماء لسه — أول ما يتسجل هيلاقيه بسرعة البرق بالاسم ده."
        return (f"📍 «{entry['name']}» ({entry.get('kind')}) مكانه: "
                f"{entry.get('location') or 'غير محدد بعد'} — {entry.get('summary_ar') or entry.get('title_ar') or ''}")


_DEFAULT = NameIndex()


def register(kind: str, name: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.register(kind, name, **kw)


def find(query: str) -> dict[str, Any] | None:
    return _DEFAULT.find(query)


def where(query: str) -> str:
    return _DEFAULT.where(query)


def list_all(*, kind: str | None = None) -> list[dict[str, Any]]:
    return _DEFAULT.list_all(kind=kind)
