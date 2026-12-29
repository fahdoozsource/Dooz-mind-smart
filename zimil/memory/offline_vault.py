"""ZiMiL v2.4.2 Offline Self-Learning Vault (`offline_vault.py`):
- Stores sanitized local knowledge entries (Q&A, voice transcripts, code patterns, commands,
  Termux error->fix pairs) in `data/learning_vault.jsonl`.
- Strictly strips API keys/tokens/secrets before writing.
- Enables offline recall & future lightweight fine-tuning (LoRA / GGUF) without depending
  on external cloud APIs.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from zimil.core import config

_log = logging.getLogger(__name__)

DEFAULT_VAULT_PATH = config.DATA_DIR / "learning_vault.jsonl"
MAX_VAULT_ENTRIES = 5000

_REDACT_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z]{16,}|ghp_[0-9A-Za-z]{20,}|"
    r"sk-[0-9A-Za-z_\-]{16,}|\b\d{8,12}:[A-Za-z0-9_\-]{25,}\b|cfut_[0-9A-Za-z_\-]{20,})"
)


def _sanitize(text: str) -> str:
    return _REDACT_RE.sub("[REDACTED]", str(text or "")).strip()


def record_vault_entry(
    kind: str,
    prompt: str,
    response: str,
    *,
    domain: str = "general",
    source: str = "local",
    vault_path: Path | None = None,
) -> dict[str, Any]:
    """Append one sanitized learning record into the local offline JSONL vault."""
    p = vault_path or DEFAULT_VAULT_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    clean_q = _sanitize(prompt)[:1000]
    clean_a = _sanitize(response)[:2500]
    if len(clean_q) < 3 or len(clean_a) < 3:
        return {"ok": False, "error": "empty_entry"}
    entry = {
        "ts": int(time.time()),
        "kind": str(kind or "qa")[:24],
        "domain": str(domain or "general")[:32],
        "source": str(source or "local")[:32],
        "prompt": clean_q,
        "response": clean_a,
    }
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "entry": entry}


def get_vault_stats(vault_path: Path | None = None) -> dict[str, Any]:
    p = vault_path or DEFAULT_VAULT_PATH
    if not p.is_file():
        return {"ok": True, "count": 0, "domains": {}, "path": str(p)}
    count = 0
    domains: dict[str, int] = {}
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            count += 1
            try:
                dom = str(json.loads(line).get("domain") or "general")
                domains[dom] = domains.get(dom, 0) + 1
            except Exception as exc:
                _log.warning("إحصاء الڤولت: سطر JSON غير صالح (%s)", type(exc).__name__)
    return {"ok": True, "count": count, "domains": domains, "path": str(p)}


def search_vault_offline(query: str, limit: int = 5, vault_path: Path | None = None) -> list[dict[str, Any]]:
    """Fast zero-dependency keyword recall from the offline vault."""
    p = vault_path or DEFAULT_VAULT_PATH
    toks = [t for t in re.findall(r"[\w\u0600-\u06FF]+", str(query or "").lower()) if len(t) >= 2]
    if not p.is_file() or not toks:
        return []
    hits: list[tuple[int, dict[str, Any]]] = []
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception as exc:
                _log.warning("بحث الڤولت: سطر JSON غير صالح (%s)", type(exc).__name__)
                continue
            hay = (rec.get("prompt", "") + " " + rec.get("response", "")).lower()
            score = sum(1 for t in toks if t in hay)
            if score > 0:
                hits.append((score, rec))
    hits.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in hits[: max(1, min(20, int(limit)))]]
