"""Record 50 (owner): project previews — see it before it ships.

Whenever ZiMiL builds a website, app screen or game for the owner OR
any user, the work first lands here as a live PREVIEW: the person
opens it, interacts with the real thing (look, layout, performance,
navigation, tools), asks for edits, and only then approves it as
final. Revisions keep the same project id with a rising version —
nothing is final until somebody approves it.

Storage: metadata in ``data/projects.json``, each preview's HTML in
``data/previews/<id>/index.html``. The UI renders it inside a
sandboxed iframe (srcdoc) — preview code never runs in ZiMiL's own
origin.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from zimil.core.config import DATA_DIR

_LOCK = threading.Lock()
_INDEX_FILE = DATA_DIR / "projects.json"
_DIR = DATA_DIR / "previews"
MAX_HTML_CHARS = 2_000_000


def _read_index() -> list[dict[str, Any]]:
    try:
        data = json.loads(_INDEX_FILE.read_text(encoding="utf-8"))
        return list(data.get("projects") or []) if isinstance(data, dict) else []
    except Exception:
        return []


def _write_index(rows: list[dict[str, Any]]) -> None:
    _INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _INDEX_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"projects": rows[-300:]}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(_INDEX_FILE)


def _html_path(project_id: str) -> Path:
    return _DIR / project_id / "index.html"


def _slug(title_ar: str) -> str:
    s = re.sub(r"[^\w\-]+", "-", str(title_ar or "project").strip(), flags=re.U)
    return s.strip("-")[:40] or "project"


def create_preview(title_ar: str, kind: str, html: str, created_by: str) -> dict[str, Any]:
    """Save a new project preview (status=preview) and return its metadata."""
    html = str(html or "")
    if len(html) > MAX_HTML_CHARS:
        return {"ok": False, "error_ar": f"المعاينة كبيرة زيادة ({len(html)} حرف) — الحد الأقصى {MAX_HTML_CHARS}."}
    if not html.strip():
        return {"ok": False, "error_ar": "المعاينة فاضية — ابعت كود HTML حقيقي للعرض."}
    pid = f"{_slug(title_ar)}-{int(time.time())}-{uuid.uuid4().hex[:4]}"
    path = _html_path(pid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    now = time.time()
    meta = {"id": pid, "title_ar": str(title_ar or "مشروع بدون اسم")[:120],
            "kind": str(kind or "site")[:24], "status": "preview", "version": 1,
            "created_by": str(created_by or "owner"), "created_at": now,
            "updated_at": now}
    with _LOCK:
        rows = _read_index()
        rows.append(meta)
        _write_index(rows)
    return {"ok": True, "project": meta}


def list_projects(created_by: str | None = None, *, all_: bool = False) -> list[dict[str, Any]]:
    rows = _read_index()
    if not all_ and created_by:
        rows = [r for r in rows if str(r.get("created_by")) == str(created_by)]
    return list(reversed(rows))


def _find(project_id: str) -> dict[str, Any] | None:
    pid = str(project_id or "")
    for r in _read_index():
        if str(r.get("id")) == pid:
            return r
    return None


def can_access(meta: dict[str, Any], uid: str, is_owner: bool) -> bool:
    return bool(is_owner or str(meta.get("created_by")) == str(uid or ""))


def get_project(project_id: str) -> dict[str, Any]:
    """Metadata + current HTML (for the sandboxed preview frame)."""
    meta = _find(project_id)
    if meta is None:
        return {"ok": False, "error_ar": "المعاينة دي مش موجودة."}
    path = _html_path(str(meta["id"]))
    try:
        html = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        html = ""
    return {"ok": True, "project": dict(meta), "html": html}


def _mutate(project_id: str, **patch: Any) -> dict[str, Any] | None:
    with _LOCK:
        rows = _read_index()
        for r in rows:
            if str(r.get("id")) == str(project_id):
                r.update(patch)
                r["updated_at"] = time.time()
                _write_index(rows)
                return dict(r)
    return None


def approve_project(project_id: str) -> dict[str, Any]:
    """Mark a preview as the approved final version."""
    meta = _mutate(project_id, status="approved")
    if meta is None:
        return {"ok": False, "error_ar": "المعاينة دي مش موجودة."}
    return {"ok": True, "project": meta}


def revise_project(project_id: str, html: str) -> dict[str, Any]:
    """Replace the preview HTML (owner/creator asked for edits before
    final): version rises and status goes back to preview."""
    html = str(html or "")
    if len(html) > MAX_HTML_CHARS:
        return {"ok": False, "error_ar": f"النسخة كبيرة زيادة — الحد الأقصى {MAX_HTML_CHARS} حرف."}
    if not html.strip():
        return {"ok": False, "error_ar": "النسخة الجديدة فاضية."}
    meta = _find(project_id)
    if meta is None:
        return {"ok": False, "error_ar": "المعاينة دي مش موجودة."}
    path = _html_path(str(meta["id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    new_meta = _mutate(project_id, status="preview",
                       version=int(meta.get("version") or 1) + 1)
    return {"ok": True, "project": new_meta or meta}
