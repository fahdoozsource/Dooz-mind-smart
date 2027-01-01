"""Cross-domain change policy for ZiMiL knowledge, tools, skills and code.

This module provides deterministic metadata validation. It does not authorize
privileged actions or claim that a source is true merely because it is cited.
"""
from __future__ import annotations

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


def memory_admission(item: dict[str, Any]) -> dict[str, Any]:
    """Classify knowledge for reuse; a source label alone is never evidence."""
    required = ("source", "captured_at", "category", "access", "review_status")
    missing = [key for key in required if not _has_value(item.get(key))]
    evidence_rows = [
        row for row in (item.get("evidence") or [])
        if isinstance(row, dict)
        and _has_value(row.get("source") or row.get("url"))
        and _has_value(row.get("accessed_at") or row.get("captured_at"))
        and _has_value(row.get("passage") or row.get("snippet"))
    ] if isinstance(item.get("evidence"), list) else []
    if not evidence_rows:
        missing.append("evidence")
    status = str(item.get("review_status") or "candidate").lower()
    verified = status == "verified" and not missing and bool(evidence_rows)
    if missing:
        tier = "candidate_incomplete"
    elif verified:
        tier = "verified_reusable"
    else:
        tier = "candidate_review_required"
    return {
        "tier": tier,
        "reusable_without_fresh_search": verified and bool(item.get("freshness_valid", False)),
        "missing_metadata": missing,
        "evidence_records_count": len(evidence_rows),
        "requires_freshness_check": not bool(item.get("freshness_valid", False)),
        "requires_conflict_check": True,
        "requires_access_check": True,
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
