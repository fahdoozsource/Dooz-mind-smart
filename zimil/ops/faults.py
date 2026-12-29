"""Record 38 (owner item 14): the dedicated faults place.

Every model/tool/skill/system fault ZiMiL hits is logged here with its
cause, proposed solution, problem/benefit percentages, method and links —
grouped by similar use so patterns are visible at a glance.  A fix is
NEVER applied from this store automatically: ZiMiL may only *propose*
(status -> pending_approval); the owner approves; only then may the fix
proceed through the normal self-edit triple-review path, and the fault is
marked fixed afterwards.  Storage: data/faults.jsonl (append + rewrite on
update), mirroring generation_recipes.jsonl.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path
from typing import Any

KINDS = ("model", "tool", "skill", "system")
STATUSES = ("open", "pending_approval", "approved", "fixed", "dismissed")

_KIND_LABELS = {"model": "نموذج", "tool": "أداة", "skill": "مهارة", "system": "نظام"}


def faults_path() -> Path:
    from zimil.core import config

    return config.DATA_DIR / "faults.jsonl"


def _pct(value: Any) -> int | None:
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return None


def _clean_links(links: Any) -> list[str]:
    out: list[str] = []
    if isinstance(links, list):
        for item in links[:5]:
            text = str(item or "").strip()
            if text.startswith(("http://", "https://")) and len(text) <= 300:
                out.append(text)
    return out


def _auto_group(kind: str, title: str) -> str:
    words = [w for w in re.findall(r"[\w\u0600-\u06FF]{4,}", title or "") if not w.isdigit()]
    label = _KIND_LABELS.get(kind, kind)
    return f"{label}: {' '.join(words[:2])}" if words else label


def add_fault(
    kind: str,
    title: str,
    cause: str,
    solution: str = "",
    problem_pct: Any = None,
    benefit_pct: Any = None,
    method: str = "",
    links: Any = None,
    group: str = "",
) -> dict[str, Any]:
    kind = kind if kind in KINDS else "system"
    title = str(title or "").strip()[:200]
    cause = str(cause or "").strip()[:1000]
    record = {
        "id": f"fault-{secrets.token_hex(4)}",
        "kind": kind,
        "title": title or "(بدون عنوان)",
        "cause": cause,
        "solution": str(solution or "").strip()[:1000],
        "problem_pct": _pct(problem_pct),
        "benefit_pct": _pct(benefit_pct),
        "method": str(method or "").strip()[:1000],
        "links": _clean_links(links),
        "group": str(group or "").strip()[:80] or _auto_group(kind, title),
        "status": "open",
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "history": [],
    }
    path = faults_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def list_faults(status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    path = faults_path()
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if status and row.get("status") != status:
            continue
        rows.append(row)
    rows.reverse()
    return rows[: max(1, min(int(limit or 200), 500))]


def _rewrite(rows: list[dict[str, Any]]) -> None:
    path = faults_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    tmp.replace(path)


def update_fault(fault_id: str, **fields: Any) -> dict[str, Any] | None:
    rows = list_faults(limit=500)
    rows.reverse()  # back to file order for a stable rewrite
    for row in rows:
        if row.get("id") != fault_id:
            continue
        for key, value in fields.items():
            if key in ("status", "solution", "method", "links", "problem_pct", "benefit_pct"):
                row[key] = value
        row.setdefault("history", []).append(
            {"status": row.get("status"), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        )
        _rewrite(rows)
        return row
    return None


def get_fault(fault_id: str) -> dict[str, Any] | None:
    for row in list_faults(limit=500):
        if row.get("id") == fault_id:
            return row
    return None


def propose_fix(fault_id: str, solution: str, method: str = "", links: Any = None) -> dict[str, Any] | None:
    """ZiMiL proposes a fix — it waits for the owner (never auto-applied)."""
    current = get_fault(fault_id)
    if current is None or current.get("status") in ("fixed", "dismissed"):
        return None
    return update_fault(
        fault_id,
        status="pending_approval",
        solution=str(solution or "").strip()[:1000] or current.get("solution", ""),
        method=str(method or "").strip()[:1000] or current.get("method", ""),
        links=_clean_links(links) or current.get("links", []),
    )


def approve_fault(fault_id: str) -> dict[str, Any] | None:
    """Owner approval — the gate before any self-fix may proceed."""
    current = get_fault(fault_id)
    if current is None or current.get("status") != "pending_approval":
        return None
    return update_fault(fault_id, status="approved")


def mark_fixed(fault_id: str) -> dict[str, Any] | None:
    """Only an owner-approved fault may be marked fixed."""
    current = get_fault(fault_id)
    if current is None or current.get("status") != "approved":
        return None
    return update_fault(fault_id, status="fixed")


def dismiss_fault(fault_id: str) -> dict[str, Any] | None:
    current = get_fault(fault_id)
    if current is None or current.get("status") == "fixed":
        return None
    return update_fault(fault_id, status="dismissed")


def grouped_faults(status: str | None = None, limit: int = 200) -> dict[str, Any]:
    rows = list_faults(status=status, limit=limit)
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row.get("group") or "عام"), []).append(row)
    ordered = dict(sorted(groups.items(), key=lambda kv: -len(kv[1])))
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for row in rows:
        by_status[str(row.get("status"))] = by_status.get(str(row.get("status")), 0) + 1
        by_kind[str(row.get("kind"))] = by_kind.get(str(row.get("kind")), 0) + 1
    return {
        "total": len(rows),
        "groups": ordered,
        "by_status": by_status,
        "by_kind": by_kind,
        "faults": rows,
    }
