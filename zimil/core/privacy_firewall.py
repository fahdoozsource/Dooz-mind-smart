"""Pattern-based outbound privacy scrubber (Record 39).

This firewall detects and redacts specific high-confidence secret/PII
patterns in chat payloads, tool arguments, and tool results before those
strings are sent onward. It is a defence-in-depth filter, NOT a guarantee
that every sensitive detail is detected or that prompts stay on-device:
when an external model/provider is selected, the remaining prompt content
is sent to that provider.

- managed keys, tokens, private keys, JWTs, credential assignments, and
  credential-bearing connection strings are replaced;
- personal absolute paths and email addresses are redacted;
- .env-style assignments and owner-defined denylist terms are redacted.

Findings are logged as kinds/counts only, without original content.
General coding help still works; only the patterns listed above are cut.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

BLOCKED = "[محجوب-خصوصية]"

_HARD_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private_key",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    ),
    ("managed_key", re.compile(r"sk-(?:proj-|ant-|live-)?[A-Za-z0-9_-]{16,}")),
    ("github_token", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("google_key", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("bearer", re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{12,}", re.I)),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|secret|password|passwd|pwd|client[_-]?secret)\b\s*[:=]\s*\S+"
        ),
    ),
    ("conn_string", re.compile(r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s:@/]+:[^\s/@]+@", re.I)),
    (
        "env_assignment",
        re.compile(r"(?m)^[ \t]*[A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASS|CREDENTIAL|AUTH)[A-Z0-9_]*\s*[:=]\s*\S{4,}"),
    ),
    ("personal_path", re.compile(r"/(?:home|Users)/[^/\s]+(?:/[^\s\"'<>]*)?")),
    ("windows_personal_path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9_.-]+(?:\\[^\s\"'<>]*)?")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
]

# internal storage identifiers that must never be spelled out to a model
_INTERNAL_TOKENS = (
    "memory.sqlite3",
    "memory_branches/",
    "auth_users",
    "owner_rules",
    "tool_audience.json",
    "generation_recipes.jsonl",
)


def _denylist() -> tuple[str, ...]:
    raw = (os.environ.get("ZIMIL_PRIVACY_DENYLIST") or "").strip()
    if not raw:
        return ()
    return tuple(t.strip() for t in raw.split(",") if t.strip())


def scrub_outbound(text: Any) -> tuple[str, dict[str, int]]:
    """Return (scrubbed_text, findings) where findings maps kind->count.

    Never raises; non-str input is coerced to str.
    """
    out = str(text or "")
    findings: dict[str, int] = {}
    for kind, pattern in _HARD_PATTERNS:
        count = len(pattern.findall(out))
        if count:
            findings[kind] = int(findings.get(kind, 0)) + count
            out = pattern.sub(BLOCKED, out)
    for token in _INTERNAL_TOKENS:
        if token in out:
            findings["internal_path"] = int(findings.get("internal_path", 0)) + out.count(token)
            out = out.replace(token, BLOCKED)
    for term in _denylist():
        if term and term in out:
            findings["denylist"] = int(findings.get("denylist", 0)) + out.count(term)
            out = out.replace(term, BLOCKED)
    return out, findings


def args_contain_secret(obj: Any) -> bool:
    """Deep-scan tool arguments for hard secret shapes (block the call)."""
    try:
        blob = json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        blob = str(obj or "")
    _clean, findings = scrub_outbound(blob)
    hard = {"private_key", "managed_key", "github_token", "aws_key", "google_key", "slack_token", "bearer", "jwt", "secret_assignment", "conn_string"}
    return any(k in findings for k in hard)


def record_findings(findings: dict[str, int], *, context: str = "") -> None:
    """Log a finding batch WITHOUT any original content (kinds/counts only)."""
    if not findings:
        return
    try:
        from zimil.core import config

        path = Path(config.DATA_DIR) / "privacy_findings.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "context": str(context or "")[:60],
            "findings": dict(sorted(findings.items())),
        }
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def scrub_deep(obj: Any, *, context: str = "") -> tuple[Any, dict[str, int]]:
    """Recursively scrub every string inside dicts/lists (tool results)."""
    totals: dict[str, int] = {}

    def _walk(value: Any) -> Any:
        if isinstance(value, str):
            clean, found = scrub_outbound(value)
            for k, v in found.items():
                totals[k] = int(totals.get(k, 0)) + v
            return clean
        if isinstance(value, dict):
            return {k: _walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_walk(v) for v in value]
        return value

    result = _walk(obj)
    if totals:
        record_findings(totals, context=context)
    return result, totals
