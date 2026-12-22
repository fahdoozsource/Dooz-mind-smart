"""Built-in safe tools for Dooz Mind Smart (local sandbox + read-only GitHub API)."""

from __future__ import annotations

import ast
import base64
import json
import math
import operator
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import config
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
        "User-Agent": "DoozMindSmart/1.5",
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
            "branch": branch,
            "status": status,
            "last_commit": last_commit,
            "dirty": len(status.splitlines()) > 1,
        }
    except Exception as exc:
        return {"ok": False, "error": f"تعذر قراءة حالة Git: {exc}"}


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


def _tool_memory_search(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    limit = max(1, min(15, int(args.get("limit") or 5)))
    if ctx.memory_api is None:
        return {"ok": False, "error": "واجهة الذاكرة غير متصلة."}
    items = ctx.memory_api.search_lessons(query=query, limit=limit)
    return {"ok": True, "query": query, "count": len(items), "items": items}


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
            name="memory_search",
            description="البحث في الذاكرة طويلة المدى عن الدروس والقرارات السابقة المرتبطة بالمهمة.",
            permission="read_only",
            parameters={"query": "كلمات البحث", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_memory_search,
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
            name="sessions_search",
            description="البحث في الجلسات/الصفحات الأخرى المحفوظة (للقراءة فقط ومع احترام خصوصية المستخدم) لتذكر سياق أو مستودع ذُكر في جلسة ثانية.",
            permission="read_only",
            parameters={"query": "كلمات البحث (فارغ لعرض أحدث الجلسات)", "limit": "عدد النتائج (اختياري)"},
            handler=_tool_sessions_search,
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
