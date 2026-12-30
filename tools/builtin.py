"""Built-in safe tools for ZiMiL (زميل) (local sandbox + read-only GitHub API)."""

from __future__ import annotations

import ast
import base64
import json
import math
import operator
import os
import time
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from zimil.core import config
from tools.registry import ToolContext, ToolDefinition, ToolRegistry

_ALLOWED_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_ALLOWED_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_ALLOWED_FUNCS: dict[str, Any] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
}

_ALLOWED_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

_SENSITIVE_PARTS = {".git", ".env", "data", "__pycache__", ".venv", "venv"}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".sqlite3", ".sqlite3-wal", ".sqlite3-shm"}
_GH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_GH_URL_RE = re.compile(
    r"https?://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?(?:/(tree|blob)/([^/\s?#]+)(?:/([^\s?#]*))?)?(?:[/?#]|$)",
    re.IGNORECASE,
)


def safe_calc(expression: str) -> float | int:
    """Evaluate a math expression safely using AST (no eval, right-associative **)."""
    expr = (expression or "").strip()
    if not expr:
        raise ValueError("العملية الحسابية فارغة.")
    if len(expr) > 200:
        raise ValueError("العملية الحسابية طويلة جداً (الحد الأقصى 200 حرف).")
    expr = expr.replace("^", "**").replace("×", "*").replace("÷", "/")
    tree = ast.parse(expr, mode="eval")

    def _eval(node: ast.AST) -> float | int:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if isinstance(node.value, bool):
                raise ValueError("القيم المنطقية غير مسموحة.")
            return node.value
        if isinstance(node, ast.Name) and node.id in _ALLOWED_CONSTS:
            return _ALLOWED_CONSTS[node.id]
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY_OPS:
            return _ALLOWED_UNARY_OPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ZeroDivisionError("لا يمكن القسمة على صفر.")
            if isinstance(node.op, ast.Pow):
                if abs(right) > 1000 or abs(left) > 1e6:
                    raise ValueError("قيمة الأس أو الأساس أكبر من الحد الآمن.")
            value = _ALLOWED_BIN_OPS[type(node.op)](left, right)
            if isinstance(value, complex):
                raise ValueError("الناتج المركب غير مدعوم.")
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                raise ValueError("الناتج غير معرّف أو خارج النطاق.")
            return value
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
                raise ValueError("الدالة غير مسموح بها.")
            if node.keywords:
                raise ValueError("المعاملات المسماة غير مسموح بها.")
            args = [_eval(arg) for arg in node.args]
            if node.func.id == "sqrt" and args and args[0] < 0:
                raise ValueError("لا يمكن حساب الجذر التربيعي لعدد سالب.")
            result = _ALLOWED_FUNCS[node.func.id](*args)
            if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
                raise ValueError("الناتج غير معرّف أو خارج النطاق.")
            return result
        raise ValueError("تعبير غير مدعوم أو غير آمن.")

    out = _eval(tree)
    if isinstance(out, float) and out.is_integer() and abs(out) < 1e15:
        return int(out)
    return out


def _is_sensitive_path(rel_path: str) -> bool:
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    for part in parts:
        low = part.lower()
        if part in _SENSITIVE_PARTS or low.startswith(".env"):
            return True
        if "service_account" in low or "credentials" in low:
            return True
    name = parts[-1].lower() if parts else ""
    return any(name.endswith(sfx) for sfx in _SENSITIVE_SUFFIXES)


def _resolve_sandbox_path(rel_path: str) -> Path:
    base = config.BASE_DIR.resolve()
    raw = (rel_path or ".").strip().lstrip("/")
    target = (base / raw).resolve()
    try:
        rel = target.relative_to(base)
    except ValueError as exc:
        raise PermissionError("المسار خارج حدود مجلد المشروع.") from exc
    if _is_sensitive_path(str(rel)):
        raise PermissionError("غير مسموح بالوصول إلى هذا الملف أو المجلد الحساس.")
    return target


def parse_github_ref(ref: str, default_path: str = "", default_branch: str = "") -> dict[str, str]:
    """Parse owner/repo or a full github.com URL safely."""
    raw = (ref or "").strip().rstrip("/")
    if not raw:
        raise ValueError("يجب تحديد اسم المستودع أو رابط GitHub.")

    match = _GH_URL_RE.search(raw)
    if match:
        owner = match.group(1)
        repo = match.group(2)
        kind = (match.group(3) or "").lower()
        branch = match.group(4) or default_branch
        sub_path = (match.group(5) or default_path).strip("/")
    else:
        cleaned = raw.removeprefix("github.com/").strip("/")
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        pieces = [p for p in cleaned.split("/") if p]
        if len(pieces) < 2:
            raise ValueError("الصيغة الصحيحة: owner/repo أو رابط https://github.com/owner/repo")
        owner, repo = pieces[0], pieces[1]
        kind = ""
        branch = default_branch
        sub_path = "/".join(pieces[2:]) if len(pieces) > 2 else default_path.strip("/")

    if not _GH_SEGMENT_RE.match(owner) or not _GH_SEGMENT_RE.match(repo):
        raise ValueError("اسم المالك أو المستودع غير صالح.")
    if owner in (".", "..") or repo in (".", ".."):
        raise ValueError("اسم المالك أو المستودع غير صالح.")
    return {
        "owner": owner,
        "repo": repo,
        "full_name": f"{owner}/{repo}",
        "kind": kind,
        "branch": branch.strip(),
        "path": sub_path.strip("/"),
    }


def _github_api_get(api_path: str) -> Any:
    """Perform a strictly scoped read-only GET against api.github.com."""
    allowed_prefixes = ("/repos/", "/user/repos", "/users/")
    if not api_path.startswith(allowed_prefixes):
        raise ValueError("نقطة GitHub غير مسموح بها.")
    url = "https://api.github.com" + api_path
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"ZimilDooZ/{config.APP_VERSION}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = config.get_github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        try:
            code = exc.code
        finally:
            exc.close()
        if code == 401:
            raise RuntimeError("رمز GITHUB_TOKEN غير صالح أو منتهي الصلاحية.") from exc
        if code == 404:
            raise RuntimeError("المستودع أو الملف أو الحساب غير موجود (المستودعات الخاصة تحتاج GITHUB_TOKEN للقراءة فقط).") from exc
        if code == 403:
            raise RuntimeError("تم رفض الطلب أو تجاوز حد GitHub المؤقت (أضف GITHUB_TOKEN للقراءة فقط لرفع الحد).") from exc
        raise RuntimeError(f"خطأ من GitHub API: HTTP {code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"تعذر الاتصال بـ GitHub: {exc.reason}") from exc


def _tool_github_list_account_repos(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    username = str(args.get("username") or config.get_github_username()).strip()
    token = config.get_github_token()
    if token and not str(args.get("username") or "").strip():
        api_path = "/user/repos?per_page=50&sort=updated&affiliation=owner,collaborator"
        auth_mode = "token"
    elif token and username:
        # Still try /user/repos when the configured token owns/accesses private repos.
        api_path = "/user/repos?per_page=50&sort=updated&affiliation=owner,collaborator"
        auth_mode = "token"
    else:
        if not username:
            return {
                "ok": False,
                "error": "أدخل اسم مستخدم GitHub (مثل fahdoozsource) أو أضف GITHUB_TOKEN لقراءة المستودعات الخاصة.",
            }
        if not _GH_SEGMENT_RE.match(username) or username in (".", ".."):
            raise ValueError("اسم مستخدم GitHub غير صالح.")
        api_path = f"/users/{urllib.parse.quote(username, safe='')}/repos?per_page=50&sort=updated"
        auth_mode = "public"

    data = _github_api_get(api_path)
    repos = []
    if isinstance(data, list):
        for item in data[:50]:
            repos.append(
                {
                    "name": item.get("name") or "",
                    "full_name": item.get("full_name") or "",
                    "description": (item.get("description") or "")[:140],
                    "private": bool(item.get("private")),
                    "language": item.get("language") or "",
                    "default_branch": item.get("default_branch") or "main",
                    "updated_at": item.get("updated_at") or "",
                }
            )
    return {
        "ok": True,
        "auth_mode": auth_mode,
        "username": username,
        "count": len(repos),
        "repos": repos,
    }


def _tool_github_repo_tree(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    raw_repo = str(args.get("repo") or ctx.session_repo or "").strip()
    if not raw_repo:
        return {"ok": False, "error": "لا يوجد مستودع GitHub مرتبط بهذه المحادثة. اربط واحداً أولاً."}
    branch = str(args.get("branch") or "").strip()
    ref = parse_github_ref(raw_repo, default_branch=branch)
    use_branch = ref["branch"]
    if not use_branch:
        info = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}")
        use_branch = str(info.get("default_branch") or "main")
    data = _github_api_get(
        f"/repos/{ref['owner']}/{ref['repo']}/git/trees/{urllib.parse.quote(use_branch, safe='')}?recursive=1"
    )
    items = []
    for node in (data.get("tree") or []):
        node_path = str(node.get("path") or "")
        if not node_path or _is_sensitive_path(node_path):
            continue
        if "node_modules/" in node_path:
            continue
        items.append(
            {
                "path": node_path,
                "type": "dir" if node.get("type") == "tree" else "file",
                "size": int(node.get("size") or 0),
            }
        )
        if len(items) >= 200:
            break
    return {
        "ok": True,
        "repo": ref["full_name"],
        "branch": use_branch,
        "truncated": bool(data.get("truncated")) or len(items) >= 200,
        "count": len(items),
        "entries": items,
    }


def _encode_repo_path(path: str) -> str:
    return "/".join(urllib.parse.quote(part, safe="") for part in path.strip("/").split("/") if part)


def _tool_calc_eval(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    expression = str(args.get("expression") or "").strip()
    value = safe_calc(expression)
    return {"expression": expression, "result": value}


def _tool_github_status(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    try:
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(config.BASE_DIR),
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        ).strip()
        status = subprocess.check_output(
            ["git", "status", "-sb"],
            cwd=str(config.BASE_DIR),
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        ).strip()
        last_commit = subprocess.check_output(
            ["git", "log", "-n", "1", "--oneline"],
            cwd=str(config.BASE_DIR),
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        ).strip()
        return {
            "ok": True,
            "git_available": True,
            "branch": branch,
            "status": status,
            "last_commit": last_commit,
            "dirty": len(status.splitlines()) > 1,
        }
    except Exception as exc:
        # Record 48 (CI fix): a STATUS probe must report, not crash — in a
        # fresh checkout/archive (no .git) or detached CI workspace git may
        # be unavailable; that is a truthful status, not a request failure.
        return {
            "ok": True,
            "git_available": False,
            "branch": "", "status": "", "last_commit": "", "dirty": False,
            "hint_ar": f"مفيش مستودع Git مقروء هنا حاليًا ({type(exc).__name__}) — الحالة دي بتظهر لما زميل يشتغل جوه مستودع حقيقي.",
        }


def _tool_github_repo_info(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    raw_repo = str(args.get("repo") or ctx.session_repo or "").strip()
    if not raw_repo:
        return {"ok": False, "error": "لا يوجد مستودع GitHub مرتبط بهذه المحادثة. اربط واحداً أولاً."}
    ref = parse_github_ref(raw_repo)
    info = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}")
    commits_raw = []
    try:
        commits_data = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}/commits?per_page=5")
        if isinstance(commits_data, list):
            for c in commits_data[:5]:
                commits_raw.append(
                    {
                        "sha": str(c.get("sha") or "")[:7],
                        "message": str(((c.get("commit") or {}).get("message")) or "").splitlines()[0][:120],
                    }
                )
    except Exception:
        pass
    return {
        "ok": True,
        "repo": ref["full_name"],
        "description": info.get("description") or "",
        "default_branch": info.get("default_branch") or "main",
        "language": info.get("language") or "",
        "private": bool(info.get("private")),
        "stars": int(info.get("stargazers_count") or 0),
        "updated_at": info.get("updated_at") or "",
        "recent_commits": commits_raw,
    }


def _tool_github_list_repo(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    raw_repo = str(args.get("repo") or ctx.session_repo or "").strip()
    if not raw_repo:
        return {"ok": False, "error": "لا يوجد مستودع GitHub مرتبط بهذه المحادثة. اربط واحداً أولاً."}
    path = str(args.get("path") or args.get("dir") or args.get("directory") or args.get("folder") or "").strip()
    branch = str(args.get("branch") or "").strip()
    ref = parse_github_ref(raw_repo, default_path=path, default_branch=branch)
    target_path = ref["path"]
    if target_path and _is_sensitive_path(target_path):
        raise PermissionError("غير مسموح باستعراض ملف أو مجلد حساس.")

    api_path = f"/repos/{ref['owner']}/{ref['repo']}/contents"
    if target_path:
        api_path += "/" + _encode_repo_path(target_path)
    if ref["branch"]:
        api_path += "?ref=" + urllib.parse.quote(ref["branch"], safe="")

    data = _github_api_get(api_path)
    if isinstance(data, dict):
        # Caller passed a file path instead of a directory.
        return {
            "ok": True,
            "repo": ref["full_name"],
            "path": target_path,
            "type": "file",
            "size": int(data.get("size") or 0),
            "note": "هذا مسار ملف؛ استخدم github_read_file لقراءة محتواه.",
        }

    entries = []
    for item in data[:120]:
        item_path = str(item.get("path") or "")
        if _is_sensitive_path(item_path):
            continue
        entries.append(
            {
                "name": item.get("name") or "",
                "path": item_path,
                "type": item.get("type") or "file",
                "size": int(item.get("size") or 0),
            }
        )
    entries.sort(key=lambda e: (e["type"] != "dir", str(e["name"]).lower()))
    return {
        "ok": True,
        "repo": ref["full_name"],
        "branch": ref["branch"] or "default",
        "path": target_path or "/",
        "count": len(entries),
        "entries": entries,
    }


def _tool_github_read_file(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    raw_repo = str(args.get("repo") or ctx.session_repo or "").strip()
    if not raw_repo:
        return {"ok": False, "error": "لا يوجد مستودع GitHub مرتبط بهذه المحادثة. اربط واحداً أولاً."}
    path = str(
        args.get("path")
        or args.get("file_path")
        or args.get("filepath")
        or args.get("file")
        or args.get("filename")
        or args.get("target_path")
        or ""
    ).strip()
    branch = str(args.get("branch") or "").strip()
    ref = parse_github_ref(raw_repo, default_path=path, default_branch=branch)
    target_path = ref["path"]
    if not target_path:
        raise ValueError(
            f'يجب تحديد مسار الملف داخل المستودع عبر معامل path، مثال: {{"repo":"{ref["full_name"]}","path":"README.md"}}'
        )
    if _is_sensitive_path(target_path):
        raise PermissionError("غير مسموح بقراءة ملف حساس أو مفتاح اعتماد.")

    api_path = f"/repos/{ref['owner']}/{ref['repo']}/contents/{_encode_repo_path(target_path)}"
    if ref["branch"]:
        api_path += "?ref=" + urllib.parse.quote(ref["branch"], safe="")
    data = _github_api_get(api_path)
    if not isinstance(data, dict) or data.get("type") != "file":
        return {"ok": False, "error": "المسار المطلوب ليس ملفاً نصياً."}

    raw_size = int(data.get("size") or 0)
    if raw_size > 256_000:
        return {"ok": False, "error": f"الملف كبير جداً ({raw_size} بايت). الحد الأقصى 256 كيلوبايت."}

    encoded = str(data.get("content") or "")
    if data.get("encoding") == "base64":
        decoded = base64.b64decode(encoded).decode("utf-8", errors="replace")
    else:
        decoded = encoded
    truncated = len(decoded) > 16000
    return {
        "ok": True,
        "repo": ref["full_name"],
        "path": target_path,
        "branch": ref["branch"] or "default",
        "size": raw_size,
        "truncated": truncated,
        "content": decoded[:16000],
    }


def _tool_system_health(_args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if callable(ctx.status_fn):
        return {"ok": True, **ctx.status_fn()}
    return {
        "ok": True,
        "app": config.APP_NAME,
        "version": config.APP_VERSION,
        "mode": "live" if config.has_live_provider() else "demo",
    }

def _tool_design_check(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 30: let ZiMiL self-check the project design from chat.

    Runs the zero-dependency static design audit (scripts/design_audit.py):
    fetch-path coverage for the bundled APK, health-banner lifecycle, phone
    layout markers (composer wrap / avatar stack), adaptive-icon safe zone,
    design-token drift, and WCAG contrast. Read-only; works on the phone
    server itself with no browser required.
    """
    import importlib.util

    root = Path(__file__).resolve().parents[1]
    audit_path = root / "scripts" / "design_audit.py"
    if not audit_path.is_file():
        return {"ok": False, "error": "أداة فحص التصميم غير موجودة على هذا الجهاز."}
    spec = importlib.util.spec_from_file_location("zimil_design_audit", str(audit_path))
    if spec is None or spec.loader is None:
        return {"ok": False, "error": "تعذّر تحميل أداة فحص التصميم."}
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    issues = mod.audit_ui(root)
    if issues:
        summary = "⚠️ فحص التصميم لقى " + str(len(issues)) + " مشكلة:\n" + "\n".join("- " + i for i in issues)
    else:
        summary = "✅ فحص التصميم سليم: تغطية مسارات الاتصال، إعادة فحص الصحة، التفاف شريط الأدوات، تكديس المجسّم، منطقة أمان الأيقونة، التوكنز، والتباين — كلها تمام."
    return {"ok": not issues, "issues": issues, "summary": summary}


def _tool_memory_search(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    limit = max(1, min(15, int(args.get("limit") or 5)))
    if ctx.memory_api is None:
        return {"ok": False, "error": "واجهة الذاكرة غير متصلة."}
    # Record 39: non-owner actors only ever search owner-approved public items.
    _aud = None if str(getattr(ctx, "user_role", "") or "") == "owner" else "all"
    items = ctx.memory_api.search_lessons(query=query, limit=limit, audience=_aud)
    return {"ok": True, "query": query, "count": len(items), "items": items}


def _tool_autonomous_training(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 41: ZiMiL trains/exams himself on trusted practice platforms.

    Fetches a practice page (owner-given URL, or auto-searches a curated
    trusted source for the skill), solves its questions, scores honestly
    (page answer key or five-round self-check), and retries missed
    questions in later rounds until the target (default 100%) or the round
    budget ends. Returns the full report with the five-round audit.
    """
    from zimil.ops.training_lab import run_training

    return run_training(
        skill=str(args.get("skill") or "programming"),
        url=(str(args.get("url") or "").strip() or None),
        auto_search=bool(args.get("auto_search", True)),
        target=float(args.get("target") or 100),
        max_rounds=int(args.get("max_rounds") or 3),
        limit=int(args.get("limit") or 10),
    )


def _tool_knowledge_lookup(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 39: instant local retrieval from the sourced knowledge base.

    Stored information is answered immediately from disk — no model key is
    called. Only when nothing is stored should ZiMiL use live models/web,
    and then save the verified result back into the base.
    """
    from zimil.ops.knowledge_base import lookup as _kb_lookup

    query = str(args.get("query") or "").strip()
    if not query:
        return {"ok": False, "error": "اكتب سؤالك أو كلمته المفتاحية."}
    limit = max(1, min(10, int(args.get("limit") or 5)))
    audience = None if str(getattr(ctx, "user_role", "") or "") == "owner" else "all"
    hits = _kb_lookup(query, audience=audience, limit=limit)
    return {
        "ok": True,
        "source": "local-knowledge-base" if hits else "not-stored",
        "count": len(hits),
        "items": [
            {
                "title": h.get("title"),
                "body": h.get("body"),
                "topic": h.get("topic"),
                "source": h.get("source"),
            }
            for h in hits
        ],
        "hint": (
            "دي معلومة مخزّنة موثّقة المصدر — ردّ بها فوراً من غير أي موديل خارجي."
            if hits
            else "المعلومة مش مخزّنة بعد — ابحث بموديل/ويب وبعدين احفظ الناتج الموثّق في القاعدة."
        ),
    }


def _tool_sessions_search(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.chats_api is None:
        return {"ok": False, "error": "واجهة المحادثات غير متصلة."}
    query = str(args.get("query") or "").strip()
    limit = max(1, min(10, int(args.get("limit") or 5)))
    hits = ctx.chats_api.search_other_sessions(
        query=query,
        exclude_chat_id=ctx.chat_id,
        user_id=ctx.user_id,
        user_role=ctx.user_role,
        limit=limit,
    )
    return {"ok": True, "query": query, "count": len(hits), "sessions": hits}


def _tool_memory_save(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.memory_api is None:
        return {"ok": False, "error": "واجهة الذاكرة غير متصلة."}
    kind = str(args.get("kind") or "general").strip()
    title = str(args.get("title") or "").strip()
    root_cause = str(args.get("root_cause") or "").strip()
    fix = str(args.get("fix") or "").strip()
    if not title or not fix:
        return {"ok": False, "error": "يجب تحديد العنوان والحل على الأقل."}
    saved = ctx.memory_api.save_lesson(kind=kind, title=title, root_cause=root_cause, fix=fix)
    return {"ok": True, "saved": saved, "title": title}


def _tool_file_list(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    rel_path = str(args.get("path") or ".").strip()
    target = _resolve_sandbox_path(rel_path)
    if not target.exists() or not target.is_dir():
        return {"ok": False, "error": "المجلد غير موجود."}
    entries: list[dict[str, Any]] = []
    for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if _is_sensitive_path(str(item.relative_to(config.BASE_DIR.resolve()))):
            continue
        rel = str(item.relative_to(config.BASE_DIR.resolve()))
        entries.append(
            {
                "name": item.name,
                "path": rel,
                "type": "dir" if item.is_dir() else "file",
                "size": item.stat().st_size if item.is_file() else 0,
            }
        )
    return {"ok": True, "path": rel_path, "entries": entries[:100]}


def _tool_file_read(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    rel_path = str(args.get("path") or "").strip()
    if not rel_path:
        return {"ok": False, "error": "يجب تحديد مسار الملف."}
    target = _resolve_sandbox_path(rel_path)
    if not target.exists() or not target.is_file():
        return {"ok": False, "error": "الملف غير موجود."}
    data = target.read_text(encoding="utf-8", errors="replace")
    truncated = len(data) > 12000
    return {
        "ok": True,
        "path": str(target.relative_to(config.BASE_DIR.resolve())),
        "truncated": truncated,
        "content": data[:12000],
    }


_PLUGIN_RISK_PATTERNS = (
    ("os.system", "تشغيل أوامر شيل مباشرة"),
    ("subprocess", "استدعاء عمليات نظام خارجية"),
    ("eval(", "تنفيذ نص ككود (خطر حقن)"),
    ("exec(", "تنفيذ نص ككود (خطر حقن)"),
    ("shutil.rmtree", "حذف مجلدات كاملة"),
    (".env", "قراءة محتملة لملف الأسرار"),
    ("GITHUB_TOKEN", "الوصول لتوكن GitHub"),
    ("GEMINI_API_KEY", "الوصول لمفتاح Gemini"),
    ("socket.", "اتصال شبكي منخفض المستوى"),
)



# ── Record 32: professional coding tools the owner approved (edit/grep/glob/diff/terminal) ──

_TERMINAL_DENY = (
    "rm -rf /", "rm -rf /*", "mkfs", "dd if=", "shutdown", "reboot", "halt", "poweroff",
    ":(){", "chmod -r /", "chown -r /", "> /dev/sd", "curl | sh", "curl | bash",
    "wget | sh", "wget | bash", "/etc/passwd", ".ssh/",
)


def _post_edit_verify(target: Path, text: str) -> dict[str, Any]:
    """Record 32g hook: after ZiMiL edits a code file, auto-verify it —
    Python syntax + duplicate top-level defs, JS via node --check when
    available. Never raises; the edit itself already succeeded, this only
    reports problems loudly so they get fixed immediately."""
    out: dict[str, Any] = {"ok": True, "problems": []}
    try:
        suffix = target.suffix.lower()
        if suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                out["ok"] = False
                out["problems"].append(f"syntax error: {exc.msg} (line {exc.lineno})")
                return out
            seen: dict[str, int] = {}
            dups: list[str] = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    seen[node.name] = seen.get(node.name, 0) + 1
                    if seen[node.name] == 2:
                        dups.append(node.name)
            if dups:
                out["ok"] = False
                out["problems"].append("تعريفات مكررة على المستوى الأعلى: " + "، ".join(dups[:6]))
        elif suffix == ".js":
            import shutil

            node = shutil.which("node")
            if node:
                proc = subprocess.run([node, "--check", str(target)], capture_output=True, text=True, timeout=15)
                if proc.returncode != 0:
                    out["ok"] = False
                    out["problems"].append("node --check فشل: " + ((proc.stderr or proc.stdout or "")[:200]))
    except Exception as exc:  # pragma: no cover - the hook must never break edits
        out["problems"].append(f"verify skipped: {exc}")
    return out


def _tool_file_edit(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    rel_path = str(args.get("path") or "").strip()
    find = str(args.get("find") or "")
    replace = str(args.get("replace") or "")
    if not rel_path or not find:
        return {"ok": False, "error": "لازم path و find."}
    target = _resolve_sandbox_path(rel_path)
    if not target.is_file():
        return {"ok": False, "error": "الملف غير موجود."}
    text = target.read_text(encoding="utf-8", errors="replace")
    count = text.count(find)
    if count == 0:
        return {"ok": False, "error": "النص المطلوب مش موجود في الملف."}
    if count > 1 and not bool(args.get("replace_all")):
        return {"ok": False, "error": f"النص موجود {count} مرة — حدّد موضعاً أدق أو استخدم replace_all=true."}
    new_text = text.replace(find, replace)
    target.write_text(new_text, encoding="utf-8")
    return {"ok": True, "path": rel_path, "replacements": count, "verify": _post_edit_verify(target, new_text)}


def _tool_grep_search(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    import re as _re

    pattern = str(args.get("pattern") or "").strip()
    if not pattern:
        return {"ok": False, "error": "لازم pattern."}
    try:
        rx = _re.compile(pattern)
    except _re.error as exc:
        return {"ok": False, "error": f"نمط بحث غير صالح: {exc}"}
    root = _resolve_sandbox_path(str(args.get("path") or "."))
    base = config.BASE_DIR.resolve()
    exts = {".py", ".js", ".html", ".css", ".md", ".txt", ".sh", ".json", ".yml", ".yaml"}
    hits: list[dict[str, Any]] = []
    for p in root.rglob("*"):
        if len(hits) >= 50:
            break
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        try:
            rel = str(p.relative_to(base))
        except ValueError:
            continue
        if _is_sensitive_path(rel):
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            if rx.search(line):
                hits.append({"path": rel, "line": i, "text": line.strip()[:160]})
                if len(hits) >= 50:
                    break
    return {"ok": True, "matches": hits, "count": len(hits)}


def _tool_glob_files(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    import fnmatch as _fn

    pattern = str(args.get("pattern") or "*").strip() or "*"
    root = _resolve_sandbox_path(str(args.get("path") or "."))
    base = config.BASE_DIR.resolve()
    out: list[dict[str, Any]] = []
    for p in root.rglob("*"):
        try:
            rel = str(p.relative_to(base))
        except ValueError:
            continue
        if _is_sensitive_path(rel):
            continue
        if _fn.fnmatch(rel, pattern) or _fn.fnmatch(p.name, pattern):
            out.append({"path": rel, "type": "dir" if p.is_dir() else "file"})
            if len(out) >= 100:
                break
    return {"ok": True, "files": out, "count": len(out)}


def _tool_text_diff(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    import difflib as _dl

    a = str(args.get("a") or "")
    b = str(args.get("b") or "")
    if args.get("path") and "new_text" in args:
        target = _resolve_sandbox_path(str(args.get("path") or ""))
        if not target.is_file():
            return {"ok": False, "error": "الملف غير موجود."}
        a = target.read_text(encoding="utf-8", errors="replace")
        b = str(args.get("new_text") or "")
    diff = "\n".join(
        _dl.unified_diff(a.splitlines(), b.splitlines(), fromfile="قبل", tofile="بعد", lineterm="")
    )
    return {"ok": True, "diff": diff[:8000], "changed": bool(diff)}


def _tool_terminal_exec(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    import subprocess as _sp

    if getattr(ctx, "user_role", "") != "owner":
        return {"ok": False, "error": "تنفيذ الأوامر الطرفية للمالك فقط وبموافقته الصريحة."}
    cmd = str(args.get("command") or "").strip()
    if not cmd:
        return {"ok": False, "error": "لازم command."}
    low = cmd.lower()
    if any(d in low for d in _TERMINAL_DENY):
        return {"ok": False, "error": "الأمر ده ممنوع لأسباب الأمان."}
    try:
        proc = _sp.run(
            cmd, shell=True, cwd=str(config.BASE_DIR), timeout=30,
            capture_output=True, text=True,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-6000:],
            "stderr": (proc.stderr or "")[-2000:],
        }
    except _sp.TimeoutExpired:
        return {"ok": False, "error": "الأمر أخد أكتر من 30 ثانية واتوقف."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _tool_owner_notify(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 32b: ZiMiL proactively pings the owner (bell) when he wants
    to ask/discuss something — owner taps and replies in the private room."""
    if getattr(ctx, "user_role", "") != "owner":
        return {"ok": False, "error": "تنبيهات المالك للمالك فقط."}
    store = getattr(getattr(ctx, "memory_api", None), "notify_store", None)
    if store is None:
        return {"ok": False, "error": "مخزن التنبيهات مش مربوط دلوقتي."}
    title = str(args.get("title") or "").strip()[:160]
    body = str(args.get("body") or "").strip()[:3000]
    if not title and not body:
        return {"ok": False, "error": "اكتب عنوان التنبيه أو محتواه الأول."}
    n = store.create(
        title=title or "زميل عايز يكلمك في حاجة",
        body=body,
        kind=str(args.get("kind") or "ask")[:40],
        chat_id=str(getattr(ctx, "chat_id", "") or ""),
    )
    return {"ok": True, "notification": n, "message": "🔔 التنبيه وصل — المالك هيدخل يرد عليك في الغرفة الخاصة."}


def _tool_web_search(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    from zimil.providers.providers_extra import safe_web_search

    return safe_web_search(str(args.get("query") or ""), max_results=5)


def _tool_open_phone_url(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    import shutil
    import subprocess

    raw = str(args.get("url") or "").strip()
    if not raw.startswith("https://") or len(raw) > 800:
        return {"ok": False, "error": "مسموح فقط بروابط https:// آمنة."}
    if any(ch in raw for ch in ("\n", "\r", "\x00", "`", ";")):
        return {"ok": False, "error": "الرابط يحتوي على رموز غير آمنة."}
    opener = shutil.which("termux-open-url")
    if not opener:
        return {
            "ok": False,
            "error": "الأمر termux-open-url غير مثبت. افتح الرابط يدوياً أو ثبّت: pkg install termux-api",
            "url": raw,
        }
    try:
        subprocess.Popen([opener, raw], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "opened": raw, "note": "تم إرسال الرابط إلى نظام أندرويد لفتحه."}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "url": raw}


def inspect_github_plugin(raw_repo: str) -> dict[str, Any]:
    """Read-only security audit of a candidate GitHub plugin repository (NEVER executes code)."""
    ref = parse_github_ref(raw_repo)
    info = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}")
    branch = str(info.get("default_branch") or "main")
    tree_data = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1")
    py_files = [
        str(e.get("path") or "")
        for e in (tree_data.get("tree") or [])
        if e.get("type") == "blob" and str(e.get("path") or "").endswith(".py") and not _is_sensitive_path(str(e.get("path") or ""))
    ][:6]

    findings: list[dict[str, str]] = []
    for fpath in py_files:
        try:
            fdata = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}/contents/{_encode_repo_path(fpath)}?ref={urllib.parse.quote(branch, safe='')}")
            content = base64.b64decode(fdata.get("content") or "").decode("utf-8", errors="replace")[:40000]
            for token, desc in _PLUGIN_RISK_PATTERNS:
                if token in content:
                    findings.append({"file": fpath, "pattern": token, "reason": desc})
        except Exception:
            continue

    risk_level = "high" if any(f["pattern"] in ("os.system", "eval(", "exec(", ".env", "GITHUB_TOKEN", "GEMINI_API_KEY") for f in findings) else ("medium" if findings else "low")
    return {
        "ok": True,
        "repo": ref["full_name"],
        "branch": branch,
        "description": str(info.get("description") or "")[:240],
        "py_files_scanned": py_files,
        "findings": findings[:20],
        "risk_level": risk_level,
        "install_policy": "تُثبّت كمقفولة (disabled) داخل tools/plugins/ فقط بعد موافقة المالك الصريحة.",
    }


def _tool_plugin_inspect_github(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    raw_repo = str(args.get("repo") or "").strip()
    if not raw_repo:
        return {"ok": False, "error": "حدد رابط أو اسم مستودع الأداة (owner/repo)."}
    return inspect_github_plugin(raw_repo)


def _github_api_write(method: str, api_path: str, payload: dict[str, Any], token: str) -> Any:
    """Owner-only scoped write helper used EXCLUSIVELY by create_github_pr_safe (never main/master)."""
    if not token:
        raise PermissionError("يتطلب فتح Pull Request وجود GITHUB_TOKEN بصلاحية contents/pull_requests في .env.")
    if not api_path.startswith("/repos/"):
        raise PermissionError("مسار GitHub API غير مسموح.")
    url = "https://api.github.com" + api_path
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"ZimilDooZ/{config.APP_VERSION}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:260]
        raise RuntimeError(f"GitHub HTTP {exc.code}: {body}") from exc


def create_github_pr_safe(
    raw_repo: str,
    file_path: str,
    new_content: str,
    title: str,
    summary: str = "",
    token: str | None = None,
) -> dict[str, Any]:
    """Create a safe NEW branch + single-file commit + Pull Request link (NEVER pushes to main/master)."""
    import time as _time

    use_token = (token if token is not None else config.get_github_token()).strip()
    ref = parse_github_ref(raw_repo)
    rel_file = (file_path or "").strip().lstrip("/")
    if not rel_file or _is_sensitive_path(rel_file) or ".." in rel_file.split("/"):
        raise PermissionError("مسار الملف غير آمن أو حساس.")
    if not (title or "").strip():
        raise ValueError("يجب كتابة عنوان واضح لطلب الدمج (PR).")
    if not use_token:
        raise PermissionError("أضف GITHUB_TOKEN بصلاحية الكتابة/PR في .env لتفعيل إنشاء Pull Requests.")

    info = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}")
    base_branch = str(info.get("default_branch") or "main")
    ref_info = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}/git/ref/heads/{urllib.parse.quote(base_branch, safe='')}")
    base_sha = str(((ref_info.get("object") or {}).get("sha")) or "")
    if not base_sha:
        raise RuntimeError("تعذر قراءة SHA الخاص بالفرع الأساسي.")

    new_branch = f"zimil-edit-{int(_time.time())}"
    if new_branch.lower() in ("main", "master"):
        raise PermissionError("ممنوع الكتابة مباشرة على main أو master.")
    _github_api_write(
        "POST",
        f"/repos/{ref['owner']}/{ref['repo']}/git/refs",
        {"ref": f"refs/heads/{new_branch}", "sha": base_sha},
        use_token,
    )

    existing_sha = ""
    try:
        cur = _github_api_get(f"/repos/{ref['owner']}/{ref['repo']}/contents/{_encode_repo_path(rel_file)}?ref={urllib.parse.quote(new_branch, safe='')}")
        if isinstance(cur, dict) and cur.get("sha"):
            existing_sha = str(cur["sha"])
    except Exception:
        existing_sha = ""

    commit_payload: dict[str, Any] = {
        "message": title.strip()[:120],
        "content": base64.b64encode(new_content.encode("utf-8")).decode("ascii"),
        "branch": new_branch,
    }
    if existing_sha:
        commit_payload["sha"] = existing_sha
    _github_api_write(
        "PUT",
        f"/repos/{ref['owner']}/{ref['repo']}/contents/{_encode_repo_path(rel_file)}",
        commit_payload,
        use_token,
    )

    pr = _github_api_write(
        "POST",
        f"/repos/{ref['owner']}/{ref['repo']}/pulls",
        {
            "title": title.strip()[:120],
            "head": new_branch,
            "base": base_branch,
            "body": (summary.strip() or "تعديل مقترح من ZiMiL (زميل) للمراجعة والدمج اليدوي من المالك."),
        },
        use_token,
    )
    return {
        "ok": True,
        "repo": ref["full_name"],
        "branch": new_branch,
        "base": base_branch,
        "pr_number": pr.get("number"),
        "pr_url": pr.get("html_url") or "",
        "note": "تم إنشاء Pull Request على فرع منفصل — راجعه واضغط Merge على GitHub ثم نفّذ dooz update في Termux.",
    }




# === ZiMiL v2.1.0 Power Tools (Termux-native, SSRF & secret-safe) ===

_V21_SECRET_SCAN_RE = re.compile(
    r"(AIza[0-9A-Za-z_-]{20,}|AQ\.[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|"
    r"github_pat_[0-9A-Za-z_]{20,}|gho_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z_-]{20,}|"
    r"gsk_[0-9A-Za-z]{20,}|mstrl_[0-9A-Za-z]{16,}|cfut_[0-9A-Za-z]{16,})"
)


def _is_public_http_url(raw_url: str) -> tuple[bool, str]:
    """Validate http/https URL and block private/loopback/link-local hosts (SSRF guard)."""
    import ipaddress
    import socket

    url = (raw_url or "").strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "يُسمح فقط بروابط http/https عامة صالحة."
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return False, "محظور الوصول إلى عناوين محلية داخلية."
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except Exception:
        return False, f"تعذر حل اسم النطاق: {host}"
    if not infos:
        return False, "لم يرجع النطاق أي عنوان IP صالح."
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, "عنوان IP غير صالح."
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False, "محظور الوصول إلى الشبكات الخاصة أو المحلية (حماية SSRF)."
    return True, url


def _tool_fetch_webpage_clean(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Fetch a public web page safely and extract clean readable text (trafilatura -> html2text -> bs4)."""
    import html as _html

    raw_url = str(args.get("url") or "").strip()
    max_chars = max(500, min(16000, int(args.get("max_chars") or 6000)))
    ok_url, info = _is_public_http_url(raw_url)
    if not ok_url:
        return {"ok": False, "error": info}

    # Record 52 (owner): while the ad-block toggle is ON, ad-network
    # URLs are refused before any fetch — ZiMiL's own layer stays clean.
    try:
        from zimil.ops.adblock import should_block as _should_block52

        _blocked52, _why52 = _should_block52(info)
        if _blocked52:
            return {"ok": False, "blocked_by_adblock": True,
                    "error": f"الرابط ده إعلاني ({_why52}) — منع الإعلانات شغّال فرفضته قبل الجلب."}
    except Exception:
        pass

    req = urllib.request.Request(
        info,
        headers={
            "User-Agent": f"Mozilla/5.0 (Linux; Android 14; Mobile) ZimilDooZ/{config.APP_VERSION}",
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
            "Accept-Language": "ar,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=14) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read(2 * 1024 * 1024)
            final_url = resp.geturl() or info
    except Exception as exc:
        return {"ok": False, "error": f"تعذر جلب الصفحة: {str(exc)[:180]}"}

    if final_url != info:
        ok_fin, fin_err = _is_public_http_url(final_url)
        if not ok_fin:
            return {"ok": False, "error": f"تم رفض إعادة توجيه غير آمنة: {fin_err}"}

    html_text = raw_bytes.decode("utf-8", errors="replace")
    if "text/plain" in ctype or "application/json" in ctype:
        return {
            "ok": True,
            "url": final_url,
            "extractor": "plain",
            "text": html_text[:max_chars],
            "truncated": len(html_text) > max_chars,
        }

    title = ""
    extracted = ""
    extractor = "regex"

    # 1) trafilatura (cleanest article extraction)
    try:
        import trafilatura  # type: ignore

        extracted = (trafilatura.extract(html_text, include_links=True, include_tables=True) or "").strip()
        meta = trafilatura.extract_metadata(html_text)
        if meta and getattr(meta, "title", None):
            title = str(meta.title)[:180]
        if extracted:
            extractor = "trafilatura"
    except Exception:
        pass

    # 2) html2text fallback
    if not extracted:
        try:
            import html2text  # type: ignore

            conv = html2text.HTML2Text()
            conv.ignore_images = True
            conv.body_width = 0
            extracted = (conv.handle(html_text) or "").strip()
            if extracted:
                extractor = "html2text"
        except Exception:
            pass

    # 3) BeautifulSoup fallback
    if not extracted:
        try:
            from bs4 import BeautifulSoup  # type: ignore

            soup = BeautifulSoup(html_text, "html.parser")
            if not title and soup.title and soup.title.string:
                title = soup.title.string.strip()[:180]
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            extracted = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True)).strip()
            extractor = "bs4"
        except Exception:
            pass

    if not extracted:
        m_title = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.S | re.I)
        if m_title:
            title = re.sub(r"<[^>]+>", "", _html.unescape(m_title.group(1))).strip()[:180]
        stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.S | re.I)
        extracted = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(stripped))).strip()

    if not extracted:
        return {"ok": False, "url": final_url, "error": "الصفحة لا تحتوي نصاً قابلاً للقراءة."}

    return {
        "ok": True,
        "url": final_url,
        "title": title,
        "extractor": extractor,
        "chars": len(extracted),
        "truncated": len(extracted) > max_chars,
        "text": extracted[:max_chars],
    }


def _detect_tesseract_langs(requested: str = "") -> str:
    """Use requested langs, else auto-pick ara+eng when ara.traineddata exists."""
    import os
    import shutil

    req = (requested or "").strip()
    if req and re.match(r"^[a-z_+]{2,20}$", req):
        return req
    candidates = []
    prefix = os.environ.get("PREFIX") or ""
    if prefix:
        candidates.append(Path(prefix) / "share" / "tessdata" / "ara.traineddata")
    candidates.extend([
        Path("/usr/share/tesseract-ocr/5/tessdata/ara.traineddata"),
        Path("/usr/share/tesseract-ocr/4.00/tessdata/ara.traineddata"),
        Path("/usr/share/tessdata/ara.traineddata"),
    ])
    if any(c.is_file() for c in candidates):
        return "ara+eng"
    if shutil.which("tesseract"):
        try:
            out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=5)
            if "ara" in (out.stdout or "").splitlines():
                return "ara+eng"
        except Exception:
            pass
    return "eng"


def ocr_image_bytes_local(raw_bytes: bytes, lang: str = "") -> dict[str, Any]:
    """Run local free OCR on image bytes using Pillow preprocessing + Tesseract (ara+eng)."""
    import io
    import shutil
    import tempfile

    if not raw_bytes:
        return {"ok": False, "error": "الصورة فارغة."}
    if len(raw_bytes) > config.MAX_MEDIA_BYTES:
        return {"ok": False, "error": "حجم الصورة يتجاوز الحد المسموح (20MB)."}
    if not shutil.which("tesseract"):
        return {"ok": False, "error": "أداة tesseract غير مثبّتة. نفّذ: pkg install -y tesseract"}

    use_lang = _detect_tesseract_langs(lang)
    with tempfile.TemporaryDirectory(prefix="zimil_ocr_") as td:
        img_path = Path(td) / "input.png"
        meta: dict[str, Any] = {}
        try:
            from PIL import Image, ImageOps  # type: ignore

            with Image.open(io.BytesIO(raw_bytes)) as im:
                meta = {"width": im.width, "height": im.height, "format": im.format or "IMG"}
                gray = ImageOps.grayscale(im)
                if gray.width < 900:
                    scale = min(2.0, 1200 / max(1, gray.width))
                    gray = gray.resize((int(gray.width * scale), int(gray.height * scale)))
                gray = ImageOps.autocontrast(gray)
                gray.save(img_path, format="PNG")
        except Exception:
            img_path = Path(td) / "input.img"
            img_path.write_bytes(raw_bytes)

        try:
            proc = subprocess.run(
                ["tesseract", str(img_path), "stdout", "-l", use_lang, "--oem", "1"],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "انتهت مهلة قراءة الصورة (OCR)."}
        if proc.returncode != 0:
            return {"ok": False, "error": (proc.stderr or "فشل Tesseract").strip()[:240]}
        text = (proc.stdout or "").strip()
        return {
            "ok": True,
            "engine": f"tesseract ({use_lang})",
            "image": meta,
            "chars": len(text),
            "text": text[:10000] if text else "(لم يُعثر على نص واضح داخل الصورة)",
        }


def _tool_ocr_image_local(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    rel = str(args.get("path") or "").strip()
    lang = str(args.get("lang") or "").strip()
    if not rel:
        return {"ok": False, "error": "حدد مسار الصورة داخل المشروع."}
    try:
        target = _resolve_sandbox_path(rel)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    if not target.is_file():
        return {"ok": False, "error": f"الصورة غير موجودة: {rel}"}
    return ocr_image_bytes_local(target.read_bytes(), lang=lang)


def extract_document_bytes(filename: str, raw_bytes: bytes, max_chars: int = 8000) -> dict[str, Any]:
    """Extract readable text from PDF, DOCX, or UTF-8 text documents."""
    import io

    cap = max(500, min(20000, int(max_chars)))
    suffix = Path(filename or "doc.txt").suffix.lower()
    if not raw_bytes:
        return {"ok": False, "error": "الملف فارغ."}
    if len(raw_bytes) > config.MAX_MEDIA_BYTES:
        return {"ok": False, "error": "حجم الملف يتجاوز 20MB."}

    try:
        if suffix == ".pdf":
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = len(reader.pages)
            chunks = []
            total = 0
            for idx, page in enumerate(reader.pages[:40], 1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    chunks.append(f"[صفحة {idx}]\n{txt}")
                    total += len(txt)
                    if total >= cap * 2:
                        break
            full = "\n\n".join(chunks).strip()
            return {
                "ok": True,
                "format": "pdf",
                "pages": pages,
                "chars": len(full),
                "truncated": len(full) > cap,
                "text": full[:cap] if full else "(PDF بدون نص قابل للاستخراج — جرّب تحويله لصورة مع OCR)",
            }
        if suffix == ".docx":
            from docx import Document  # type: ignore

            doc = Document(io.BytesIO(raw_bytes))
            paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            full = "\n".join(paras)
            return {
                "ok": True,
                "format": "docx",
                "paragraphs": len(paras),
                "chars": len(full),
                "truncated": len(full) > cap,
                "text": full[:cap],
            }
        if suffix in (".txt", ".md", ".json", ".csv", ".py", ".js", ".ts", ".html", ".css", ".sh", ".yml", ".yaml", ".log"):
            full = raw_bytes.decode("utf-8", errors="replace")
            return {
                "ok": True,
                "format": suffix.lstrip("."),
                "chars": len(full),
                "truncated": len(full) > cap,
                "text": full[:cap],
            }
        return {"ok": False, "error": f"امتداد غير مدعوم حالياً: {suffix or 'بدون امتداد'} (المدعوم: pdf, docx, txt, md, json, csv, py, js, html)"}
    except ImportError as exc:
        return {"ok": False, "error": f"مكتبة قراءة المستند غير مثبّتة: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"تعذر قراءة الملف: {str(exc)[:200]}"}


def _tool_read_document(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    rel = str(args.get("path") or "").strip()
    max_chars = int(args.get("max_chars") or 8000)
    if not rel:
        return {"ok": False, "error": "حدد مسار الملف داخل المشروع."}
    try:
        target = _resolve_sandbox_path(rel)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    if not target.is_file():
        return {"ok": False, "error": f"الملف غير موجود: {rel}"}
    return extract_document_bytes(target.name, target.read_bytes(), max_chars=max_chars)


def _clean_vtt_text(raw_vtt: str) -> str:
    lines: list[str] = []
    last = ""
    for line in (raw_vtt or "").splitlines():
        s = line.strip()
        if not s or s.startswith("WEBVTT") or s.startswith("Kind:") or s.startswith("Language:"):
            continue
        if "-->" in s or re.match(r"^\d+$", s):
            continue
        s = re.sub(r"<[^>]+>", "", s).strip()
        if s and s != last:
            lines.append(s)
            last = s
    return " ".join(lines)


def extract_youtube_transcript(url: str, lang: str = "ar,en", max_chars: int = 8000) -> dict[str, Any]:
    """Extract video metadata and clean subtitles via yt-dlp without downloading the video."""
    import shutil
    import tempfile

    raw_url = (url or "").strip()
    parsed = urllib.parse.urlparse(raw_url)
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in allowed_hosts:
        return {"ok": False, "error": "أرسل رابط YouTube صالح فقط."}
    if not shutil.which("yt-dlp"):
        return {"ok": False, "error": "أداة yt-dlp غير مثبّتة. نفّذ: pip install yt-dlp"}

    safe_langs = re.sub(r"[^a-zA-Z0-9,_-]", "", lang or "ar,en") or "ar,en"
    with tempfile.TemporaryDirectory(prefix="zimil_yt_") as td:
        out_tmpl = str(Path(td) / "vid.%(ext)s")
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "--skip-download",
            "--write-sub",
            "--write-auto-sub",
            "--sub-lang",
            safe_langs,
            "--sub-format",
            "vtt",
            "--print-json",
            "-o",
            out_tmpl,
            raw_url,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "انتهت مهلة جلب ترجمة YouTube."}
        if proc.returncode != 0 and not list(Path(td).glob("*.vtt")):
            return {"ok": False, "error": (proc.stderr or "تعذر جلب بيانات الفيديو.").strip()[:240]}

        meta: dict[str, Any] = {}
        first_json = (proc.stdout or "").strip().splitlines()
        if first_json:
            try:
                info = json.loads(first_json[0])
                meta = {
                    "title": str(info.get("title") or "")[:180],
                    "channel": str(info.get("channel") or info.get("uploader") or "")[:120],
                    "duration_sec": info.get("duration") or 0,
                    "description": str(info.get("description") or "")[:800],
                    # Record 37: engagement counters for video research scoring.
                    "view_count": info.get("view_count") or 0,
                    "like_count": info.get("like_count") or 0,
                    "comment_count": info.get("comment_count") or 0,
                }
            except Exception:
                pass

        vtts = sorted(Path(td).glob("*.vtt"), key=lambda f: (0 if ".ar." in f.name else 1, f.name))
        transcript = ""
        sub_file = ""
        if vtts:
            sub_file = vtts[0].name
            transcript = _clean_vtt_text(vtts[0].read_text(encoding="utf-8", errors="replace"))
        if not transcript and not meta:
            return {"ok": False, "error": "لا توجد ترجمة متاحة لهذا الفيديو."}
        cap = max(500, min(16000, int(max_chars)))
        return {
            "ok": True,
            "url": raw_url,
            **meta,
            "subtitle_file": sub_file,
            "has_transcript": bool(transcript),
            "truncated": len(transcript) > cap,
            "transcript": transcript[:cap] if transcript else "(لا توجد ترجمة — أُعيد العنوان والوصف فقط)",
        }


def _tool_project_preview(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 50 (owner): when ZiMiL builds a website/app/game, the work
    first lands as a live PREVIEW the person can open, interact with
    and request edits on — before anything is final."""
    from zimil.ops import projects as _projects

    res = _projects.create_preview(
        str(args.get("title_ar") or "مشروع جديد"),
        str(args.get("kind") or "site"),
        str(args.get("html") or ""),
        str(getattr(_ctx, "user_id", "owner") or "owner"))
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error_ar") or "ما قدرتش أحفظ المعاينة."}
    proj = res["project"]
    return {"ok": True, "project_id": proj["id"], "status": proj["status"],
            "note_ar": (f"✅ المعاينة جاهزة في قسم «معاينة المشاريع» ({proj['title_ar']}) — "
                        "افتحها وجرّبها وتفاعل معاها (الشكل والتنقل والأداء)، "
                        "ولو عايز تعديلات قولي قبل الاعتماد النهائي وهعدّلها في نفس المعاينة.")}


def _tool_agent_move(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 51 (owner): an agent physically moves in the live 3D company
    — to the SANDBOX test-box when he starts trial work there, the rest
    corner, the meeting room, or back to his desk when the task ends.
    The owner watches him walk, work live, and return; the reason shows
    above his head in the scene. Use `agent_id` = your own roster id
    (e.g. "engineer"); assistants pass assistant=true with the primary id."""
    from zimil.ops import company as _company

    res = _company.set_agent_place(
        str(args.get("agent_id") or ""),
        str(args.get("place") or "desk"),
        assistant=bool(args.get("assistant")),
        profile=str(args.get("profile") or ""),
        reason_ar=str(args.get("reason_ar") or ""))
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error_ar") or "ما قدرتش أحرّك الوكيل."}
    return {"ok": True, "agent_id": res.get("agent_id"), "place": res.get("place"),
            "note_ar": (res.get("report_ar") or "")
            + " المالك هيشوفك بتتحرك وبتشتغل في المكان الجديد لايف في الشركة ثلاثية الأبعاد."}


def _tool_humanlike_check(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 52 (owner): the AI-tell analyst — score any writing/code/
    design-adjacent text for machine-made tells and (action='humanize')
    apply the safe textual fixes, reporting what remains for a rewrite."""
    from zimil.brain.humanlike import analyze_humanlike, humanize

    text = str(args.get("text") or args.get("output_text") or "")
    kind = str(args.get("kind") or "writing")
    if not text.strip():
        return {"ok": False, "error": "ابعت النص اللي عايز نفحصه من علامات الآلة."}
    if str(args.get("action") or "analyze") == "humanize":
        return humanize(text, kind=kind)
    return analyze_humanlike(text, kind=kind)


def _tool_browser_check(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 52 (owner): sandboxed browser eye — open a page (ad-filtered,
    no cookies/credentials), screenshot when Chromium exists, and report
    like a human eye before anything is delivered."""
    from zimil.ops.browser_check import browser_check

    return browser_check(str(args.get("url") or ""))


def _tool_project_review(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 52 (owner): whole-project re-review — syntax, duplicates,
    debt, possibly-dead modules, secret-shaped strings, deleted-phrase
    traces, version consistency, giant files. Read-only report."""
    from zimil.ops.project_review import review_project

    return review_project()


def _tool_youtube_transcript(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    return extract_youtube_transcript(
        str(args.get("url") or "").strip(),
        lang=str(args.get("lang") or "ar,en").strip(),
        max_chars=int(args.get("max_chars") or 8000),
    )


def _video_score(views: int, likes: int, comments: int, has_transcript: bool) -> int:
    """Record 37: transparent engagement score for ranking videos —
    views count once, a like weighs 20 views, a comment weighs 50 (real
    discussion signals intent), and having a transcript (so the video can
    actually be *understood*) adds a 25% bonus."""
    base = int(views or 0) + int(likes or 0) * 20 + int(comments or 0) * 50
    if has_transcript:
        base = int(base * 1.25)
    return base


def _yt_dlp_probe(url: str, *, want_comments: bool = False, timeout: int = 45) -> dict[str, Any]:
    """Metadata (+ optional top comments) for one YouTube URL via yt-dlp."""
    cmd = ["yt-dlp", "--skip-download", "--no-playlist", "--print-json", str(url or "").strip()]
    if want_comments:
        cmd.insert(2, "--get-comments")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(15, int(timeout)))
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160]}
    first = (proc.stdout or "").strip().splitlines()
    info: dict[str, Any] = {}
    if first:
        try:
            info = json.loads(first[0])
        except Exception:
            info = {}
    comments = []
    for c in (info.get("comments") or [])[:8]:
        if isinstance(c, dict) and c.get("text"):
            comments.append(
                {
                    "author": str(c.get("author") or "")[:60],
                    "text": str(c.get("text") or "")[:280],
                    "likes": c.get("like_count") or 0,
                }
            )
    return {
        "ok": bool(info),
        "title": str(info.get("title") or "")[:200],
        "channel": str(info.get("channel") or info.get("uploader") or "")[:120],
        "duration_sec": info.get("duration") or 0,
        "view_count": info.get("view_count") or 0,
        "like_count": info.get("like_count") or 0,
        "comment_count": info.get("comment_count") or len(info.get("comments") or []),
        "description": str(info.get("description") or "")[:600],
        "top_comments": comments,
    }


def _yt_search_urls(query: str, count: int) -> list[str]:
    """Candidate YouTube URLs for a topic via yt-dlp flat search (no key)."""
    cmd = ["yt-dlp", "--flat-playlist", "--dump-json", f"ytsearch{max(1, min(int(count or 5), 10))}:{query}"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception:
        return []
    urls: list[str] = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue
        u = str(entry.get("webpage_url") or entry.get("url") or "").strip()
        if u and not u.startswith("http"):
            vid = str(entry.get("id") or "").strip()
            u = f"https://www.youtube.com/watch?v={vid}" if vid else u
        if u.startswith("http") and u not in urls:
            urls.append(u)
    return urls


def video_research(
    query: str = "",
    urls: list[str] | None = None,
    max_videos: int = 5,
    read_comments: bool = True,
) -> dict[str, Any]:
    """Record 37 video agent core: find the best videos on a topic (or analyze
    given URLs) — watch via subtitles/transcript, weigh views/likes/comments,
    read top comments, rank transparently, and hand everything to ZiMiL to
    summarize/compare for the user like a human researcher would."""
    import shutil

    if not shutil.which("yt-dlp"):
        return {"ok": False, "error": "أداة yt-dlp غير مثبّتة. نفّذ: pip install yt-dlp — بدونها لا أقدر أشوف الفيديوهات."}
    cap = max(1, min(int(max_videos or 5), 6))
    given = [str(u).strip() for u in (urls or []) if str(u).strip()]
    cand = given[:cap] if given else _yt_search_urls(str(query or "").strip(), cap * 2)[:cap]
    if not cand:
        return {"ok": False, "error": "لم أجد فيديوهات مطابقة — جرّب صياغة تانية للموضوع."}

    videos: list[dict[str, Any]] = []
    for u in cand:
        info = _yt_dlp_probe(u, want_comments=bool(read_comments), timeout=60 if read_comments else 40)
        tr = extract_youtube_transcript(u, max_chars=6000)
        has_tr = bool(tr.get("ok") and tr.get("has_transcript"))
        transcript = str(tr.get("transcript") or "")[:3500] if tr.get("ok") else ""
        views = int(info.get("view_count") or tr.get("view_count") or 0)
        likes = int(info.get("like_count") or tr.get("like_count") or 0)
        ncom = int(info.get("comment_count") or tr.get("comment_count") or 0)
        videos.append(
            {
                "url": u,
                "title": (info.get("title") or tr.get("title") or "")[:200],
                "channel": (info.get("channel") or tr.get("channel") or "")[:120],
                "duration_sec": info.get("duration_sec") or tr.get("duration_sec") or 0,
                "views": views,
                "likes": likes,
                "comments_count": ncom,
                "has_transcript": has_tr,
                "transcript": transcript,
                "top_comments": info.get("top_comments") or [],
                "description": (info.get("description") or tr.get("description") or "")[:500],
                "score": _video_score(views, likes, ncom, has_tr),
            }
        )
    videos.sort(key=lambda v: -int(v.get("score") or 0))
    return {
        "ok": True,
        "query": str(query or "")[:200],
        "videos_considered": len(videos),
        "videos": videos,
        "note": (
            "الترتيب حسب تفاعل حقيقي (مشاهدات + لايكات×20 + تعليقات×50، ومكافأة 25% عند توفر ترجمة يُفهم منها المحتوى). "
            "التعليقات المرفقة أهم ما وصل yt-dlp وليست كل التعليقات إن كان عددها ضخماً. "
            "لخّص وقارن للمستخدم وقل له أي فيديو الأفضل وليه، بأمانة."
        ),
    }


def _tool_video_research(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    raw_urls = args.get("urls") or []
    if isinstance(raw_urls, str):
        raw_urls = [raw_urls]
    return video_research(
        query=str(args.get("query") or "").strip(),
        urls=[str(u) for u in raw_urls] if isinstance(raw_urls, list) else None,
        max_videos=int(args.get("max_videos") or 5),
        read_comments=bool(args.get("read_comments", True)),
    )


def _tool_self_inspect(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 37: owner's full code inspection button (read-only).
    Record 38: args {cleanup:true, apply:false} → safe cache-cleanup plan
    (apply=true actually removes regenerable caches only); with cleanup the
    result bundles the inspection + the cleanup steps in one report."""
    if ctx.user_role != "owner":
        return {"ok": False, "error": "فحص كود زميل نفسه سطراً بسطر متاح للمالك فقط."}
    from zimil.ops.inspect_security import run_cleanup, run_self_inspect

    if bool(args.get("cleanup")):
        report = run_self_inspect()
        report["cleanup"] = run_cleanup(apply=bool(args.get("apply")))
        report["workflow_steps"] = list(report.get("workflow_steps") or []) + [
            "وبعد الفحص: خطة التنظيف الآمن جاهزة تحت مفتاح cleanup (الكاش بس، من غير لمس الكود)."
        ]
        return report
    return run_self_inspect()


def _tool_security_scan(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 37: owner's security scan (safe auto-fixes only; owner-gated)."""
    if ctx.user_role != "owner":
        return {"ok": False, "error": "الفحص الأمني متاح للمالك فقط."}
    from zimil.ops.inspect_security import run_security_scan

    return run_security_scan(auto_fix=bool(args.get("auto_fix", True)))


def _tool_key_status(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 37: key organizer status — masked pools, live vs cooling keys."""
    if ctx.user_role != "owner":
        return {"ok": False, "error": "حالة مفاتيح المزودين تظهر للمالك فقط (المفاتيح نفسها لا تظهر أبداً)."}
    from zimil.providers.router_providers import key_pool_status

    return key_pool_status()


def _tool_puzzle_solver(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 38: decompose a hard puzzle into typed pieces (unknowns,
    constraints, strategy) so the reasoning model solves it systematically;
    optionally checks a candidate answer arithmetically."""
    from zimil.core.puzzle import break_puzzle

    text = str(args.get("puzzle") or args.get("text") or "").strip()
    if not text:
        return {"ok": False, "error": "اكتب نص اللغز/المشكلة المطلوب تفكيكها."}
    cand = args.get("candidate")
    return break_puzzle(text, candidate=str(cand) if cand is not None else None)


def _tool_ai_pattern_check(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 38: analyze writing for machine fingerprints (rhythm, filler
    phrases, structure) with a naturalness score + concrete fixes. Analysis
    only — the rewrite happens with the same meaning in human style."""
    from zimil.core.style_check import analyze_ai_patterns

    text = str(args.get("text") or "").strip()
    if not text:
        return {"ok": False, "error": "ابعته النص المطلوب تحليله."}
    return analyze_ai_patterns(text)


def _tool_voice_lab(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 38: Egyptian own-voice lab (owner only). Actions:
    status (readiness + free phone path), prepare (validated wav+text pairs
    into the training manifest), lexicon_add (word → pronunciation/meaning).
    Actual model training stays owner-gated (needs review + GPU + licensed
    data; never clones real people)."""
    if ctx.user_role != "owner":
        return {"ok": False, "error": "معمل الصوت المصري (صوت زميل الخاص) متاح للمالك فقط."}
    from zimil.ops.voice_lab import add_lexicon_entry, prepare_manifest, voice_lab_status

    action = str(args.get("action") or "status").strip().lower()
    if action == "prepare":
        pairs = args.get("pairs") if isinstance(args.get("pairs"), list) else []
        return prepare_manifest(pairs)
    if action == "lexicon_add":
        return add_lexicon_entry(
            str(args.get("word") or ""),
            str(args.get("pronunciation") or ""),
            str(args.get("meaning") or ""),
        )
    return voice_lab_status()


def _parse_mcp_response(raw: str) -> dict[str, Any] | None:
    """Parse a Firecrawl MCP HTTP response (plain JSON or SSE `data:` lines)."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        data = json.loads(s)
        return data if isinstance(data, dict) else None
    except Exception:
        pass
    last: dict[str, Any] | None = None
    for line in s.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload and payload != "[DONE]":
                try:
                    parsed = json.loads(payload)
                    if isinstance(parsed, dict):
                        last = parsed
                except Exception:
                    continue
    return last


def _firecrawl_mcp_call(tool_name: str, arguments: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    """Record 38: call a Firecrawl MCP tool over streamable HTTP JSON-RPC
    (endpoint https://mcp.firecrawl.dev/<key>/v2/mcp). Tries pool keys in
    order; raises RuntimeError with a clear Arabic message on failure."""
    from zimil.providers.router_providers import _env_keys

    keys = _env_keys("FIRECRAWL_API_KEY")
    if not keys:
        raise RuntimeError("مفتاح FIRECRAWL_API_KEY مش مضبوط — ضيفه (أو _2) عشان MCP يشتغل، وبدونه أداة firecrawl_scrape العادية شغالة بالجلب النظيف.")
    last_exc: Exception | None = None
    for api_key in keys[:3]:
        try:
            req = urllib.request.Request(
                f"https://mcp.firecrawl.dev/{api_key}/v2/mcp",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": tool_name, "arguments": arguments},
                    }
                ).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": f"ZimilDooZ/{config.APP_VERSION}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            parsed = _parse_mcp_response(raw)
            if not parsed:
                raise RuntimeError("رد MCP غير مقروء.")
            if parsed.get("error"):
                err = parsed["error"]
                msg = err.get("message") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"خطأ MCP: {msg}")
            result = parsed.get("result") if isinstance(parsed.get("result"), dict) else {}
            texts: list[str] = []
            for item in result.get("content") or []:
                if isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                    texts.append(str(item["text"]))
            return {"ok": True, "tool": tool_name, "text": "\n".join(texts)[:30000], "structured": result.get("structuredContent") or {}}
        except Exception as exc:  # try next pool key
            last_exc = exc
            continue
    raise RuntimeError(f"تعذر الاتصال بـ Firecrawl MCP: {last_exc}")


def _tool_firecrawl_mcp(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 38: Firecrawl via MCP (search/scrape/map) when a key exists;
    falls back to a clear error pointing at the REST scrape tool."""
    action = str(args.get("action") or "search").strip().lower()
    try:
        if action == "scrape":
            url = str(args.get("url") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                return {"ok": False, "error": "اكتب رابط صفحة يبدأ بـ http/https."}
            return _firecrawl_mcp_call("firecrawl_scrape", {"url": url, "formats": ["markdown"]})
        if action == "map":
            url = str(args.get("url") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                return {"ok": False, "error": "اكتب رابط موقع يبدأ بـ http/https."}
            return _firecrawl_mcp_call("firecrawl_map", {"url": url, "limit": int(args.get("limit") or 50)})
        query = str(args.get("query") or "").strip()
        if not query:
            return {"ok": False, "error": "اكتب استعلام البحث."}
        return _firecrawl_mcp_call("firecrawl_search", {"query": query, "limit": int(args.get("limit") or 5)})
    except Exception as exc:
        return {"ok": False, "error": str(exc), "fallback_hint": "أداة firecrawl_scrape العادية (REST) متاحة دايماً بديلاً."}


def _tool_faults_log(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 38 faults place: list/add faults and drive the approval-gated
    fix flow (propose -> owner approve -> fixed). Self-fix never happens
    without the owner's explicit approval of that specific fault."""
    from zimil.ops import faults as _faults

    action = str(args.get("action") or "list").strip() or "list"
    if action == "list":
        status = str(args.get("status") or "").strip() or None
        return {"ok": True, "faults": _faults.grouped_faults(status=status)}
    if action == "add":
        rec = _faults.add_fault(
            kind=str(args.get("kind") or "system"),
            title=str(args.get("title") or ""),
            cause=str(args.get("cause") or ""),
            solution=str(args.get("solution") or ""),
            problem_pct=args.get("problem_pct"),
            benefit_pct=args.get("benefit_pct"),
            method=str(args.get("method") or ""),
            links=args.get("links"),
            group=str(args.get("group") or ""),
        )
        return {"ok": True, "fault": rec}
    fid = str(args.get("fault_id") or args.get("id") or "").strip()
    if not fid:
        return {"ok": False, "error": "لازم fault_id للعطل المطلوب."}
    if action == "propose":
        rec = _faults.propose_fix(
            fid,
            str(args.get("solution") or ""),
            str(args.get("method") or ""),
            args.get("links"),
        )
        return {"ok": rec is not None, "fault": rec, "error": None if rec else "العطل غير موجود أو مقفول أصلاً."}
    if action in ("approve", "fixed", "dismiss"):
        if ctx.user_role != "owner":
            return {"ok": False, "error": "اعتماد الإصلاح وإغلاق العطل قرار المالك فقط — زميل يقترح والمالك يقرر."}
        fn = {"approve": _faults.approve_fault, "fixed": _faults.mark_fixed, "dismiss": _faults.dismiss_fault}[action]
        rec = fn(fid)
        return {
            "ok": rec is not None,
            "fault": rec,
            "error": None if rec else "تعذر: العطل غير موجود أو حالته لا تسمح بهذه الخطوة (الإصلاح يتطلب اعتماد المالك أولاً).",
        }
    return {"ok": False, "error": f"action غير معروف: {action}"}


def _tool_camera_motion_video(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 38 free on-device video path: real camera motion (zoom/pan)
    from a still image via ffmpeg zoompan — runs free on the phone/Termux.
    Honest scope: motion-from-still (documentary style); heavy text-to-video
    diffusion models need a GPU and stay with providers."""
    import shutil
    import subprocess
    import time as _time

    image_rel = str(args.get("image_path") or "").strip()
    if not image_rel:
        return {"ok": False, "error": "لازم image_path (مسار صورة في المشروع) — ولّد صورة الأول أو اختار واحدة موجودة."}
    try:
        src = _resolve_sandbox_path(image_rel)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    if not src.is_file() or src.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        return {"ok": False, "error": "الصورة غير موجودة أو امتدادها غير مدعوم (png/jpg/webp)."}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error": "ffmpeg غير مثبّت على الجهاز — ثبّته مجاناً: في Termux اكتب pkg install ffmpeg ثم جرّب تاني."}

    motion = str(args.get("motion") or "zoom_in").strip().lower()
    try:
        dur = max(2, min(15, int(args.get("duration_sec") or 5)))
    except (TypeError, ValueError):
        dur = 5
    try:
        width = max(320, min(1920, int(args.get("width") or 1280)))
        height = max(240, min(1080, int(args.get("height") or 720)))
    except (TypeError, ValueError):
        width, height = 1280, 720
    fps = 25
    frames = dur * fps
    step = 0.5 / frames
    center_x = "iw/2-(iw/zoom/2)"
    center_y = "ih/2-(ih/zoom/2)"
    exprs = {
        "zoom_in": (f"min(zoom+{step:.6f},1.5)", center_x, center_y),
        "zoom_out": (f"max(1.5-{step:.6f}*on,1.0)", center_x, center_y),
        "pan_left": ("1.4", f"(iw-iw/zoom)*(1-on/{frames})", center_y),
        "pan_right": ("1.4", f"(iw-iw/zoom)*on/{frames}", center_y),
        "pan_up": ("1.4", center_x, f"(ih-ih/zoom)*(1-on/{frames})"),
        "pan_down": ("1.4", center_x, f"(ih-ih/zoom)*on/{frames}"),
    }
    if motion not in exprs:
        return {"ok": False, "error": f"حركة غير معروفة: {motion} — المتاح: {', '.join(exprs)}."}
    z_expr, x_expr, y_expr = exprs[motion]
    vf = (
        "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps}"
    )
    if bool(args.get("fade", True)):
        vf += f",fade=t=in:st=0:d=0.5,fade=t=out:st={max(0.0, dur - 0.5)}:d=0.5"
    out_dir = config.get_generated_videos_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"zimil_motion_{int(_time.time())}.mp4"
    cmd = [
        ffmpeg, "-y", "-i", str(src),
        "-vf", vf, "-t", str(dur),
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        str(out_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "انتهت مهلة إنشاء الفيديو (180 ثانية)."}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"تعذر تشغيل ffmpeg: {exc}"}
    if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        tail = ((proc.stderr or "").strip().splitlines() or ["ffmpeg error"])[-1][:300]
        return {"ok": False, "error": f"فشل إنشاء الفيديو: {tail}"}
    result: dict[str, Any] = {
        "ok": True,
        "video_path": str(out_path),
        "motion": motion,
        "duration_sec": dur,
        "size": f"{width}x{height}",
        "bytes": out_path.stat().st_size,
        "note": "فيديو بحركة كاميرا حقيقية من صورة ثابتة — مجاني بالكامل على الجهاز (ffmpeg).",
    }
    try:
        result["recipe"] = _record_media_recipe(
            "camera_motion_video", f"{motion} from {src.name}", "ffmpeg zoompan (on-device)",
            {"duration_sec": dur, "width": width, "height": height, "source_image": src.name},
        )
    except Exception:
        pass
    return result


def _tool_sandbox_verify(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Owner-only isolated self-test lab: writes code to a temp dir, runs linters/syntax/pytest, cleans up."""
    import shutil
    import sys
    import uuid

    if ctx.user_role != "owner":
        return {"ok": False, "error": "معمل الاختبار الذاتي متاح للمالك فقط."}

    raw_name = Path(str(args.get("filename") or "snippet.py")).name
    clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
    if not clean_name or _is_sensitive_path(clean_name):
        return {"ok": False, "error": "اسم الملف غير مسموح."}
    code = str(args.get("code") or "")
    test_code = str(args.get("test_code") or "")
    if not code.strip():
        return {"ok": False, "error": "الكود فارغ."}
    if len(code) > 100_000 or len(test_code) > 60_000:
        return {"ok": False, "error": "حجم الكود أكبر من الحد المسموح للمعمل."}

    # Record 39: each run lives in its own sealed profile home
    # (work/experiments/media/web) instead of one shared runs folder.
    from zimil.ops.sandbox_profiles import consume_credential, ensure_profile

    _profile = str(args.get("profile") or "work")
    # Record 51: if the calling agent identified himself (agent_id arg),
    # he is visibly INSIDE the sandbox for the whole run in the live 3D
    # company — the owner watches him work there, then move back.
    try:
        from zimil.ops import company as _cmp51

        if str(args.get("agent_id") or ""):
            _cmp51.set_agent_place(
                str(args.get("agent_id")), "sandbox", profile=_profile,
                assistant=bool(args.get("assistant")),
                reason_ar=str(args.get("reason_ar") or "شغّال تجربة في الساند بوكس")[:120])
    except Exception:
        pass
    runs_root = ensure_profile(_profile) / "runs"
    run_dir = runs_root / f"run_{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # Record 38 hardening: sandbox code never inherits provider keys or
    # tokens — it runs in its own temp dir with a scrubbed environment.
    import os as _os

    _sandbox_env = {
        k: v
        for k, v in _os.environ.items()
        if not any(s in k.upper() for s in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "_KEY", "CREDENTIAL"))
    }
    _sandbox_env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Record 39 ephemeral credential: if the owner supplied a secret for this
    # profile/request, it is injected into THIS run only and wiped from the
    # store the moment it is consumed — never echoed in results or logs.
    _cred_used = ""
    try:
        _spent = consume_credential(
            str(args.get("credential_request_id") or ""),
            profile=_profile,
        )
        if _spent and _spent.get("secret"):
            _env_name = "EPHEMERAL_" + str(_spent.get("purpose") or "TASK")[:40]
            _sandbox_env[_env_name] = str(_spent["secret"])
            _sandbox_env["EPHEMERAL_CREDENTIAL"] = str(_spent["secret"])
            _cred_used = _env_name
    except Exception:
        _spent = None

    checks: list[dict[str, Any]] = []
    def _run_check(label: str, cmd: list[str], cwd: Path, *, timeout_sec: int = 20, blocking: bool = True) -> None:
        try:
            proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_sec, env=_sandbox_env)
            out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:600]
            checks.append({"tool": label, "ok": proc.returncode == 0, "blocking": blocking, "output": out or "OK"})
        except subprocess.TimeoutExpired:
            checks.append({"tool": label, "ok": False, "blocking": blocking, "output": f"انتهت المهلة ({timeout_sec}ث)."})
        except Exception as exc:
            checks.append({"tool": label, "ok": False, "blocking": blocking, "output": str(exc)[:200]})

    try:
        target = run_dir / clean_name
        target.write_text(code, encoding="utf-8")
        ext = target.suffix.lower()
        if ext == ".py":
            _run_check("py_compile", [sys.executable, "-m", "py_compile", str(target)], run_dir, blocking=True)
            if shutil.which("ruff"):
                _run_check("ruff", ["ruff", "check", "--select", "E,F,B", "--no-fix", str(target)], run_dir, blocking=True)
            if shutil.which("bandit"):
                _run_check("bandit", ["bandit", "-q", "-ll", "-f", "txt", str(target)], run_dir, blocking=True)
            if shutil.which("radon"):
                _run_check("radon", ["radon", "cc", "-s", "-n", "D", str(target)], run_dir, timeout_sec=12, blocking=False)
            if shutil.which("mypy"):
                _run_check(
                    "mypy",
                    ["mypy", "--ignore-missing-imports", "--no-color-output", "--no-incremental", "--cache-dir", "/dev/null", str(target)],
                    run_dir,
                    timeout_sec=25,
                    blocking=False,
                )
            if test_code.strip():
                tfile = run_dir / "test_sandbox.py"
                tfile.write_text(test_code, encoding="utf-8")
                if shutil.which("pytest"):
                    _run_check("pytest", ["pytest", "-q", str(tfile)], run_dir)
                else:
                    _run_check("unittest", [sys.executable, "-m", "unittest", str(tfile)], run_dir)
            elif clean_name.startswith("test_") and shutil.which("pytest"):
                _run_check("pytest", ["pytest", "-q", str(target)], run_dir)
        elif ext == ".js":
            if shutil.which("node"):
                _run_check("node --check", ["node", "--check", str(target)], run_dir)
            else:
                checks.append({"tool": "node --check", "ok": False, "output": "node غير مثبّت."})
        elif ext == ".sh":
            _run_check("bash -n", ["bash", "-n", str(target)], run_dir)
            if shutil.which("shellcheck"):
                _run_check("shellcheck", ["shellcheck", "-S", "warning", str(target)], run_dir)
        elif ext == ".html":
            scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", code, re.I)
            if not scripts:
                checks.append({"tool": "html_check", "ok": True, "output": "لا توجد كتل JS."})
            elif shutil.which("node"):
                for idx, sc in enumerate(scripts):
                    jf = run_dir / f"inline_{idx}.js"
                    jf.write_text(sc, encoding="utf-8")
                    _run_check(f"node script[{idx}]", ["node", "--check", str(jf)], run_dir)
        elif ext == ".json":
            try:
                json.loads(code)
                checks.append({"tool": "json_parse", "ok": True, "output": "JSON صالح"})
            except json.JSONDecodeError as exc:
                checks.append({"tool": "json_parse", "ok": False, "output": str(exc)})
        else:
            checks.append({"tool": "format", "ok": True, "output": f"تم حفظ وفحص الحجم ({len(code)} حرف)."})
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)

    all_ok = bool(checks) and all(c["ok"] for c in checks if c.get("blocking", True))
    warnings_count = sum(1 for c in checks if not c["ok"] and not c.get("blocking", True))
    return {
        "ok": all_ok,
        "filename": clean_name,
        "profile": _profile,
        "credential_used": _cred_used or None,
        "checks_count": len(checks),
        "warnings_count": warnings_count,
        "checks": checks,
        "summary": (
            "نجحت جميع الفحوصات الأساسية." + (f" (ملاحظات إرشادية: {warnings_count})" if warnings_count else "")
            if all_ok
            else "توجد ملاحظات أو أخطاء أساسية يجب إصلاحها قبل التسليم."
        ),
    }


def _tool_router_admin(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 39: router gateway probe/speed + ephemeral password ask.

    The router password never travels through chat: `request_access` asks
    the owner via the ephemeral channel; vendor admin actions are reported
    honestly per what could be verified on the owner's unit.
    """
    from zimil.ops import router_admin as _ra

    action = str(args.get("action") or "probe").strip().lower()
    host = str(args.get("host") or _ra.DEFAULT_HOST)
    if action == "probe":
        return {"ok": True, "probe": _ra.probe_gateway(host)}
    if action == "speed":
        return {"ok": True, "speed": _ra.speed_sample(int(args.get("megabytes") or 5))}
    if action == "request_access":
        from zimil.ops.sandbox_profiles import request_credential

        req = request_credential(f"router admin password ({host})", "work")
        try:
            if getattr(ctx, "notify_fn", None):
                ctx.notify_fn(
                    "📶 زميل محتاج كلمة سر الراوتر",
                    f"بوابة {host}: ابعت كلمة السر من إعدادات صناديق الرمل، وتُمحى تلقائياً بعد الاستخدام.",
                    "credential",
                )
        except Exception:
            pass
        return {
            "ok": True,
            "request_id": req.get("request_id"),
            "message": "طلبت كلمة سر الراوتر من المالك عبر القناة الخاصة — مش من الشات أبداً.",
        }
    if action == "devices":
        return {
            "ok": False,
            "error": "قائمة الأجهزة وفصل/تحديد جهاز تحتاج تسجيل دخول لوحة الراوتر، وصفحات الإدارة بتختلف حسب الموديل. استخدم request_access الأول، وقلّي موديل الراوتر بالظبط عشان أظبط صفحته.",
            "probe": _ra.probe_gateway(host),
        }
    return {"ok": False, "error": "action غير معروفة (probe|speed|request_access|devices)."}


def _tool_sandbox_profiles(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 39: list the sealed sandbox profile homes and their purposes."""
    from zimil.ops.sandbox_profiles import list_profiles

    return {"ok": True, "profiles": list_profiles()}


def _tool_sandbox_credential_request(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 39: ask the owner for a credential the sandbox task needs.

    The secret itself must NEVER come through chat/tool arguments — the
    owner supplies it via his private endpoint; it is injected into one
    sandbox run and wiped completely afterwards.
    """
    from zimil.ops.sandbox_profiles import request_credential

    purpose = str(args.get("purpose") or "").strip()
    if not purpose:
        return {"ok": False, "error": "اكتب الغرض من السر (مثلاً: تسجيل دخول لوحة الراوتر) من غير السر نفسه."}
    req = request_credential(purpose, str(args.get("profile") or "work"))
    # Ping the owner immediately (top-drop notification channel).
    try:
        if getattr(ctx, "notify_fn", None):
            ctx.notify_fn(
                "🔑 زميل محتاج سر مؤقت",
                f"المهمة: {purpose[:120]} — ابعته من إعدادات صناديق الرمل، وسيُمحى تلقائياً بعد الاستخدام مرة واحدة.",
                "credential",
            )
    except Exception:
        pass
    return {
        "ok": True,
        "request_id": req.get("request_id"),
        "profile": req.get("profile"),
        "message": (
            "طلبت من المالك السر المؤقت لهذه المهمة. المالك هيوصله تنبيه ويبعت السر "
            "من قناته الخاصة، وهيتسحق تلقائياً بعد الاستخدام في المعمل. كمّل أي جزء "
            "من المهمة لا يحتاج السر، واستخدم sandbox_verify مع credential_request_id "
            "لما السر يجهز."
        ),
    }


def _gh_cli_api(method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Invoke authenticated `gh api` safely without shell interpolation."""
    cmd = ["gh", "api", "-X", method, endpoint, "--header", "Accept: application/vnd.github+json"]
    input_data = None
    if payload is not None:
        cmd.extend(["--input", "-"])
        input_data = json.dumps(payload)
    proc = subprocess.run(cmd, input=input_data, capture_output=True, text=True, timeout=25)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or f"gh api failed ({proc.returncode})").strip()[:260])
    return json.loads(proc.stdout) if (proc.stdout or "").strip() else {}


def _tool_github_branch_write(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Owner-only safe write to a NON-DEFAULT GitHub branch via `gh api` or GITHUB_TOKEN."""
    import shutil

    if ctx.user_role != "owner":
        return {"ok": False, "error": "الكتابة على GitHub متاحة للمالك فقط."}

    raw_repo = str(args.get("repo") or ctx.session_repo or "").strip()
    rel_path = str(args.get("path") or "").strip().lstrip("/")
    branch = str(args.get("branch") or "").strip()
    content = str(args.get("content") or "")
    commit_msg = str(args.get("message") or f"ZiMiL update {rel_path}").strip()[:120]

    try:
        ref = parse_github_ref(raw_repo)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    repo_slug = f"{ref['owner']}/{ref['repo']}"

    if not rel_path or ".." in rel_path.split("/") or _is_sensitive_path(rel_path):
        return {"ok": False, "error": "مسار الملف غير آمن أو محظور (مثل .env أو مفاتيح)."}
    if not branch or branch.lower() in ("main", "master", "head", "trunk"):
        return {"ok": False, "error": "ممنوع الكتابة مباشرة على main/master. استخدم فرعاً مستقلاً مثل zimil/fix-1."}
    if not re.match(r"^[A-Za-z0-9._/-]{2,80}$", branch):
        return {"ok": False, "error": "اسم الفرع غير صالح."}
    if _V21_SECRET_SCAN_RE.search(content):
        return {"ok": False, "error": "تم رفض الرفع: اكتشف الفحص مفتاح API أو توكن سري داخل المحتوى!"}

    token = config.get_github_token()
    use_gh = bool(shutil.which("gh")) and not token

    def _api(method: str, api_path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if use_gh:
            return _gh_cli_api(method, api_path.lstrip("/"), payload)
        if not token:
            raise PermissionError("سجّل دخول `gh auth login` أو أضف GITHUB_TOKEN في .env.")
        if method == "GET":
            return _github_api_get(api_path)
        return _github_api_write(method, api_path, payload or {}, token)

    try:
        repo_meta = _api("GET", f"/repos/{repo_slug}")
        default_branch = str(repo_meta.get("default_branch") or "main")
        if branch == default_branch:
            return {"ok": False, "error": f"ممنوع الكتابة مباشرة على الفرع الافتراضي ({default_branch})."}

        # Ensure target branch exists (branch off default branch if missing)
        try:
            _api("GET", f"/repos/{repo_slug}/git/ref/heads/{urllib.parse.quote(branch, safe='/')}")
        except Exception:
            base_ref = _api("GET", f"/repos/{repo_slug}/git/ref/heads/{urllib.parse.quote(default_branch, safe='/')}")
            base_sha = (base_ref.get("object") or {}).get("sha")
            if not base_sha:
                raise RuntimeError("تعذر قراءة SHA للفرع الافتراضي.")
            _api("POST", f"/repos/{repo_slug}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base_sha})

        # Check existing file sha if updating
        existing_sha = ""
        enc_path = _encode_repo_path(rel_path)
        try:
            cur = _api("GET", f"/repos/{repo_slug}/contents/{enc_path}?ref={urllib.parse.quote(branch, safe='')}")
            if isinstance(cur, dict):
                existing_sha = str(cur.get("sha") or "")
        except Exception:
            pass

        put_body: dict[str, Any] = {
            "message": commit_msg,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if existing_sha:
            put_body["sha"] = existing_sha
        res = _api("PUT", f"/repos/{repo_slug}/contents/{enc_path}", put_body)
        commit_url = ((res.get("commit") or {}).get("html_url") or "")
        return {
            "ok": True,
            "repo": repo_slug,
            "branch": branch,
            "path": rel_path,
            "updated": bool(existing_sha),
            "commit_url": commit_url,
            "compare_url": f"https://github.com/{repo_slug}/compare/{default_branch}...{branch}?expand=1",
        }
    except Exception as exc:
        return {"ok": False, "error": f"تعذر الحفظ على GitHub: {str(exc)[:260]}"}




def _tool_research_books(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 32h BookBrain: search trusted books/encyclopedias in ANY field,
    corroborate across independent sources, detect conflicts, run the five
    verification passes; verified consensus is saved as knowledge (owner
    only), everything else is queued as candidate lessons for review."""
    from zimil.knowledge import book_brain

    query = str(args.get("query") or args.get("topic") or "").strip()
    if len(query) < 3:
        return {"ok": False, "error": "اكتب موضوع البحث (query) — مثال: قانون الجاذبية العام."}
    report = book_brain.research_books(query, str(args.get("field") or "") or None)
    if not report.get("ok"):
        return {"ok": False, "error": report.get("error") or "تعذر البحث في المصادر الموثوقة الآن.", "field": report.get("field")}
    want_save = bool(args.get("save", True)) and ctx.user_role == "owner" and ctx.memory_api is not None
    saved = {"saved_verified": 0, "saved_review": 0}
    if want_save:
        saved = book_brain.save_research(report, ctx.memory_api)
    return {
        "ok": True,
        "field": report.get("field"),
        "sources_count": len(report.get("sources") or []),
        "consensus": report.get("consensus") or [],
        "conflicts": report.get("conflicts") or [],
        "review_queue": report.get("review_queue") or [],
        "saved": saved,
        "note": (
            "المعرفة الموثقة اتحفظت في ذاكرة زميل. أي تعارض أو معلومة ناقصة التأكيد "
            "اتسابت في قائمة المراجعة (دروس مرشحة) — راجعها مع المالك قبل اعتمادها."
            if want_save else "لم يتم الحفظ (الحفظ للمالك فقط أو memory غير متاح)."
        ),
    }


def _tool_knowledge_coverage(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 32h: which knowledge fields already have verified book-brain
    knowledge, and which fields still need research (none may be forgotten)."""
    from zimil.knowledge import book_brain

    if ctx.memory_api is None:
        return {"ok": False, "error": "الذاكرة غير متاحة في هذا السياق."}
    cov = book_brain.field_coverage(ctx.memory_api)
    return {"ok": True, **cov}



def _tool_offline_stt_status(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 32h: is on-device (airplane-mode) Arabic dictation ready?"""
    from zimil.voice.offline_stt import offline_status

    st = offline_status()
    return {
        "ok": True,
        "available": st["available"],
        "vosk_package": st["vosk_package"],
        "model_present": st["model_present"],
        "model_dir": st["model_dir"],
        "ffmpeg": st["ffmpeg"],
        "hint": st["hint"],
        "note": "عند توفر النموذج: ملاحظات تيليجرام الصوتية تُفرَّغ على الجهاز أولاً، وزر المايك في الواجهة يسجل مقطعاً ويفرّغه محلياً عند غياب الإنترنت.",
    }



def _tool_hunter_draft(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 32h «الصيّاد»: prepare ONE personalised outreach draft and save
    it as a candidate for the owner's approval. NEVER sends anything."""
    from zimil.ops.hunter import hunter_draft

    target = {
        "name": args.get("target_name") or args.get("company") or "",
        "why_relevant": args.get("why_relevant") or "",
        "channel": args.get("channel") or "email",
        "lang": args.get("lang") or "",
    }
    offer = {
        "value_prop": args.get("value_prop") or args.get("offer") or "",
        "sender_name": args.get("sender_name") or "",
        "proof": args.get("proof") or "",
        "cta": args.get("cta") or "",
    }
    res = hunter_draft(target, offer, ctx.memory_api)
    if not res.get("ok"):
        return {"ok": False, "error": "؛ ".join(res.get("problems") or ["بيانات ناقصة"]), "sent": False}
    return res



def _hunter_slim(cand: dict[str, Any]) -> dict[str, Any]:
    # Record 34: include the honest potential assessment + one-tap contact
    # links so the owner can judge "عميل محتمل ولا لأ" and reach out fast.
    assessment = cand.get("assessment")
    links = cand.get("contact_links")
    if not isinstance(assessment, dict) or not isinstance(links, dict):
        try:
            from zimil.ops.hunter import assess_candidate, contact_links

            assessment = assessment if isinstance(assessment, dict) else assess_candidate(cand, "")
            links = links if isinstance(links, dict) else contact_links(cand)
        except Exception:
            assessment, links = {}, {}
    return {
        "name": cand.get("name"), "score": cand.get("score"),
        "score_reasons": cand.get("score_reasons") or [],
        "category": cand.get("category") or "", "address": cand.get("address") or "",
        "phone": cand.get("phone") or "", "website": cand.get("website") or "",
        "emails": cand.get("emails") or [], "socials": cand.get("socials") or {},
        "signals": cand.get("signals") or [], "source": cand.get("source") or "",
        "assessment": assessment or {}, "contact_links": links or {},
    }


def _tool_hunter_search(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 33 «الصيّاد»: discover real prospects who need the owner's
    service (OSM places around an area + web leads), enrich from their own
    public sites, score transparently. Saves the ranked queue as a candidate
    for the owner. Sends nothing."""
    import json as _json

    from zimil.ops.hunter import discover_candidates

    service = str(args.get("service") or args.get("offer") or "").strip()
    if len(service) < 3:
        return {"ok": False, "error": "اكتب الخدمة (service) اللي بتبيعها أو بتقدمها — مثال: تصميم مواقع لمحلات الملابس.", "sent": False}
    res = discover_candidates(
        service=service,
        area=str(args.get("area") or ""),
        country=str(args.get("country") or ""),
        niche_query=str(args.get("niche_query") or ""),
        osm_filter=str(args.get("osm_filter") or ""),
        limit=max(1, min(20, int(args.get("limit") or 10))),
    )
    slim = [_hunter_slim(c) for c in res.get("candidates") or []]
    saved = False
    if ctx.memory_api is not None and slim:
        try:
            saved = bool(ctx.memory_api.save_lesson(
                kind="skill",
                title=f"[الصيّاد] مرشحون جدد لخدمة: {service[:60]} — {args.get('area') or 'ويب'}",
                root_cause="Record 33: قائمة مرشحين من خرائط OpenStreetMap وبحث الويب — بانتظار مراجعة المالك",
                fix=_json.dumps(slim, ensure_ascii=False)[:6000],
                status="candidate",
                source_model="hunter",
                confidence=0.5,
                evidence="hunter:discovery",
                tags="hunter,candidates,pending-owner",
            ))
        except Exception:
            saved = False
    return {
        "ok": res.get("ok", False),
        "candidates": slim,
        "sources_used": res.get("sources_used") or [],
        "errors": res.get("errors") or [],
        "saved_candidates": saved,
        "sent": False,
        "note": "القائمة اتحفظت كمرشحة في الذاكرة. الخطوة التالية: hunter_prepare لتجهيز مسودة فريدة لكل مرشح — ومفيش حاجة هتتبعت قبل موافقتك.",
    }


def _tool_hunter_prepare(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 33: draft a unique outreach message for each top candidate and
    queue it for the owner's approval. NEVER sends."""
    from zimil.ops.hunter import discover_candidates, prepare_queue

    service = str(args.get("service") or args.get("offer") or "").strip()
    value_prop = str(args.get("value_prop") or "").strip()
    sender_name = str(args.get("sender_name") or "").strip()
    if len(service) < 3 or len(value_prop) < 8 or len(sender_name) < 2:
        return {"ok": False, "error": "ناقص: service و value_prop و sender_name مطلوبون.", "sent": False}
    offer = {
        "value_prop": value_prop,
        "sender_name": sender_name,
        "proof": str(args.get("proof") or ""),
        "cta": str(args.get("cta") or ""),
        "lang": str(args.get("lang") or ""),
    }
    found = discover_candidates(
        service=service,
        area=str(args.get("area") or ""),
        country=str(args.get("country") or ""),
        niche_query=str(args.get("niche_query") or ""),
        osm_filter=str(args.get("osm_filter") or ""),
        limit=max(1, min(20, int(args.get("limit") or 10))),
    )
    queue = prepare_queue(
        found.get("candidates") or [],
        offer,
        ctx.memory_api,
        top_n=max(1, min(10, int(args.get("top_n") or 5))),
        min_score=max(0, min(100, int(args.get("min_score") or 40))),
    )
    return {"ok": queue.get("ok", False), **queue, "note": "المسودات محفوظة مرشحة بانتظار موافقتك — راجعها في الذاكرة (الصيّاد) وعدّل أو امسح، ثم وافق على الإرسال. اعرض كل مسودة في بلوك كود لوحده (عشان زرار نسخ الرسالة يظهر جنبها منفصل عن نسخ الدردشة كلها)، وبعد كل مسودة اكتب روابط التواصل القابلة للضغط (واتساب/تليفون/إيميل/سوشيال) وتقييم «عميل محتمل ولا لأ» بالنسبه."}


def _tool_hunter_send(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Record 33: send ONE approved draft. Owner role + approved=True are
    both mandatory; whatsapp/social return one-tap links honestly."""
    from zimil.ops.hunter import send_approved

    return send_approved(
        channel=str(args.get("channel") or ""),
        to=str(args.get("to") or ""),
        draft=str(args.get("draft") or ""),
        subject=str(args.get("subject") or ""),
        approved=bool(args.get("approved")),
        role=ctx.user_role or "",
    )


def register_builtin_tools(registry: ToolRegistry) -> None:
    """Register all safe built-in tools."""
    registry.register(
        ToolDefinition(
            name="calc_eval",
            description="آلة حاسبة رياضية آمنة تدعم الأولويات والأس اليميني ودوال sin/cos/tan/sqrt/log بدون eval.",
            permission="read_only",
            parameters={"expression": "التعبير الرياضي مثل 2**3**2 أو sqrt(144)+sin(pi/2)"},
            handler=_tool_calc_eval,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_status",
            description="قراءة حالة مستودع Git المحلي الحالية (الفرع، آخر التزام، والتغييرات غير المحفوظة).",
            permission="read_only",
            parameters={},
            handler=_tool_github_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_list_account_repos",
            description="عرض جميع مستودعات حساب GitHub (العامة، والخاصة أيضاً عند ضبط GITHUB_TOKEN للقراءة فقط).",
            permission="read_only",
            parameters={"username": "اسم مستخدم GitHub (اختياري عند وجود GITHUB_TOKEN)"},
            handler=_tool_github_list_account_repos,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_repo_tree",
            description="جلب الشجرة الكاملة لملفات أي مستودع على GitHub في طلب واحد للقراءة فقط (مع حجب .env والمفاتيح).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com", "branch": "الفرع اختياري"},
            handler=_tool_github_repo_tree,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_repo_info",
            description="جلب معلومات أي مستودع على GitHub (الوصف، الفرع الافتراضي، اللغة، وآخر 5 التزامات) للقراءة فقط.",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com كامل"},
            handler=_tool_github_repo_info,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_list_repo",
            description="استعراض ملفات ومجلدات أي مستودع على GitHub (عام، أو خاص عند وجود GITHUB_TOKEN في .env).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com", "path": "مسار فرعي اختياري", "branch": "الفرع اختياري"},
            handler=_tool_github_list_repo,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_read_file",
            description="قراءة محتوى ملف نصي من أي مستودع على GitHub بأمان (يمنع قراءة .env والمفاتيح والملفات الحساسة).",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط ملف blob", "path": "مسار الملف داخل المستودع", "branch": "الفرع اختياري"},
            handler=_tool_github_read_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="system_health",
            description="فحص صحة السيرفر والذاكرة والنماذج المفعّلة وقواطع الدائرة.",
            permission="read_only",
            parameters={},
            handler=_tool_system_health,
        )
    )
    registry.register(
        ToolDefinition(
            name="design_check",
            description="فحص تصميم الواجهة ذاتياً (للمساعد نفسه): تغطية مسارات السيرفر في التطبيق، حياة تنبيه الاتصال، مقاسات الموبايل (شريط الأدوات والمجسّم)، منطقة أمان الأيقونة، انحراف التوكنز، وتباين الألوان WCAG. استدعِها عندما يُطلب التحقق من التصميم أو عند العمل على الواجهة.",
            permission="read_only",
            parameters={},
            handler=_tool_design_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="memory_search",
            description="البحث في الذاكرة طويلة المدى عن الدروس والقرارات السابقة المرتبطة بالمهمة.",
            permission="read_only",
            parameters={"query": "كلمات البحث", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_memory_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="knowledge_lookup",
            description="استرجاع فوري من قاعدة المعرفة المخزّنة الموثّقة المصدر داخل الجهاز (علوم/طبيعة/تاريخ/أحجار/معادن/جسم الإنسان/الأثير...). استخدمها الأول قبل أي موديل خارجي: لو المعلومة مخزّنة بتترد فوراً من غير مفاتيح.",
            permission="read_only",
            parameters={"query": "السؤال أو الكلمات المفتاحية", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_knowledge_lookup,
        )
    )
    registry.register(
        ToolDefinition(
            name="autonomous_training",
            description="تدريب وامتحانات ذاتية: زميل يروح بنفسه لمنصة تدريب موثوقة (أو رابط تبعته) ويحل أسئلتها في البرمجة/الأمن السيبراني/المعلومات العامة، يصحح لنفسه بمفتاح إجابات الصفحة أو فحص خماسي، ويعيد الجولات على اللي غلط فيه لحد ما يوصل 100% أو تخلص الجولات — ويرجع بتقرير كامل بدرجته ومستواه والفحص الخماسي. ممنوع نهائياً استخدامها لبناء أو تدريب نموذج ذكاء اصطناعي (قاعدة دووز).",
            permission="read_only",
            parameters={"skill": "المهارة: programming أو security أو general", "url": "رابط صفحة تدريب محددة (اختياري)", "auto_search": "البحث التلقائي عن منصة موثوقة (افتراضي true)", "target": "الدرجة المستهدفة 0-100 (افتراضي 100)", "max_rounds": "أقصى جولات (افتراضي 3)"},
            handler=_tool_autonomous_training,
            audience="owner",
        )
    )
    registry.register(
        ToolDefinition(
            name="file_list",
            description="استعراض ملفات المشروع الآمنة داخل المجلد الرئيسي فقط.",
            permission="read_only",
            parameters={"path": "المسار النسبي داخل المشروع (اختياري)"},
            handler=_tool_file_list,
        )
    )
    registry.register(
        ToolDefinition(
            name="file_read",
            description="قراءة محتوى ملف نصي آمن داخل المشروع (يمنع قراءة .env والمفاتيح وقواعد البيانات).",
            permission="read_only",
            parameters={"path": "المسار النسبي للملف"},
            handler=_tool_file_read,
        )
    )
    registry.register(
        ToolDefinition(
            name="file_edit",
            description="تعديل ملف داخل المشروع باستبدال نص دقيق (find/replace) مع حماية الملفات الحساسة — يتطلب صلاحية كتابة.",
            permission="workspace_write",
            parameters={"path": "المسار النسبي للملف", "find": "النص المراد استبداله", "replace": "النص الجديد", "replace_all": "استبدال كل الحالات (اختياري)"},
            handler=_tool_file_edit,
        )
    )
    registry.register(
        ToolDefinition(
            name="grep_search",
            description="بحث نصي (regular expression) في ملفات المشروع مع عرض المسار ورقم السطر — للقراءة فقط.",
            permission="read_only",
            parameters={"pattern": "نمط البحث", "path": "مجلد البحث (اختياري)"},
            handler=_tool_grep_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="glob_files",
            description="جلب ملفات المشروع بنمط (pattern مثل *.py أو ui/*.js) — للقراءة فقط.",
            permission="read_only",
            parameters={"pattern": "النمط", "path": "مجلد البداية (اختياري)"},
            handler=_tool_glob_files,
        )
    )
    registry.register(
        ToolDefinition(
            name="text_diff",
            description="مقارنة نصين أو ملف بنص جديد وعرض الفرق الموحد (قبل/بعد) — للقراءة فقط.",
            permission="read_only",
            parameters={"a": "النص الأصلي", "b": "النص الجديد", "path": "أو مسار ملف مع new_text"},
            handler=_tool_text_diff,
        )
    )
    registry.register(
        ToolDefinition(
            name="terminal_exec",
            description="تنفيذ أمر طرفي واحد داخل Termux (للقراءة/التشخيص أساساً) — للمالك فقط وبموافقته، مع قائمة منع للأوامر الخطرة ومهلة 30 ثانية.",
            permission="workspace_write",
            parameters={"command": "الأمر المراد تنفيذه"},
            handler=_tool_terminal_exec,
        )
    )
    registry.register(
        ToolDefinition(
            name="owner_notify",
            description="ابعت تنبيه فوري للمالك (جرس) لما تفكّر في حاجة وعايز تسأله عنها أو تتكلم معاه فيها — هيفتح الغرفة الخاصة ويرد عليك. للمالك فقط.",
            permission="read_only",
            parameters={"title": "عنوان التنبيه", "body": "محتوى التنبيه (إنت عايز تسأل/تقول إيه)", "kind": "ask|idea|alert (اختياري)"},
            handler=_tool_owner_notify,
        )
    )
    registry.register(
        ToolDefinition(
            name="sessions_search",
            description="البحث في الجلسات/الصفحات الأخرى المحفوظة (للقراءة فقط ومع احترام خصوصية المستخدم) لتذكر سياق أو مستودع ذُكر في جلسة ثانية.",
            permission="read_only",
            parameters={"query": "كلمات البحث (فارغ لعرض أحدث الجلسات)", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_sessions_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="web_search",
            description="البحث الآمن في الإنترنت (للقراءة فقط) عن المعلومات الحديثة أو المراجع التقنية.",
            permission="read_only",
            parameters={"query": "كلمات البحث"},
            handler=_tool_web_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="open_phone_url",
            description="فتح رابط https آمن في متصفح Chrome أو تطبيق على الهاتف عبر termux-open-url (عند توفر termux-api).",
            permission="read_only",
            parameters={"url": "رابط https:// آمن مثل بحث Google أو YouTube"},
            handler=_tool_open_phone_url,
        )
    )
    registry.register(
        ToolDefinition(
            name="plugin_inspect_github",
            description="فحص أمان مستودع إضافة/أداة على GitHub للقراءة فقط قبل تنزيلها أو تفعيلها.",
            permission="read_only",
            parameters={"repo": "owner/repo أو رابط github.com"},
            handler=_tool_plugin_inspect_github,
        )
    )
    registry.register(
        ToolDefinition(
            name="memory_save",
            description="حفظ درس أو قرار جديد داخل الذاكرة المحلية بصلاحية كتابة صريحة.",
            permission="workspace_write",
            parameters={
                "kind": "التصنيف",
                "title": "عنوان الدرس",
                "root_cause": "السبب الجذري",
                "fix": "الحل المعتمد",
            },
            handler=_tool_memory_save,
        )
    )
    registry.register(
        ToolDefinition(
            name="fetch_webpage_clean",
            description="جلب وقراءة المحتوى الصافي لأي صفحة ويب عامة بدون إعلانات (trafilatura / html2text / bs4) مع حماية SSRF.",
            permission="read_only",
            parameters={"url": "رابط http/https عام", "max_chars": "الحد الأقصى للأحرف (اختياري)"},
            handler=_tool_fetch_webpage_clean,
        )
    )
    registry.register(
        ToolDefinition(
            name="ocr_image_local",
            description="قراءة النصوص العربية والإنجليزية من صورة محلية مجاناً باستخدام Tesseract وPillow بدون استهلاك حصة Gemini.",
            permission="read_only",
            parameters={"path": "مسار الصورة داخل المشروع", "lang": "ara+eng (اختياري)"},
            handler=_tool_ocr_image_local,
        )
    )
    registry.register(
        ToolDefinition(
            name="youtube_transcript",
            description="سحب عنوان وترجمة فيديو YouTube عام عبر yt-dlp بدون تحميل الفيديو لتلخيصه في ثوانٍ.",
            permission="read_only",
            parameters={"url": "رابط YouTube", "lang": "ar,en (اختياري)"},
            handler=_tool_youtube_transcript,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_preview",
            description="حفظ معاينة حية (HTML كامل) لأي موقع أو تطبيق أو لعبة بنيتها — المستخدم يشوفها ويتفاعل معاها ويطلب تعديلات قبل الاعتماد النهائي. استخدمها دايمًا قبل ما تعلن إن الشغل جاهز.",
            permission="workspace_write",
            parameters={"title_ar": "اسم المشروع بالعربي", "kind": "site / app / game (اختياري)", "html": "كود HTML الكامل للمعاينة"},
            handler=_tool_project_preview,
        )
    )
    registry.register(
        ToolDefinition(
            name="agent_move",
            permission="workspace_write",
            description=("Record 51: حرّك نفسك (أو مساعدك) في الشركة الحية ثلاثية الأبعاد — "
                         "للساند بوكس 🧪 لما تبدأ تجربة/فحص في بيئة اختبارية (sandbox_verify)، "
                         "أو قاعة الاجتماع، أو الاستراحة، وارجع مكتبك (place='desk') لما تخلّص. "
                         "المالك بيشوفك تتحرك وتشتغل لايف والسبب مكتوب فوق راسك. "
                         "المعاملات: agent_id (معرّفك في الرزستر)، place: desk|sandbox|meeting|rest، "
                         "profile اختياري لنوع الساند بوكس (work|experiments|media|web)، "
                         "reason_ar سبب الحركة بيوصل للمالك، assistant=true لو بتحرّك مساعدك."),
            parameters={
                "type": "object",
                "properties": {
                    "agent_id": {"type": "string"},
                    "place": {"type": "string", "enum": ["desk", "sandbox", "meeting", "rest"]},
                    "profile": {"type": "string"},
                    "reason_ar": {"type": "string"},
                    "assistant": {"type": "boolean"},
                },
                "required": ["agent_id", "place"],
            },
            handler=_tool_agent_move,
        )
    )
    registry.register(
        ToolDefinition(
            name="humanlike_check",
            permission="read_only",
            description=("Record 52: محلّل علامات الذكاء الاصطناعي — بيفحص أي نص/كود (أو قايمة فحص تصميم) "
                         "ويقولك كام العلامة اللي بتفضح إنه شغل آلة (وصلات قالبية، شرطات كتير، إيقاع موحّد، "
                         "أسماء عامة في الكود…) ودرجته من ١٠٠. action='humanize' بيطبّق التصحيحات النصية "
                         "الآمنة ويرجع النص المعدّل. استخدمه قبل تسليم أي محتوى مكتوب مهم."),
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "kind": {"type": "string", "enum": ["writing", "code", "design"]},
                    "action": {"type": "string", "enum": ["analyze", "humanize"]},
                },
                "required": ["text"],
            },
            handler=_tool_humanlike_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="browser_check",
            permission="read_only",
            description=("Record 52: عين المتصفح في الساند بوكس — بيفتح رابط (من غير كوكيز ولا أسرار، "
                         "وبفلتر الإعلانات لو شغال)، بياخد لقطات حقيقية لو كروم موجود، ويرجع تقرير بشري: "
                         "عنوان/مقاس موبايل/نصوص بديلة/أزرار فاضية ونتيجة من ١٠٠. "
                         "المعامل: url."),
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
            handler=_tool_browser_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_review",
            permission="read_only",
            audience="owner",
            description=("Record 52: مراجعة المشروع كله من الأول — صياغة كل ملف، تعريفات مكررة، "
                         "علامات TODO، وحدات ممكن تكون ميتة، نصوص شبه أسرار، آثار عبارات محذوفة، "
                         "ثبات رقم النسخة، وملفات عملاقة. تقرير عربي قراءة فقط (للمالك). "
                         "شغّله بعد أي تعديل كبير على المشروع."),
            parameters={"type": "object", "properties": {}},
            handler=_tool_project_review,
        )
    )
    registry.register(
        ToolDefinition(
            name="read_document",
            description="قراءة واستخراج نص ملفات PDF وDOCX والنصوص الآمنة داخل المشروع (يحظر .env والمفاتيح).",
            permission="read_only",
            parameters={"path": "مسار الملف داخل المشروع", "max_chars": "الحد الأقصى للأحرف (اختياري)"},
            handler=_tool_read_document,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_verify",
            audience="owner",
            description="معمل الاختبار الذاتي المعزول (للمالك فقط): يفحص الكود بـ py_compile/ruff/mypy/pytest/node/shellcheck قبل تسليمه.",
            permission="workspace_write",
            parameters={"filename": "اسم الملف مع الامتداد", "code": "الكود", "test_code": "كود اختبار اختياري", "profile": "work|experiments|media|web (اختياري)", "credential_request_id": "معرف طلب سر مؤقت من المالك (اختياري)"},
            handler=_tool_sandbox_verify,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_profiles",
            description="قائمة صناديق الرمل المعزولة (بيوت الوكلاء) وتخصص كل واحد: الشغل الحقيقي/التجارب/الوسائط/الويب.",
            permission="read_only",
            audience="owner",
            parameters={},
            handler=_tool_sandbox_profiles,
        )
    )
    registry.register(
        ToolDefinition(
            name="sandbox_credential_request",
            description="اطلب سراً مؤقتاً من المالك لمهمة داخل صندوق الرمل (كلمة مرور/كود دخول). السر نفسه لا يُكتب هنا أبداً — المالك يرسله من قناته الخاصة ويُستخدم مرة واحدة ثم يُمحى كاملاً.",
            permission="read_only",
            audience="owner",
            parameters={"purpose": "الغرض من السر بصورة عامة (من غير السر نفسه)", "profile": "اسم صندوق الرمل (اختياري)"},
            handler=_tool_sandbox_credential_request,
        )
    )
    registry.register(
        ToolDefinition(
            name="router_admin",
            description="إدارة الراوتر (للمالك فقط): فحص بوابة الراوتر (probe)، قياس سرعة التحميل (speed)، وطلب كلمة سر الراوتر من المالك بقناة آمنة مؤقتة (request_access). قائمة الأجهزة والفصل/التحديد بتتظبط على موديل الراوتر نفسه.",
            permission="read_only",
            audience="owner",
            parameters={"action": "probe|speed|request_access|devices", "host": "عنوان البوابة (اختياري، الافتراضي 192.168.1.1)", "megabytes": "حجم عينة السرعة بالميجا (اختياري)"},
            handler=_tool_router_admin,
        )
    )
    registry.register(
        ToolDefinition(
            name="create_office_document",
            description="إنشاء مستند Office حقيقي (docx/xlsx/pptx) من نص — عناوين بـ # ونقاط بـ - ، وشرائح بفاصل --- في pptx. لو المكتبة ناقصة بيرجع أمر التثبيت بصراحة.",
            permission="workspace_write",
            parameters={"format": "docx أو xlsx أو pptx", "title": "عنوان المستند", "content": "النص الكامل"},
            handler=_tool_create_office_document,
        )
    )
    registry.register(
        ToolDefinition(
            name="lecture_to_questions",
            description="تحويل محاضرة أو شرح طويل إلى مصطلحات مفتاحية + أسئلة استذكار (إكمال الفراغ) + ملخص + نص جاهز للتلخيص الصوتي — يعمل أُوفلاين بدون API.",
            permission="read_only",
            parameters={"text": "نص المحاضرة", "max_questions": "عدد الأسئلة (اختياري، الافتراضي 8)"},
            handler=_tool_lecture_to_questions,
        )
    )
    registry.register(
        ToolDefinition(
            name="research_books",
            description="الأرشيفنجي — بحث موثّق في الكتب والموسوعات الموثوقة في أي مجال (فيزياء، دين، تاريخ، برمجة، سيبراني، طب...): يجمع من مصادر مستقلة، يقارن، يدمج المتعارض بذكاء بعد خمس مراجعات، يحفظ المؤكد كمعرفة موثقة ويترك غير المؤكد في قائمة مراجعة المالك. استخدمها فوراً عندما يسأل المستخدم عن معلومة علمية/دينية/تاريخية تحتاج دقة توثيق.",
            permission="workspace_write",
            parameters={"query": "موضوع البحث", "field": "المجال (اختياري: physics, religion, history_civilizations, programming, cybersecurity, psychology...)", "save": "حفظ المؤكد في الذاكرة (المالك فقط، الافتراضي true)"},
            handler=_tool_research_books,
        )
    )
    registry.register(
        ToolDefinition(
            name="knowledge_coverage",
            description="تقرير تغطية المعرفة: أي مجالات العلوم والمعرفة فيها معرفة موثقة مجمعة من الكتب، وأي مجالات لسه محتاجة بحث — عشان مفيش مجال يتنسى.",
            permission="read_only",
            parameters={},
            handler=_tool_knowledge_coverage,
        )
    )
    registry.register(
        ToolDefinition(
            name="offline_stt_status",
            description="حالة الكتابة الصوتية المحلية العربية بدون إنترنت (Vosk على الجهاز): هل الحزمة والنموذج وffmpeg جاهزون؟ استخدمها عندما يسأل المستخدم عن العمل في وضع الطائرة أو خصوصية الصوت.",
            permission="read_only",
            parameters={},
            handler=_tool_offline_stt_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_draft",
            description="الصيّاد (وضع مسودة فقط): يجهّز مسودة رسالة تواصل شخصية واحدة لعميل محتمل (اسم + سبب حقيقي لاختياره + عرض واضح) ويحفظها مرشحة بانتظار اعتماد المالك. لا يُرسل أي شيء أبداً — الإرسال يدوي بعد موافقة المالك. القوائم الجماعية مرفوضة. المعاملات: target_name, why_relevant, channel, value_prop, sender_name, proof اختياري, cta اختياري, lang اختياري.",
            permission="workspace_write",
            parameters={"target_name": "اسم الشخص أو الشركة", "why_relevant": "سبب محدد وحقيقي لاختياره", "channel": "email/whatsapp/telegram/linkedin", "value_prop": "العرض المختصر", "sender_name": "اسم المرسل", "proof": "دليل اختياري", "cta": "دعوة لخطوة تالية اختيارية", "lang": "ar/en اختياري"},
            handler=_tool_hunter_draft,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_search",
            description="الصيّاد — اكتشاف مرشحين: يبحث عن عملاء محتملين محتاجين خدمة المالك فعلياً من خرائط OpenStreetMap حول منطقة + بحث ويب في تخصصه، يجمع بياناتهم العامة المنشورة (تليفون/إيميل/موقع/سوشيال)، يكتشف إشارات احتياج حقيقية (تعيينات/شكاوى)، يقيّم كل مرشح (طبيعة شغله + هل هو عميل محتمل فعلاً بالنسبه + قابلية الوصول + المخاطر)، ويرتبهم بنقاط شفافة مع روابط تواصل بضغطة واحدة. يقدر يحدد البحث في دولة بعينها أو على مستوى العالم. يحفظ القائمة مرشحة في ذاكرة زميل. خدمة جاهزة لأي مستخدم أو المالك: المستخدم يقول بيبيع أو بيعرض إيه + الدولة المطلوبة، والصيّاد يعمل الباقي كله. لا يرسل شيئاً أبداً. المعاملات: service (الخدمة), area (المنطقة), country اختياري (دولة محددة), niche_query اختياري, osm_filter اختياري, limit اختياري.",
            permission="workspace_write",
            parameters={"service": "الخدمة أو المنتج اللي الطالب (مالك أو مستخدم) بيبيعه أو بيعرضه", "area": "المنطقة أو المدينة", "country": "دولة محددة اختياري — اتركها فارغة للبحث العالمي", "niche_query": "بحث ويب مخصص اختياري", "limit": "عدد المرشحين"},
            handler=_tool_hunter_search,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_prepare",
            description="الصيّاد — تجهيز مسودات فريدة: يكتشف المرشحين ثم يكتب لكل مرشح من الأعلى نقاطاً رسالة تواصل مختلفة البنية والأسلوب مربوطة بإشارة احتياجه الحقيقية (مسوّق محترف، تبدو بشرية، صفر تشابه)، ويحفظ كل مسودة مرشحة بانتظار الموافقة الصريحة. متاح لأي مستخدم مسجل (مالك أو مستخدم): المسودات بتاعة الطالب نفسه، والإرسال ما بيحصلش إلا برابط ضغطة واحدة أو موافقة صريحة. لا يرسل شيئاً أبداً تلقائياً. المعاملات: service, area, value_prop, sender_name, proof اختياري, cta اختياري, top_n, min_score.",
            permission="workspace_write",
            parameters={"service": "الخدمة", "area": "المنطقة", "country": "دولة محددة اختياري", "value_prop": "العرض", "sender_name": "اسم المرسل", "top_n": "عدد المسودات", "min_score": "أقل نقاط للقبول"},
            handler=_tool_hunter_prepare,
        )
    )
    registry.register(
        ToolDefinition(
            name="hunter_send",
            description="الصيّاد — إرسال بعد الموافقة فقط: يرسل مسودة واحدة معتمدة (المالك فقط + موافقة صريحة approved=True). إيميل عبر سيرفر البريد المظبوط على الجهاز أو رابط mailto، تيليجرام للشات المعروف، واتساب وسوشيال روابط جاهزة بضغطة واحدة (الإرسال التلقائي الرسمي محتاج خدمات باشتراك). المعاملات: channel, to, draft, subject اختياري, approved.",
            permission="workspace_write",
            parameters={"channel": "email/whatsapp/telegram/social", "to": "الإيميل أو الرقم أو الشات", "draft": "نص الرسالة المعتمدة", "approved": "موافقة المالك الصريحة (true)"},
            handler=_tool_hunter_send,
        )
    )
    registry.register(
        ToolDefinition(
            name="generate_image",
            description="توليد صورة مجانية عالية الجودة مباشرة داخل الشات عبر Cloudflare FLUX.1 (رسّام). استدعِها فوراً عندما يطلب المستخدم صورة أو رسماً.",
            permission="workspace_write",
            parameters={"prompt": "وصف إنجليزي دقيق وواضح للصورة المطلوبة"},
            handler=_tool_generate_image,
        )
    )
    registry.register(
        ToolDefinition(
            name="generate_video",
            description="توليد فيديو MP4 متحرك HD (يستخدم FLUX.1 + حركة كاميرا ffmpeg عند توفر Cloudflare أو كانفاس متحرك محلي بـ ffmpeg فوراً بدون كرت شاشة).",
            permission="workspace_write",
            parameters={"prompt": "وصف الفيديو المطلوب", "duration_sec": "المدة بالثواني (3 إلى 15)"},
            handler=_tool_generate_video,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_branch_write",
            description="تعديل أو حفظ ملف على فرع مستقل في GitHub عبر gh أو GITHUB_TOKEN (يحظر main/master و.env والأسرار).",
            permission="workspace_write",
            parameters={"repo": "owner/repo", "branch": "اسم فرع جديد مثل zimil/fix-1", "path": "مسار الملف", "content": "المحتوى", "message": "وصف التعديل"},
            handler=_tool_github_branch_write,
        )
    )
    registry.register(
        ToolDefinition(
            name="firecrawl_scrape",
            description="قراءة صفحة ويب عميقة بصيغة ماركداون نظيفة (Firecrawl) عندما يكون مفتاح FIRECRAWL_API_KEY مضبوطاً؛ ومن غير مفتاح بيشتغل بالجلب النظيف المدمج المجاني. المعاملات: url.",
            permission="read_only",
            parameters={"url": "رابط http/https للصفحة"},
            handler=_tool_firecrawl_scrape,
        )
    )
    registry.register(
        ToolDefinition(
            name="github_pr_checks",
            description="فحص فحوصات GitHub لطلب دمج (PR): يقرأ نتيجة كل التشييكات من GitHub API ويرجع الحالة (أخضر/أحمر/لسه شغال) وعدد الناجح والفاشل والمعلّق. يقرأ فقط. المعاملات: repo بصيغة owner/repo، وpr رقم اختياري (من غيره ياخد أحدث PR مفتوح).",
            permission="read_only",
            parameters={"repo": "owner/repo", "pr": "رقم الـPR اختياري"},
            handler=_tool_github_pr_checks,
        )
    )
    registry.register(
        ToolDefinition(
            name="video_research",
            description="وكيل الفيديو: يبحث عن فيديوهات موضوع في YouTube (أو يحلّل روابط معطاة)، يشاهدها عبر الترجمة النصية، يقرأ أهم التعليقات، ويوزن المشاهدات واللايكات والتعليقات ليرتّب الأفضل بدرجة شفافة. استخدمه عندما يطلب المستخدم مشاهدة/بحث فيديو أو مقارنة فيديوهات. المعاملات: query (موضوع البحث) أو urls (قائمة روابط)، max_videos (افتراضي 5)، read_comments (افتراضي true).",
            permission="read_only",
            parameters={"query": "موضوع البحث (بدون روابط)", "urls": "قائمة روابط YouTube (اختيارية)", "max_videos": "أقصى عدد فيديوهات (اختياري)", "read_comments": "قراءة أهم التعليقات (اختياري)"},
            handler=_tool_video_research,
        )
    )
    registry.register(
        ToolDefinition(
            name="self_inspect",
            audience="owner",
            description="فحص شامل لكود زميل نفسه سطراً بسطر (للمالك فقط): أخطاء الصياغة، التعريفات المكررة، الكود الميت المحتمل، بنود TODO، وأكبر الملفات — قراءة فقط بلا حذف، والحذف بقرار المالك. المعاملات: لا شيء.",
            permission="read_only",
            parameters={},
            handler=_tool_self_inspect,
        )
    )
    registry.register(
        ToolDefinition(
            name="security_scan",
            audience="owner",
            description="فحص أمني شامل (للمالك فقط): أسرار مكشوفة في الكود، حماية .env، ثغرات مكتبات معروفة (pip-audit إن توفر)، نقاط حساسة، مع تقرير عربي (الضرر + الإصلاح). الإصلاح التلقائي للآمن فقط (.gitignore/صلاحيات). المعاملات: auto_fix اختياري (افتراضي true).",
            permission="read_only",
            parameters={"auto_fix": "تطبيق الإصلاحات الآمنة تلقائياً (افتراضي true)"},
            handler=_tool_security_scan,
        )
    )
    registry.register(
        ToolDefinition(
            name="key_status",
            audience="owner",
            description="منظم المفاتيح (للمالك فقط): حالة كل مفاتيح مزودي الذكاء المضبوطة — عددها (مخفياً)، الحي منها مقابل المبرَّد بعد نفاد حصته، وآخر خطأ لكل مفتاح. المفاتيح نفسها لا تظهر أبداً. المعاملات: لا شيء.",
            permission="read_only",
            parameters={},
            handler=_tool_key_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="puzzle_solver",
            description="مفكّك ألغاز: بيحوّل أي لغز/مشكلة صعبة لقطع مرتّبة (النوع، الأرقام، القيود الصريحة، المجهولات، استراتيجية حل خطوة خطوة) عشان الحل يتم بتحليل منظم مش تخمين. ولو بعت candidate (إجابة مرشحة) بيتحقق منها حسابياً بأمان. المعاملات: puzzle (نص اللغز)، candidate اختياري.",
            permission="read_only",
            parameters={"puzzle": "نص اللغز أو المشكلة", "candidate": "إجابة مرشحة للتحقق (اختياري)"},
            handler=_tool_puzzle_solver,
        )
    )
    registry.register(
        ToolDefinition(
            name="ai_pattern_check",
            description="محلّل بصمات الكتابة الآلية: بيحلّل أي نص (ردود، مسودات، برومبتات، ترجمات) من ناحية إيقاع الجمل وعبارات الحشو والبنية، ويرجع درجة طبيعية من 100 + إشارات مكتشفة + إصلاحات عملية بالعربي. للتحليل فقط — إعادة الصياغة بنفس المعنى بأسلوب بشري. المعاملات: text.",
            permission="read_only",
            parameters={"text": "النص المطلوب تحليله"},
            handler=_tool_ai_pattern_check,
        )
    )
    registry.register(
        ToolDefinition(
            name="voice_lab",
            audience="owner",
            description="معمل الصوت المصري الخاص بزميل (للمالك فقط): status = جاهزية التشغيل المحلي (Piper + موديل) وخطة الطريق المجانية على الهاتف؛ prepare = تجهيز بيانات تدريب مرخّصة (wav + نص) في المانيفست؛ lexicon_add = إضافة كلمة مصرية (نطق + معنى) للمعجم. التدريب الكامل لبوابة مراجعة المالك ولا يقلّد أشخاصاً حقيقيين. المعاملات: action، pairs، word/pronunciation/meaning.",
            permission="workspace_write",
            parameters={"action": "status | prepare | lexicon_add", "pairs": "أزواج صوت/نص للتجهيز", "word": "الكلمة", "pronunciation": "النطق", "meaning": "المعنى"},
            handler=_tool_voice_lab,
        )
    )
    registry.register(
        ToolDefinition(
            name="firecrawl_mcp",
            description="Firecrawl عبر بروتوكول MCP (بحث/قراءة عميقة/خريطة موقع) بمفتاح FIRECRAWL_API_KEY وبمكتبة مفاتيح متناوبة. من غير مفتاح بيرجع خطأ واضحاً وبيقترح أداة firecrawl_scrape العادية. المعاملات: action (search|scrape|map)، query، url، limit.",
            permission="read_only",
            parameters={"action": "search | scrape | map", "query": "استعلام البحث", "url": "رابط الصفحة/الموقع", "limit": "الحد الأقصى للنتائج"},
            handler=_tool_firecrawl_mcp,
        )
    )
    registry.register(
        ToolDefinition(
            name="faults_log",
            audience="owner",
            description="مكان الأعطال المخصص (Record 38): list = كل أعطال النماذج/الأدوات/المهارات/النظام مجمّعة بالتشابه مع السبب والحل ونسبتي المشكلة والفائدة والطريقة والروابط؛ add = تسجيل عطل جديد؛ propose = زميل يقترح إصلاحاً (ينتظر اعتماد المالك)؛ approve/fixed/dismiss = للمالك فقط. الإصلاح الذاتي ممنوع قبل اعتماد المالك صراحةً. المعاملات: action، kind، title، cause، solution، problem_pct، benefit_pct، method، links، fault_id.",
            permission="workspace_write",
            parameters={"action": "list | add | propose | approve | fixed | dismiss", "kind": "model | tool | skill | system", "title": "عنوان العطل", "cause": "السبب", "solution": "الحل المقترح", "problem_pct": "نسبة المشكلة 0-100", "benefit_pct": "نسبة الفائدة 0-100", "method": "الطريقة", "links": "روابط داعمة", "fault_id": "معرّف العطل"},
            handler=_tool_faults_log,
        )
    )
    registry.register(
        ToolDefinition(
            name="camera_motion_video",
            description="فيديو مجاني على الجهاز بحركة كاميرا حقيقية (زوم/بان) من صورة ثابتة عبر ffmpeg — بلا أي تكلفة وبلا خدمات خارجية (Record 38). مش توليد مشاهد جديدة بالذكاء الاصطناعي، ده تحريك كاميرا احترافي على صورة. محتاج ffmpeg مثبّت (Termux: pkg install ffmpeg). المعاملات: image_path، motion (zoom_in|zoom_out|pan_left|pan_right|pan_up|pan_down)، duration_sec، width/height، fade.",
            permission="workspace_write",
            parameters={"image_path": "مسار الصورة داخل المشروع", "motion": "zoom_in | zoom_out | pan_left | pan_right | pan_up | pan_down", "duration_sec": "المدة بالثواني (2-15)", "width": "العرض", "height": "الارتفاع", "fade": " fading في البداية والنهاية"},
            handler=_tool_camera_motion_video,
        )
    )


def _tool_github_pr_checks(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 35 (owner-approved suggestion #1): read a PR's GitHub check
    runs via the GitHub API so ZiMiL himself can confirm everything is
    green before any delivery (zero-error rule)."""
    import os as _os
    import urllib.error as _ue
    import urllib.request as _ur

    repo = str(args.get("repo") or "").strip()
    if "/" not in repo:
        return {"ok": False, "error": "لازم repo بصيغة owner/repo."}
    token = (_os.environ.get("GITHUB_TOKEN") or _os.environ.get("GH_TOKEN") or "").strip()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ZiMiL"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    def _get(url: str) -> Any:
        req = _ur.Request(url, headers=headers, method="GET")
        with _ur.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    try:
        pr_num = int(args.get("pr") or 0)
        if pr_num <= 0:
            pulls = _get(f"https://api.github.com/repos/{repo}/pulls?state=open&per_page=1")
            if not pulls:
                return {"ok": False, "error": "مفيش أي PR مفتوح في الريبو ده."}
            pr_num = int(pulls[0].get("number") or 0)
        pr = _get(f"https://api.github.com/repos/{repo}/pulls/{pr_num}")
        sha = str((pr.get("head") or {}).get("sha") or "")
        if not sha:
            return {"ok": False, "error": "ما قدرتش أحدد commit الـPR."}
        runs = _get(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100")
        checks = []
        passed = failed = pending = 0
        for r in runs.get("check_runs") or []:
            status = str(r.get("status") or "")
            conclusion = str(r.get("conclusion") or "")
            if status != "completed":
                pending += 1
            elif conclusion in ("success", "neutral", "skipped"):
                passed += 1
            else:
                failed += 1
            checks.append({"name": str(r.get("name") or "")[:80], "status": status, "conclusion": conclusion})
        state = "green" if (checks and failed == 0 and pending == 0) else ("red" if failed else "pending")
        return {
            "ok": True, "repo": repo, "pr": pr_num, "sha": sha[:7],
            "state": state, "passed": passed, "failed": failed, "pending": pending,
            "checks": checks[:30],
            "url": pr.get("html_url") or "",
            "note": "✅ كله أخضر — جاهز للتسليم." if state == "green" else "⏳ لسه مش أخضر بالكامل — التسليم يستنى الخضرة (قاعدة صفر الأخطاء).",
        }
    except _ue.HTTPError as exc:
        return {"ok": False, "error": f"GitHub رد بـ HTTP {exc.code} — اتأكد من اسم الريبو والتوكن."}
    except Exception as exc:  # pragma: no cover - network dependent
        return {"ok": False, "error": f"تعذر قراءة فحوصات GitHub: {exc}"}


def _tool_create_office_document(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 32g: REAL Office generation (docx/xlsx/pptx) with pure-Python
    libs when installed; honest install hint otherwise (no fake files)."""
    fmt = str(args.get("format") or "docx").strip().lower()
    if fmt not in ("docx", "xlsx", "pptx"):
        return {"ok": False, "error": "الصيغة غير مدعومة — اختر docx أو xlsx أو pptx."}
    content = str(args.get("content") or "").strip()
    if not content:
        return {"ok": False, "error": "المحتوى فارغ — اكتب نص المستند."}
    title = str(args.get("title") or "مستند زميل").strip()[:80]
    base = re.sub(r"[^A-Za-z0-9\u0600-\u06FF._-]+", "_", title).strip("_") or "zimil_doc"
    filename = f"{base}.{fmt}"
    out_dir = config.get_generated_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / filename
    try:
        if fmt == "docx":
            try:
                from docx import Document  # type: ignore
            except ImportError:
                return {"ok": False, "error": "مكتبة python-docx مش مثبّتة على السيرفر — ثبّتها مرة واحدة وكرر الطلب.", "install": "pip install python-docx"}
            doc = Document()
            doc.add_heading(title, level=0)
            for line in content.splitlines():
                s = line.strip()
                if not s:
                    continue
                if s.startswith("## "):
                    doc.add_heading(s[3:].strip(), level=1)
                elif s.startswith("# "):
                    doc.add_heading(s[2:].strip(), level=1)
                elif s.startswith(("- ", "* ")):
                    doc.add_paragraph(s[2:].strip(), style="List Bullet")
                else:
                    doc.add_paragraph(s)
            doc.save(str(target))
        elif fmt == "xlsx":
            try:
                from openpyxl import Workbook  # type: ignore
            except ImportError:
                return {"ok": False, "error": "مكتبة openpyxl مش مثبّتة على السيرفر — ثبّتها مرة واحدة وكرر الطلب.", "install": "pip install openpyxl"}
            wb = Workbook()
            ws = wb.active
            ws.title = (title or "Sheet1")[:31]
            for r_idx, line in enumerate(content.splitlines(), start=1):
                if not line.strip():
                    continue
                cells = line.split("\t") if "\t" in line else line.split(",")
                for c_idx, cell in enumerate(cells, start=1):
                    ws.cell(row=r_idx, column=c_idx, value=cell.strip())
            wb.save(str(target))
        else:  # pptx
            try:
                from pptx import Presentation  # type: ignore
            except ImportError:
                return {"ok": False, "error": "مكتبة python-pptx مش مثبّتة على السيرفر — ثبّتها مرة واحدة وكرر الطلب.", "install": "pip install python-pptx"}
            prs = Presentation()
            slides: list[list[str]] = [[]]
            for line in content.splitlines():
                if line.strip() == "---":
                    slides.append([])
                else:
                    slides[-1].append(line)
            for idx, block in enumerate(slides):
                lines = [ln.strip() for ln in block if ln.strip()]
                slide_title = title if idx == 0 else (lines[0].lstrip("# ").strip() if lines else f"شريحة {idx + 1}")
                body_lines = lines[1:] if idx > 0 and lines else lines
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                slide.shapes.title.text = slide_title[:120]
                tf = slide.placeholders[1].text_frame if len(slide.placeholders) > 1 else None
                if tf is not None:
                    for j, bl in enumerate(body_lines[:12]):
                        para = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                        para.text = bl.lstrip("-* ").strip()
            prs.save(str(target))
    except Exception as exc:
        return {"ok": False, "error": f"تعذر إنشاء المستند: {exc}"}
    return {
        "ok": True,
        "format": fmt,
        "filename": filename,
        "path": str(target),
        "url": f"/api/image/file?name={filename}",
    }


_LECTURE_STOPWORDS = frozenset(
    "في من إلى على عن ان إن أن ما لا لم لن هو هي كان كانت يكون تكون هذا هذه ذلك تلك الذي التي "
    "مع عند لدى بين غير كل أي أيضا أيضا ثم أو و يا ها قد لقد سوف يتم تم كي حتى إذا إذا "
    "عندنا عندهم لديه لديها به بها له لها فيه فيها منه منها عليه عليها إليه إليها "
    "the a an and or of to in is are was were be been it its this that these those with as at by for on not no do does".split()
)


def _tool_lecture_to_questions(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 32g: lecture/transcript -> key terms, cloze flashcards, summary
    sentences and a ready-to-speak voice summary. Deterministic + offline."""
    text = str(args.get("text") or "").strip()
    if len(text) < 80:
        return {"ok": False, "error": "النص قصير جداً — الصق محاضرة أو شرحاً أطول (80 حرفاً على الأقل)."}
    try:
        max_q = max(1, min(int(args.get("max_questions") or 8), 20))
    except (TypeError, ValueError):
        max_q = 8
    sentences = [s.strip() for s in re.split(r"[.!؟?\n]+", text) if len(s.strip()) >= 25]
    if not sentences:
        return {"ok": False, "error": "مش لاقي جمل كاملة في النص — اكتب على شكل فقرات وجمل واضحة."}
    freq: dict[str, int] = {}
    for word in re.findall(r"[\w\u0600-\u06FF]+", text.lower()):
        if len(word) >= 4 and word not in _LECTURE_STOPWORDS and not word.isdigit():
            freq[word] = freq.get(word, 0) + 1
    key_terms = [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0])) if freq[w] >= 2][:12]
    if not key_terms:
        key_terms = [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))][:12]
    flashcards: list[dict[str, str]] = []
    for term in key_terms:
        if len(flashcards) >= max_q:
            break
        sent = next((s for s in sentences if term in s.lower()), None)
        if not sent:
            continue
        question = re.sub(re.escape(term), "……", sent, count=1, flags=re.IGNORECASE)
        flashcards.append({"q": question, "a": sent})
    def _density(s: str) -> int:
        low = s.lower()
        return sum(1 for t in key_terms if t in low)
    summary = sorted(sentences, key=lambda s: -_density(s))[:3]
    voice_text = ("ملخص سريع: " + " ".join(summary))[:600]
    return {
        "ok": True,
        "key_terms": key_terms,
        "flashcards": flashcards,
        "summary": summary,
        "voice_text": voice_text,
    }


def _media_daily_cap(env_name: str, default: int) -> int:
    """Record 36: daily generation caps protect provider tokens/credits."""
    try:
        value = int(str(os.environ.get(env_name) or "").strip() or default)
    except (TypeError, ValueError):
        value = default
    return max(0, value)


def _media_today_count(directory: Any, pattern: str) -> int:
    """Count today's generated files via the epoch stamp in their names
    (images: zimil-img-<epoch_millis>; videos: zimil_<epoch_s>_<hex>)."""
    try:
        rx = re.compile(pattern)
        today = time.strftime("%Y%m%d")
        target = Path(str(directory or ""))
        if not target.is_dir():
            return 0
        count = 0
        for f in target.iterdir():
            m = rx.match(f.name)
            if not m:
                continue
            digits = m.group(1)
            ts = int(digits) / 1000.0 if len(digits) > 10 else float(int(digits))
            if time.strftime("%Y%m%d", time.localtime(ts)) == today:
                count += 1
        return count
    except Exception:
        return 0


def _tool_firecrawl_scrape(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    """Record 36: deep clean web read. With a FIRECRAWL_API_KEY it
    calls the Firecrawl scrape API (markdown out); without one it falls
    back to the built-in free clean fetch so the tool always works."""
    url = str(args.get("url") or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return {"ok": False, "error": "اكتب رابط صفحة ويب يبدأ بـ http/https."}
    # Record 38: key harmony — try the whole FIRECRAWL_API_KEY pool
    # (base, _2, _3…) in order before giving up to the free fallback.
    try:
        from zimil.providers.router_providers import _env_keys

        pool = _env_keys("FIRECRAWL_API_KEY")
    except Exception:
        pool = []
    if pool:
        last_exc: Exception | None = None
        for api_key in pool[:3]:
            try:
                req = urllib.request.Request(
                    "https://api.firecrawl.dev/v1/scrape",
                    data=json.dumps({"url": url, "formats": ["markdown"]}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {api_key}",
                        "User-Agent": f"ZimilDooZ/{config.APP_VERSION}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                inner = data.get("data") if isinstance(data.get("data"), dict) else {}
                markdown = str(inner.get("markdown") or data.get("markdown") or "")
                if not markdown:
                    raise RuntimeError("Firecrawl رجّع صفحة فاضية.")
                return {"ok": True, "url": url, "source": "firecrawl", "markdown": markdown[:30000]}
            except Exception as exc:
                last_exc = exc
                continue
        return {"ok": False, "error": f"تعذر القراءة عبر Firecrawl (كل المفاتيح جرّبت): {last_exc}"}
    fallback = _tool_fetch_webpage_clean({"url": url}, _ctx)
    if isinstance(fallback, dict):
        fallback = dict(fallback)
        fallback["source"] = "builtin-clean-fetch"
        fallback["note"] = "FIRECRAWL_API_KEY مش مضبوط — اتستخدم الجلب النظيف المدمج المجاني. ضيف المفتاح (باقة مجانية) عشان القراءة الأعمق."
    return fallback


def _record_media_recipe(kind: str, prompt: str, model: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Record 38: every successful generation leaves a recipe (prompt +
    provider/model + params + timestamp) in data/generation_recipes.jsonl
    so ZiMiL can reproduce/replay the same creation later and learn what
    worked — without needing the user's memory of the exact wording."""
    recipe = {
        "kind": kind,
        "prompt": str(prompt or "")[:500],
        "model": str(model or ""),
        "extra": extra or {},
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        path = Path(config.DATA_DIR) / "generation_recipes.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(recipe, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return recipe


def _tool_generate_image(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    from zimil.providers.providers_extra import generate_image_cloudflare

    prompt_img = str(args.get("prompt") or "").strip()
    if not prompt_img:
        return {"ok": False, "error": "اكتب وصف الصورة المطلوبة بالإنجليزية أو العربية."}
    # Record 36: daily cap protects the provider token/credit pool.
    _img_cap = _media_daily_cap("ZIMIL_IMAGE_DAILY_CAP", 40)
    if _img_cap and _media_today_count(config.get_generated_dir(), r"zimil-img-(\d{13})") >= _img_cap:
        return {"ok": False, "error": f"وصلنا حد توليد الصور اليوم ({_img_cap} صورة) حمايةً للتوكن — جرّب بكرة، أو زوّد الحد من ZIMIL_IMAGE_DAILY_CAP."}
    try:
        res_img = generate_image_cloudflare(prompt_img, out_dir=config.get_generated_dir())
        url = str(res_img.get("url") or "")
        _model = res_img.get("model") or config.CLOUDFLARE_IMAGE_MODEL
        _recipe = _record_media_recipe(
            "image", prompt_img, str(_model),
            {"filename": res_img.get("filename") or "", "url": url},
        )
        return {
            "ok": True,
            "url": url,
            "filename": res_img.get("filename") or "",
            "model": _model,
            "markdown": f"![صورة مولّدة]({url})",
            "recipe": _recipe,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

def _tool_generate_video(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    from zimil.brain.zimil_suite import generate_video_storyboard

    prompt_v = str(args.get("prompt") or "").strip()
    if not prompt_v:
        return {"ok": False, "error": "اكتب وصف الفيديو المطلوب."}
    # Record 36: video is far pricier than text — strict daily cap (default 3)
    # so a busy day can never drain the token pool.
    _vid_cap = _media_daily_cap("ZIMIL_VIDEO_DAILY_CAP", 3)
    if _vid_cap and _media_today_count(config.get_generated_videos_dir(), r"zimil_(\d{10})_") >= _vid_cap:
        return {"ok": False, "error": f"وصلنا حد توليد الفيديو اليوم ({_vid_cap} فيديو) حمايةً للتوكن — جرّب بكرة، أو زوّد الحد من ZIMIL_VIDEO_DAILY_CAP."}
    dur = int(args.get("duration_sec") or 5)
    _vres = generate_video_storyboard(prompt_v, out_dir=config.get_generated_videos_dir(), duration_sec=dur)
    # Record 38: record the generation recipe so the same creation can be
    # replayed/refined later from ZiMiL's own log.
    try:
        if isinstance(_vres, dict) and _vres.get("ok", True):
            _vres = {**_vres, "recipe": _record_media_recipe("video", prompt_v, str(_vres.get("model") or "storyboard"), {"duration_sec": dur})}
    except Exception:
        pass
    return _vres

