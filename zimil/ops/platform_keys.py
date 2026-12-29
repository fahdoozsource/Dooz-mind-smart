"""Record 42 (owner): ZiMiL named platform keys.

The owner creates a key from the «🔑 مفاتيح المنصات» button, gives it a
name, and the plaintext is shown EXACTLY ONCE. Only its SHA-256 hash is
stored (data/platform_keys.json) so a leaked file never leaks a usable key.
External platforms connect with any live named key (or the legacy env
ZIMIL_API_KEY) exactly like they connect to Gemini/OpenAI; named-key
traffic always runs as a normal/public user, far from anything owner-only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import uuid
from typing import Any

from zimil.core.config import DATA_DIR

_LOCK = threading.Lock()
_FILE = DATA_DIR / "platform_keys.json"


def _load() -> list[dict[str, Any]]:
    try:
        raw = json.loads(_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [r for r in raw if isinstance(r, dict) and r.get("hash")]
    except Exception:
        pass
    return []


def _save(records: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_FILE)


def _hash(plain: str) -> str:
    return hashlib.sha256(str(plain or "").encode("utf-8")).hexdigest()


def _mask(plain_hint: str) -> str:
    s = str(plain_hint or "")
    return (s[:6] + "•••" + s[-3:]) if len(s) > 12 else "•••"


def generate_key(name: str) -> tuple[dict[str, Any], str]:
    """Create a fresh random named key. Returns (public_record, plaintext).

    The plaintext is returned once for the owner to copy; only its hash
    is ever persisted."""
    plain = "zimil-" + secrets.token_urlsafe(32)
    record = {
        "id": uuid.uuid4().hex[:12],
        "name": (str(name or "").strip() or "مفتاح منصة")[:60],
        "hash": _hash(plain),
        "hint": _mask(plain),
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "last_used": "",
        "uses": 0,
    }
    with _LOCK:
        records = _load()
        records.append(record)
        _save(records)
    return public_record(record), plain


def public_record(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": record.get("id", ""),
        "name": record.get("name", ""),
        "hint": record.get("hint", "•••"),
        "created": record.get("created", ""),
        "last_used": record.get("last_used", ""),
        "uses": int(record.get("uses") or 0),
    }


def list_keys() -> list[dict[str, Any]]:
    with _LOCK:
        return [public_record(r) for r in _load()]


def verify_key(plain: str) -> dict[str, Any] | None:
    """Return the public record when the plaintext matches a live named
    key (constant-time hash compare), else None. Counts the use."""
    given = _hash((plain or "").strip())
    if not given:
        return None
    with _LOCK:
        records = _load()
        for r in records:
            if hmac.compare_digest(str(r.get("hash") or ""), given):
                r["uses"] = int(r.get("uses") or 0) + 1
                r["last_used"] = time.strftime("%Y-%m-%d %H:%M")
                _save(records)
                return public_record(r)
    return None


def revoke_key(key_id: str) -> bool:
    with _LOCK:
        records = _load()
        kept = [r for r in records if str(r.get("id")) != str(key_id or "")]
        if len(kept) == len(records):
            return False
        _save(kept)
    return True


def has_any_key() -> bool:
    """True when at least one named key exists (env key checked separately)."""
    with _LOCK:
        return bool(_load())
