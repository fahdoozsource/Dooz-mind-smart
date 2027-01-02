"""Owner-visible append-only log for project, memory, tool and rule changes.

Records intent, scope, approval and test state without storing secrets or
full private content. Entries are append-only; later status updates reference
the original change ID instead of rewriting history.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from zimil.core import config
from zimil.core.change_policy import validate_change_record

_LOCK = threading.Lock()
_LOG_FILE = config.DATA_DIR / "owner_change_log.jsonl"


def _safe(value: Any, limit: int = 600) -> str:
    raw = str(value or "")[:limit]
    try:
        from zimil.core.privacy_firewall import scrub_outbound

        clean, _found = scrub_outbound(raw)
        return str(clean)[:limit]
    except Exception:
        return "[حُجب النص لتعذر فحص الخصوصية]" if raw else ""


def _append(record: dict[str, Any]) -> None:
    _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with _LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def record_change(
    *,
    entity_type: str,
    entity_id: str | int,
    action: str,
    requested_by: str,
    reason: str,
    summary: str,
    scope: str,
    owner_approved: bool,
    interface: str,
    dependencies: list[str],
    preserve: list[str],
    tests: list[str],
    rollback: list[str],
    duplicate_check: list[str],
    replaced_item: str,
    tested: bool = False,
    test_details: str = "",
) -> dict[str, Any]:
    """Validate and append a complete change record; never mutates prior entries."""
    change = {
        "problem": _safe(reason),
        "scope": _safe(scope, 80),
        "owner": _safe(requested_by, 100),
        "interface": _safe(interface, 160),
        "dependencies": [_safe(x, 180) for x in dependencies],
        "preserve": [_safe(x, 180) for x in preserve],
        "tests": [_safe(x, 180) for x in tests],
        "rollback": [_safe(x, 180) for x in rollback],
        "duplicate_check": [_safe(x, 180) for x in duplicate_check],
        "replaced_item": _safe(replaced_item, 240),
    }
    validation = validate_change_record(change)
    if not validation["ok"]:
        raise ValueError("سجل التغيير ناقص: " + ", ".join(validation["missing"] + validation["errors"]))
    row = {
        "id": uuid.uuid4().hex,
        "event": "change",
        "entity_type": _safe(entity_type, 80),
        "entity_id": _safe(entity_id, 120),
        "action": _safe(action, 80),
        "requested_by": _safe(requested_by, 100),
        "reason": _safe(reason),
        "summary": _safe(summary),
        "scope": _safe(scope, 80),
        "owner_approved": bool(owner_approved),
        "tested": bool(tested),
        "test_status": "passed" if tested else "pending",
        "test_details": _safe(test_details),
        "change_record": change,
        "created_at": time.time(),
    }
    _append(row)
    return dict(row)


def update_test_status(change_id: str, *, passed: bool, details: str, tested_by: str = "CI") -> dict[str, Any]:
    row = {
        "id": str(change_id or "")[:80],
        "event": "test_result",
        "tested": True,
        "test_status": "passed" if passed else "failed",
        "test_details": _safe(details),
        "tested_by": _safe(tested_by, 100),
        "created_at": time.time(),
    }
    if not row["id"]:
        raise ValueError("معرّف التغيير مطلوب.")
    _append(row)
    return row


def update_owner_approval(change_id: str, *, approved: bool, owner_id: str, note: str = "") -> dict[str, Any]:
    row = {
        "id": str(change_id or "")[:80],
        "event": "owner_approval",
        "owner_approved": bool(approved),
        "approved_by": _safe(owner_id, 100),
        "approval_note": _safe(note),
        "created_at": time.time(),
    }
    if not row["id"]:
        raise ValueError("معرّف التغيير مطلوب.")
    _append(row)
    return row


def list_changes(*, limit: int = 100, entity_type: str | None = None) -> list[dict[str, Any]]:
    try:
        raw = _LOG_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    latest: dict[str, dict[str, Any]] = {}
    ordered: list[str] = []
    for line in raw:
        try:
            item = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(item, dict) or not item.get("id"):
            continue
        key = str(item["id"])
        if item.get("event") == "change":
            latest[key] = dict(item)
            ordered.append(key)
        elif key in latest and item.get("event") in ("test_result", "owner_approval"):
            latest[key].update({k: v for k, v in item.items() if k not in ("id", "event", "created_at")})
            latest[key]["last_updated_at"] = item.get("created_at")
    rows = [latest[key] for key in reversed(ordered) if key in latest]
    if entity_type:
        rows = [row for row in rows if row.get("entity_type") == entity_type]
    return rows[: max(1, min(500, int(limit)))]


__all__ = ["record_change", "update_test_status", "update_owner_approval", "list_changes"]
