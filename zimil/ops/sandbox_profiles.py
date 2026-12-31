"""Record 39: multiple isolated sandbox profiles + ephemeral credentials.

The owner keeps several sealed test-box environments ("homes"), each with
its own specialisation:

- ``work``        — real project work (default for code verification)
- ``experiments`` — free trials and throwaway experiments
- ``media``       — media/design experiments
- ``web``         — web/research experiments

Ephemeral credential lifecycle (owner's strict rule): when an agent inside
a sandbox needs a credential/password/code/page access to finish a task,
it creates a *request* (purpose + profile). The owner is notified and may
supply the secret through the owner-only endpoint. The secret is held
device-locally (0600 file, 30-minute TTL), injected into exactly one
sandbox run's environment, and **wiped completely the moment it is used**
(or when it expires) — as if the sandbox never received it. Secrets never
travel through chat/tool arguments (the privacy firewall blocks those)
and are never logged or echoed back to any model.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from zimil.core import config

_LOCK = threading.Lock()
_STORE = config.DATA_DIR / "sandbox_credentials.json"
CREDENTIAL_TTL_SEC = 30 * 60

PROFILES: dict[str, dict[str, str]] = {
    "work": {"label": "الشغل الحقيقي", "desc": "مهام المشروع الفعلية وفحص الكود قبل التسليم."},
    "experiments": {"label": "التجارب والمحاولات", "desc": "تجارب حرة وأفكار مجرّبة — لا تلمس الشغل الحقيقي."},
    "media": {"label": "الوسائط والتصميم", "desc": "تجارب صوت وصورة وتصميم."},
    "web": {"label": "البحث والويب", "desc": "تجارب بحث وسحب بيانات."},
}


def _clean_profile(profile: str) -> str:
    p = str(profile or "work").strip().lower()
    return p if p in PROFILES else "work"


def profile_dir(profile: str) -> Path:
    return config.DATA_DIR / "sandboxes" / _clean_profile(profile)


def ensure_profile(profile: str) -> Path:
    d = profile_dir(profile)
    (d / "runs").mkdir(parents=True, exist_ok=True)
    return d


def list_profiles() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, meta in PROFILES.items():
        d = profile_dir(key)
        runs = d / "runs"
        n_runs = len(list(runs.iterdir())) if runs.exists() else 0
        out.append({"id": key, "label": meta["label"], "desc": meta["desc"], "runs": n_runs})
    return out


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(store: dict[str, Any]) -> None:
    _STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(tmp, 0o600)
    tmp.replace(_STORE)
    with contextlib.suppress(OSError):
        os.chmod(_STORE, 0o600)


def _sweep_locked(store: dict[str, Any]) -> bool:
    """Wipe expired secrets in place. Returns True if anything changed."""
    now = time.time()
    changed = False
    for req in store.values():
        if req.get("status") == "ready" and float(req.get("expires_at") or 0) <= now:
            req["secret"] = ""
            req["status"] = "expired"
            changed = True
    return changed


def request_credential(purpose: str, profile: str = "work") -> dict[str, Any]:
    """Agent side: ask the owner for a credential for one sandbox task."""
    rid = uuid.uuid4().hex[:12]
    now = time.time()
    prof = _clean_profile(profile)
    entry = {
        "request_id": rid,
        "purpose": str(purpose or "مهمة صندوق رمل")[:160],
        "profile": prof,
        "status": "pending",
        "created_at": now,
        "expires_at": 0.0,
        "secret": "",
    }
    with _LOCK:
        store = _load()
        _sweep_locked(store)
        store[rid] = entry
        _save(store)
    return {k: v for k, v in entry.items() if k != "secret"}


def set_credential(request_id: str, secret: str, ttl_sec: int = CREDENTIAL_TTL_SEC) -> bool:
    """Owner side: supply the secret for a pending request (owner endpoint only)."""
    secret = str(secret or "")
    if not secret:
        return False
    with _LOCK:
        store = _load()
        _sweep_locked(store)
        req = store.get(str(request_id or ""))
        if not req or req.get("status") != "pending":
            return False
        req["secret"] = secret
        req["status"] = "ready"
        req["expires_at"] = time.time() + max(60, min(3600, int(ttl_sec or CREDENTIAL_TTL_SEC)))
        _save(store)
    return True


def consume_credential(request_id: str = "", profile: str = "") -> dict[str, Any] | None:
    """Spend a ready credential exactly once: returns it and wipes it forever.

    Optionally scoped by profile when no explicit request_id is given (the
    oldest ready request for that profile home is consumed).
    """
    with _LOCK:
        store = _load()
        if _sweep_locked(store):
            _save(store)
            store = _load()
        chosen: dict[str, Any] | None = None
        if request_id:
            candidate = store.get(str(request_id))
            if candidate and candidate.get("status") == "ready":
                requested_profile = _clean_profile(profile) if profile else ""
                if not requested_profile or candidate.get("profile") == requested_profile:
                    chosen = candidate
        elif profile:
            prof = _clean_profile(profile)
            ready = [
                r for r in store.values()
                if r.get("status") == "ready" and r.get("profile") == prof
            ]
            ready.sort(key=lambda r: float(r.get("created_at") or 0))
            chosen = ready[0] if ready else None
        if not chosen:
            return None
        purpose = re.sub(r"[^A-Za-z0-9_]", "_", str(chosen.get("purpose") or "TASK")).upper()[:40] or "TASK"
        secret = str(chosen.get("secret") or "")
        # Complete wipe: the secret leaves the store in the same write that
        # hands it to the single sandbox run.
        chosen["secret"] = ""
        chosen["status"] = "consumed"
        chosen["consumed_at"] = time.time()
        _save(store)
    return {"purpose": purpose, "profile": chosen.get("profile") or "", "secret": secret}


def wipe_credential(request_id: str) -> bool:
    with _LOCK:
        store = _load()
        req = store.get(str(request_id or ""))
        if not req:
            return False
        req["secret"] = ""
        req["status"] = "wiped"
        _save(store)
    return True


def public_requests() -> list[dict[str, Any]]:
    """Owner-visible request list — never includes secret material."""
    with _LOCK:
        store = _load()
        if _sweep_locked(store):
            _save(store)
            store = _load()
    rows = []
    for req in sorted(store.values(), key=lambda r: float(r.get("created_at") or 0), reverse=True):
        rows.append(
            {
                "request_id": req.get("request_id"),
                "purpose": req.get("purpose"),
                "profile": req.get("profile"),
                "status": req.get("status"),
                "created_at": req.get("created_at"),
                "expires_at": req.get("expires_at"),
                "has_secret": bool(req.get("secret")),
            }
        )
    return rows[:50]


__all__ = [
    "PROFILES",
    "CREDENTIAL_TTL_SEC",
    "profile_dir",
    "ensure_profile",
    "list_profiles",
    "request_credential",
    "set_credential",
    "consume_credential",
    "wipe_credential",
    "public_requests",
]
