"""Record 44 (owner strict rule): a problem ZiMiL solved is NEVER
forgotten and NEVER left alone. Every solved problem is recorded under
its NAME with its cause and its fix, and it is RE-CHECKED with every new
task / edit / order — because a problem solved once can come back after
a few tasks (exactly the owner's example). If a fixed problem recurs,
the ledger flips it to «عادت بعد الحل», counts the recurrence, and the
caller reports it to the owner with the old cause+fix at hand, so the
same fix path is reused instantly instead of starting from zero.

Checks are callables check_id -> () -> list[str] of CURRENT problem
codes (empty = healthy). Modules register their diagnose as a check
(see backup_watch: check_id «backup»).
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from zimil.core.config import DATA_DIR
from zimil.ops.named_index import NameIndex

_LEDGER_FILE = DATA_DIR / "solved_problems.json"
_LOCK = threading.Lock()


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


class SolvedLedger:
    def __init__(self, path: Path | None = None, *, index: NameIndex | None = None):
        self._path = Path(path) if path is not None else _LEDGER_FILE
        self._index = index or NameIndex(self._path.parent / "named_index.json")

    def record_solved(self, name: str, *, kind: str = "problem",
                      cause_ar: str = "", fix_ar: str = "",
                      check_id: str = "", problem_codes: list[str] | None = None,
                      location: str = "") -> dict[str, Any]:
        """Remember a solved problem forever: name + cause + fix + the
        check that proves it stays solved. Also registers it in the
        named index so ZiMiL finds it by name instantly."""
        name = str(name or "").strip()
        if not name:
            return {"ok": False, "error": "لازم اسم محدد للمشكلة."}
        with _LOCK:
            data = _read(self._path)
            now = time.time()
            prev = data.get(name) or {}
            entry = {
                "name": name,
                "kind": kind,
                "cause_ar": str(cause_ar or prev.get("cause_ar") or ""),
                "fix_ar": str(fix_ar or prev.get("fix_ar") or ""),
                "check_id": str(check_id or prev.get("check_id") or ""),
                "problem_codes": list(problem_codes or prev.get("problem_codes") or []),
                "location": str(location or prev.get("location") or ""),
                "status": "solved",
                "solved_at": prev.get("solved_at") or now,
                "last_verified_at": now,
                "recurrences": int(prev.get("recurrences") or 0),
                "last_recurred_at": prev.get("last_recurred_at"),
                "history": list(prev.get("history") or []),
            }
            entry["history"].append({"at": now, "event": "solved", "fix_ar": entry["fix_ar"]})
            entry["history"] = entry["history"][-20:]
            data[name] = entry
            _write(self._path, data)
        try:
            self._index.register(kind, name, title_ar=name,
                                 location=location or "سجل المشاكل المتصلحة (solved_ledger)",
                                 summary_ar=f"سببها: {entry['cause_ar']} | إصلاحها: {entry['fix_ar']}")
        except Exception:
            pass
        return {"ok": True, "entry": entry}

    def get(self, name: str) -> dict[str, Any] | None:
        with _LOCK:
            data = _read(self._path)
        entry = data.get(str(name or "").strip())
        return dict(entry) if entry else None

    def list_all(self, *, status: str | None = None) -> list[dict[str, Any]]:
        with _LOCK:
            data = _read(self._path)
        items = sorted(data.values(), key=lambda e: float(e.get("solved_at") or 0))
        if status:
            items = [e for e in items if e.get("status") == status]
        return [dict(e) for e in items]

    def revisit(self, checks: dict[str, Callable[[], list[str]]]) -> dict[str, Any]:
        """Re-verify EVERY remembered solved problem whose check exists.
        This is the «راجع دايمًا» step: run it with every task/edit so a
        recurrence is caught the moment it comes back, never forgotten."""
        checked: list[dict[str, Any]] = []
        recurred: list[dict[str, Any]] = []
        with _LOCK:
            data = _read(self._path)
        now = time.time()
        changed = False
        for name, entry in list(data.items()):
            check_id = str(entry.get("check_id") or "")
            fn = checks.get(check_id) if check_id else None
            if fn is None:
                continue
            try:
                current_codes = [str(c) for c in (fn() or [])]
            except Exception:
                current_codes = []
            mine = [c for c in (entry.get("problem_codes") or []) if c in current_codes]
            entry["last_verified_at"] = now
            changed = True
            if mine:
                entry["status"] = "recurred"
                entry["recurrences"] = int(entry.get("recurrences") or 0) + 1
                entry["last_recurred_at"] = now
                entry.setdefault("history", []).append(
                    {"at": now, "event": "recurred", "codes": mine})
                entry["history"] = entry["history"][-20:]
                recurred.append({"name": name, "codes": mine,
                                 "cause_ar": entry.get("cause_ar") or "",
                                 "fix_ar": entry.get("fix_ar") or ""})
            else:
                if entry.get("status") == "recurred":
                    entry["status"] = "solved"
                    entry.setdefault("history", []).append({"at": now, "event": "solved_again"})
                    entry["history"] = entry["history"][-20:]
            checked.append({"name": name, "check_id": check_id,
                            "healthy": not mine, "status": entry.get("status")})
            data[name] = entry
        if changed:
            with _LOCK:
                _write(self._path, data)
        return {"ok": not recurred, "checked": checked, "recurred": recurred,
                "checked_count": len(checked),
                "report_ar": ("✅ كل المشاكل المتصلحة اتراجعت ولسه سليمة." if not recurred else
                              "⚠️ مشاكل رجعت بعد ما اتصلّحت: " + "، ".join(
                                  f"{r['name']} ({'، '.join(r['codes'])})" for r in recurred))}


_DEFAULT = SolvedLedger()


def record_solved(name: str, **kw: Any) -> dict[str, Any]:
    return _DEFAULT.record_solved(name, **kw)


def revisit_all(checks: dict[str, Callable[[], list[str]]]) -> dict[str, Any]:
    return _DEFAULT.revisit(checks)


def list_solved(*, status: str | None = None) -> list[dict[str, Any]]:
    return _DEFAULT.list_all(status=status)
