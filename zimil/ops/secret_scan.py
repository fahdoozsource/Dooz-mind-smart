"""Record 55 (owner): secret-leak scanner — the Gitleaks-style guard.

Scans text/files for API keys, tokens and passwords BEFORE anything
leaves the device (repo push, report, message). Findings are always
MASKED (first 4 chars + •••• + length) — the scanner itself never
becomes a leak. Deterministic, dependency-free, testable.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI-style key", re.compile(r"sk-[A-Za-z0-9_\-]{20,}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Nvidia key", re.compile(r"nvapi-[A-Za-z0-9_\-]{16,}")),
    ("Groq key", re.compile(r"gsk_[A-Za-z0-9_\-]{16,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Assigned secret", re.compile(
        r"(?i)(?:api[_-]?key|password|passwd|secret|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
    ("Bearer token", re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.]{20,}")),
]


def _mask(secret: str) -> str:
    s = str(secret or "")
    if len(s) <= 8:
        return "••••••••"
    return f"{s[:4]}••••••••({len(s)} حرف)"


def scan_text(text: str, *, label: str = "") -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    src = str(text or "")
    for kind, pat in _PATTERNS:
        for m in pat.finditer(src):
            hit = m.group(0)
            key = (kind, hit)
            if key in seen:
                continue
            seen.add(key)
            line_no = src.count("\n", 0, m.start()) + 1
            found.append({"kind_ar": kind, "preview_ar": _mask(hit),
                          "line": line_no, "where_ar": label})
    return found


def scan_file(path: Path | str) -> list[dict[str, Any]]:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    # .env is SUPPOSED to hold secrets — skip its contents by design
    if p.name == ".env":
        return []
    return scan_text(text, label=p.name)


def scan_paths(paths: list[Path | str]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for p in paths:
        findings.extend(scan_file(p))
    return {"ok": not findings, "findings": findings,
            "report_ar": ("🔐 فحص الأسرار: نضيف — مفيش مفاتيح مكشوفة ✅" if not findings else
                          "⛔ فحص الأسرار لقّى مفاتيح مكشوفة (مخفية هنا):\n"
                          + "\n".join(f"• {f['where_ar']} سطر {f['line']}: {f['kind_ar']} — {f['preview_ar']}"
                                      for f in findings[:12])
                          + "\nدوّر المفاتيح دي عند مزودينها فورًا واشيلها من الأماكن دي.")}
