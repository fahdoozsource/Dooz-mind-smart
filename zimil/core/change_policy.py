"""Cross-domain change policy for ZiMiL knowledge, tools, skills and code.

This module provides deterministic metadata validation. It does not authorize
privileged actions or claim that a source is true merely because it is cited.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

_REQUIRED = ("owner", "interface", "dependencies", "preserve", "tests", "rollback")


def validate_change_record(record: dict[str, Any]) -> dict[str, Any]:
    """Validate a change proposal before review; return missing fields.

    Applies equally to code, UI, tools, skills, rules, lessons, knowledge,
    memory schemas, training material, agents and services.
    """
    if not isinstance(record, dict):
        return {"ok": False, "missing": list(_REQUIRED), "errors": ["record_must_be_object"]}
    missing = [key for key in _REQUIRED if not _has_value(record.get(key))]
    errors: list[str] = []
    if not _has_value(record.get("problem")):
        errors.append("problem_required")
    if not _has_value(record.get("scope")):
        errors.append("scope_required")
    if not _has_value(record.get("duplicate_check")):
        errors.append("duplicate_and_conflict_check_required")
    if not _has_value(record.get("replaced_item")):
        errors.append("state_replaced_item_or_none_explicitly")
    return {"ok": not missing and not errors, "missing": missing, "errors": errors}


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return True


def _parse_timestamp(value: Any) -> float | None:
    """Parse numeric or ISO-8601 evidence timestamps without guessing."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        stamp = float(value)
        return stamp if stamp > 0 else None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def freshness_check(item: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
    """Check evidence recency from recorded access timestamps, never a caller flag."""
    import time
    current = float(now if now is not None else time.time())
    try:
        max_age_days = max(1, min(3650, int(item.get("freshness_max_age_days") or 365)))
    except (TypeError, ValueError):
        max_age_days = 365
    stamps = []
    rows = item.get("evidence") if isinstance(item.get("evidence"), list) else []
    for row in rows:
        if isinstance(row, dict):
            stamp = _parse_timestamp(row.get("accessed_at") or row.get("captured_at"))
            if stamp is not None and stamp <= current + 86400:
                stamps.append(stamp)
    if not stamps:
        return {"freshness_valid": False, "freshness_status": "unknown", "age_days": None, "max_age_days": max_age_days}
    age_days = max(0.0, (current - max(stamps)) / 86400.0)
    valid = age_days <= max_age_days
    return {"freshness_valid": valid, "freshness_status": "fresh" if valid else "stale", "age_days": round(age_days, 2), "max_age_days": max_age_days}


def memory_admission(item: dict[str, Any]) -> dict[str, Any]:
    """Classify knowledge for reuse; evidence, freshness, access and owner review are separate gates."""
    required = ("source", "captured_at", "category", "access", "review_status")
    missing = [key for key in required if not _has_value(item.get(key))]
    access = str(item.get("access") or "").strip().lower()
    if access not in ("owner", "all"):
        missing.append("valid_access_scope")
    evidence_rows = [
        row for row in (item.get("evidence") or [])
        if isinstance(row, dict)
        and _has_value(row.get("source") or row.get("url"))
        and _parse_timestamp(row.get("accessed_at") or row.get("captured_at")) is not None
        and _has_value(row.get("passage") or row.get("snippet"))
    ] if isinstance(item.get("evidence"), list) else []
    if not evidence_rows:
        missing.append("evidence")
    status = str(item.get("review_status") or "candidate").lower()
    reviewer = str(item.get("reviewer") or "").strip()
    if status == "verified" and not reviewer:
        missing.append("reviewer")
    owner_approved = bool(item.get("owner_approved", False))
    if access == "all" and not owner_approved:
        missing.append("owner_approval")
    freshness = freshness_check({**item, "evidence": evidence_rows})
    verified = status == "verified" and not missing and bool(evidence_rows) and freshness["freshness_valid"]
    if missing:
        tier = "candidate_incomplete"
    elif not freshness["freshness_valid"]:
        tier = "candidate_stale" if freshness["freshness_status"] == "stale" else "candidate_freshness_unknown"
    elif verified:
        tier = "verified_reusable"
    else:
        tier = "candidate_review_required"
    return {
        "tier": tier,
        "reusable_without_fresh_search": verified,
        "missing_metadata": missing,
        "evidence_records_count": len(evidence_rows),
        **freshness,
        "requires_freshness_check": not freshness["freshness_valid"],
        "requires_conflict_check": True,
        "requires_access_check": True,
        "requires_owner_approval": access == "all" and not owner_approved,
    }

def owner_approval_gate(action: str, *, owner_approved: bool,
                        legally_permitted: bool, platform_permitted: bool,
                        within_configured_scope: bool) -> dict[str, Any]:
    """Approval is necessary for privileged actions, never a policy override."""
    permitted = (owner_approved and legally_permitted and platform_permitted
                 and within_configured_scope)
    return {
        "allowed": permitted,
        "requires_owner_approval": not owner_approved,
        "blocked_reasons": [
            reason for condition, reason in (
                (owner_approved, "owner_approval_missing"),
                (legally_permitted, "legal_basis_not_established"),
                (platform_permitted, "platform_policy_not_satisfied"),
                (within_configured_scope, "outside_owner_configured_scope"),
            ) if not condition
        ],
        "action": str(action),
    }
