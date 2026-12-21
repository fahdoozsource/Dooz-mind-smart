"""Built-in safe tools for Dooz Mind Smart."""

from __future__ import annotations

import ast
import math
import operator
import subprocess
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


def _resolve_sandbox_path(rel_path: str) -> Path:
    base = config.BASE_DIR.resolve()
    raw = (rel_path or ".").strip().lstrip("/")
    target = (base / raw).resolve()
    try:
        rel = target.relative_to(base)
    except ValueError as exc:
        raise PermissionError("المسار خارج حدود مجلد المشروع.") from exc
    for part in rel.parts:
        if part in _SENSITIVE_PARTS or part.startswith(".env"):
            raise PermissionError("غير مسموح بالوصول إلى هذا الملف أو المجلد الحساس.")
    if target.suffix.lower() in _SENSITIVE_SUFFIXES:
        raise PermissionError("غير مسموح بقراءة ملفات المفاتيح أو قواعد البيانات مباشرة.")
    if "service_account" in target.name.lower() or "credentials" in target.name.lower():
        raise PermissionError("غير مسموح بقراءة ملفات الاعتماد.")
    return target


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
        if item.name in _SENSITIVE_PARTS or item.name.startswith(".env"):
            continue
        if item.suffix.lower() in _SENSITIVE_SUFFIXES:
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
            description="قراءة حالة مستودع Git الحالية (الفرع، آخر التزام، والتغييرات غير المحفوظة).",
            permission="read_only",
            parameters={},
            handler=_tool_github_status,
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
