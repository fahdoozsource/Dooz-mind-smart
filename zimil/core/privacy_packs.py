"""ZiMiL v2.3.6 Modular Engine:
- Secret Redactor Live (scrubs secrets/cards/phones before external LLM calls)
- Workspace Snapshot ZIP exporter (strictly excludes .env, .git, DBs & secrets)
- Token & Cost Tracker (transparent benchmark estimate)
- Zimil Brain Packs (shareable topic-filtered .json knowledge packs)
- Live File Activity & Diff summary (Arena-style collapsible file cards)
"""

from __future__ import annotations

import io
import re
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any

# Ordered most-specific first
_REDACT_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("api_key", re.compile(r"\b(?:AIzaSy[0-9A-Za-z_\-]{25,}|gsk_[0-9A-Za-z]{25,}|sk-or-v1-[0-9a-f]{32,}|sk-[0-9A-Za-z_\-]{24,}|ghp_[0-9A-Za-z]{25,}|github_pat_[0-9A-Za-z_]{30,}|xox[baprs]-[0-9A-Za-z\-]{20,})\b"), "[REDACTED_API_KEY]"),
    ("bearer", re.compile(r"(Bearer\s+)[0-9A-Za-z._\-]{16,}", re.I), r"\1[REDACTED_TOKEN]"),
    ("secret_assign", re.compile(r"((?:password|passwd|secret|api[_-]?key|access[_-]?token|bot[_-]?token)\s*[:=]\s*['\"]?)([^\s'\"]{6,})", re.I), r"\1[REDACTED]"),
    ("card", re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[REDACTED_CARD]"),
    ("phone_eg", re.compile(r"(?<!\d)(?:\+?20[\s\-]?1[0125]\d{8}|01[0125]\d{8})(?!\d)"), "[REDACTED_PHONE]"),
]


def redact_secrets_live(text: str) -> tuple[str, dict[str, int]]:
    """Scrub secrets, passwords, card numbers & phone numbers before external API transmission."""
    out = str(text or "")
    counts: dict[str, int] = {}
    for label, pat, repl in _REDACT_RULES:
        def _sub(match: re.Match[str]) -> str:
            if label == "card":
                digits = re.sub(r"\D", "", match.group(0))
                if not (13 <= len(digits) <= 19):
                    return match.group(0)
            counts[label] = counts.get(label, 0) + 1
            return match.expand(repl)

        out = pat.sub(_sub, out)
    return out, counts


_EXCLUDED_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", ".arena", "data"}
_EXCLUDED_NAMES = {".env", ".server.pid"}
_EXCLUDED_EXTS = {".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".pyc", ".log", ".zip"}


def build_workspace_snapshot_zip(root_dir: Path, max_files: int = 250) -> bytes:
    """Create a clean, secret-free ZIP archive of workspace source & docs."""
    base = Path(root_dir).resolve()
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(base.rglob("*")):
            if count >= max_files:
                break
            if not p.is_file():
                continue
            rel = p.relative_to(base)
            if any(part in _EXCLUDED_DIRS for part in rel.parts):
                continue
            if p.name in _EXCLUDED_NAMES or p.name.startswith(".env.") and p.name != ".env.example":
                continue
            if p.suffix.lower() in _EXCLUDED_EXTS:
                continue
            if p.stat().st_size > 2 * 1024 * 1024:
                continue
            zf.write(p, arcname=str(rel))
            count += 1
    return buf.getvalue()


def compute_cost_tracker(memory_store: Any, db_path: Path) -> dict[str, Any]:
    """Transparent benchmark estimate of USD & token savings via Zimil local brain."""
    from zimil.brain.zimil_suite import compute_quota_savings

    sav = compute_quota_savings(memory_store, db_path)
    tokens_saved = int(sav.get("estimated_tokens_saved") or 0)
    # Conservative reference rate: $0.30 per 1M tokens (blended small/mid paid API benchmark)
    usd_saved = round((tokens_saved / 1_000_000.0) * 0.30, 5)
    egp_rate = 50.0  # Rough indicative FX label (explicitly marked as estimated!)
    return {
        **sav,
        "estimated_usd_saved": usd_saved,
        "estimated_egp_saved": round(usd_saved * egp_rate, 3),
        "pricing_note": "تقدير استرشادي بناءً على متوسط ~$0.30 لكل مليون توكن — ليس فاتورة فعلية.",
    }


def export_brain_pack(memory_store: Any, db_path: Path, tag: str = "") -> dict[str, Any]:
    """Export a clean shareable .json Brain Pack of verified lessons & playbooks."""
    from zimil.brain.zimil_suite import list_playbooks

    q_tag = (tag or "").strip().lower()
    lessons = memory_store.list_lessons(limit=200, status="verified")
    if q_tag:
        lessons = [
            l for l in lessons
            if q_tag in str(l.get("tags") or "").lower()
            or q_tag in str(l.get("title") or "").lower()
            or q_tag in str(l.get("plain_summary") or "").lower()
        ]
    playbooks = list_playbooks(db_path, limit=100)
    if q_tag:
        playbooks = [
            p for p in playbooks
            if q_tag in str(p.get("domain") or "").lower()
            or q_tag in str(p.get("title") or "").lower()
            or q_tag in str(p.get("steps") or "").lower()
        ]
    return {
        "pack_format": "zimil-brain-pack/v1",
        "topic": q_tag or "all",
        "exported_at": int(time.time()),
        "lessons": [
            {
                "kind": l.get("kind") or "pattern",
                "title": l.get("title") or "",
                "root_cause": l.get("root_cause") or "",
                "fix": l.get("fix") or "",
                "plain_summary": l.get("plain_summary") or "",
                "tags": l.get("tags") or "",
            }
            for l in lessons
        ],
        "playbooks": [
            {
                "title": p.get("title") or "",
                "domain": p.get("domain") or "general",
                "steps": p.get("steps") or "",
                "triggers": p.get("triggers") or "",
            }
            for p in playbooks
        ],
    }


def import_brain_pack(memory_store: Any, db_path: Path, pack: dict[str, Any]) -> dict[str, Any]:
    """Import a shareable Brain Pack safely into candidate/verified local storage."""
    from zimil.brain.zimil_suite import save_playbook

    if not isinstance(pack, dict) or pack.get("pack_format") != "zimil-brain-pack/v1":
        raise ValueError("صيغة حزمة المعرفة غير صالحة (المطلوب zimil-brain-pack/v1).")
    lessons_added = 0
    for item in (pack.get("lessons") or [])[:100]:
        t = str(item.get("title") or "").strip()
        if not t:
            continue
        ok = memory_store.save_lesson(
            str(item.get("kind") or "pattern"),
            t,
            str(item.get("root_cause") or ""),
            str(item.get("fix") or ""),
            status="candidate",  # Safety: imported packs land as candidate for owner/غربال review!
            plain_summary=str(item.get("plain_summary") or ""),
            tags=str(item.get("tags") or ""),
        )
        if ok:
            lessons_added += 1
    pbs_added = 0
    for pb in (pack.get("playbooks") or [])[:50]:
        try:
            if str(pb.get("title") or "").strip() and str(pb.get("steps") or "").strip():
                save_playbook(
                    db_path=db_path,
                    title=str(pb["title"]),
                    steps=str(pb["steps"]),
                    domain=str(pb.get("domain") or "general"),
                    triggers=str(pb.get("triggers") or ""),
                )
                pbs_added += 1
        except ValueError:
            continue
    return {"ok": True, "lessons_imported": lessons_added, "playbooks_imported": pbs_added}


def get_live_file_activity(root_dir: Path, limit: int = 18) -> dict[str, Any]:
    """Return Arena-style grouped live file activity (`+added / -removed` lines) from git."""
    base = Path(root_dir).resolve()
    items: list[dict[str, Any]] = []
    mode = "working_tree"
    try:
        ns = subprocess.run(
            ["git", "diff", "--numstat", "HEAD"],
            cwd=str(base), capture_output=True, text=True, timeout=5,
        )
        lines = [ln for ln in (ns.stdout or "").splitlines() if ln.strip()]
        if not lines:
            mode = "last_commit"
            ns = subprocess.run(
                ["git", "show", "--numstat", "--format=", "HEAD"],
                cwd=str(base), capture_output=True, text=True, timeout=5,
            )
            lines = [ln for ln in (ns.stdout or "").splitlines() if ln.strip()]
        for ln in lines[:limit]:
            parts = ln.split("\t")
            if len(parts) < 3:
                continue
            add_s, del_s, fname = parts[0], parts[1], parts[2]
            added = int(add_s) if add_s.isdigit() else 0
            deleted = int(del_s) if del_s.isdigit() else 0
            ext = Path(fname).suffix.lower()
            group = (
                "ui" if ext in {".html", ".css", ".js", ".svg"}
                else "docs" if ext in {".md", ".txt"}
                else "tests" if fname.startswith("tests/")
                else "scripts" if fname.startswith("scripts/")
                else "core"
            )
            items.append({"path": fname, "added": added, "deleted": deleted, "group": group})
    except Exception:
        pass
    total_add = sum(x["added"] for x in items)
    total_del = sum(x["deleted"] for x in items)
    return {
        "ok": True,
        "mode": mode,
        "total_files": len(items),
        "total_added": total_add,
        "total_deleted": total_del,
        "items": items,
    }
