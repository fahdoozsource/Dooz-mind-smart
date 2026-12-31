"""Tool registry with permission tiers and dynamic plugin loading."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from zimil.core import config

VALID_PERMISSIONS = ("read_only", "workspace_write", "shell_confirm")


@dataclass
class ToolContext:
    """Runtime context passed into every tool handler."""

    source: str = "web"  # "web", "cli", "agent"
    allow_write: bool = False
    memory_api: Any = None
    chats_api: Any = None
    status_fn: Callable[[], dict[str, Any]] | None = None
    chat_id: str | None = None
    session_repo: str = ""
    user_id: str = "owner"
    user_role: str = "owner"
    event_cb: Callable[[str, dict[str, Any]], None] | None = None
    assistant_name: str = ""  # batch 4: per-account display name (prompt persona)
    # Record 39: optional owner-notification hook (title, body, kind) so tools
    # like sandbox_credential_request can ping the owner directly.
    notify_fn: Callable[[str, str, str], Any] | None = None


@dataclass
class ToolDefinition:
    """Metadata and callable handler for a registered tool."""

    name: str
    description: str
    permission: str
    handler: Callable[[dict[str, Any], ToolContext], dict[str, Any]]
    parameters: dict[str, str] = field(default_factory=dict)
    origin: str = "builtin"  # "builtin" or "plugin:<filename>"
    enabled: bool = True
    # Record 39 audience toggle: "all" (every user) or "owner" (owner-only).
    # The owner flips this per tool; owner-only tools are blocked at execute()
    # for any non-owner actor regardless of chat wording.
    audience: str = "all"

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "permission": self.permission,
            "parameters": self.parameters,
            "origin": self.origin,
            "enabled": self.enabled,
            "audience": self.audience,
        }


class ToolRegistry:
    """Manages built-in and plugin tools with strict permission checks."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self.plugin_errors: list[str] = []

    def register(self, tool: ToolDefinition) -> None:
        if tool.permission not in VALID_PERMISSIONS:
            raise ValueError(f"Unsupported permission tier: {tool.permission}")
        if not tool.name or not tool.name.replace("_", "").isalnum():
            raise ValueError(f"Invalid tool name: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_tools(self) -> list[dict[str, Any]]:
        return [t.to_public_dict() for t in self._tools.values()]

    def set_enabled(self, name: str, enabled: bool) -> bool:
        tool = self._tools.get(name)
        if not tool:
            return False
        tool.enabled = bool(enabled)
        return True

    def apply_overrides(self, disabled_names: list[str] | None) -> None:
        disabled = set(disabled_names or [])
        for name, tool in self._tools.items():
            tool.enabled = name not in disabled

    def execute(
        self,
        name: str,
        args: dict[str, Any] | None,
        ctx: ToolContext | None = None,
    ) -> dict[str, Any]:
        context = ctx or ToolContext()
        tool = self._tools.get(name)
        if not tool:
            return {"ok": False, "tool": name, "error": f"الأداة غير موجودة: {name}"}
        if not tool.enabled:
            return {"ok": False, "tool": name, "error": f"الأداة معطّلة حالياً: {name}"}
        if tool.permission == "shell_confirm" and context.source != "cli":
            return {
                "ok": False,
                "tool": name,
                "error": "هذه الأداة محصورة في سطر الأوامر (CLI) وتتطلب تأكيداً يدوياً.",
            }
        if tool.permission == "shell_confirm" and not context.allow_write:
            return {
                "ok": False,
                "tool": name,
                "error": "هذه الأداة تتطلب صلاحية كتابة صريحة بالإضافة إلى التأكيد اليدوي.",
            }
        if tool.permission == "workspace_write" and not context.allow_write:
            return {
                "ok": False,
                "tool": name,
                "error": "هذه الأداة تتطلب صلاحية كتابة صريحة.",
            }
        # Record 39 audience gate: owner-only tools never run for guest/user actors.
        if getattr(tool, "audience", "all") == "owner" and str(getattr(context, "user_role", "") or "") != "owner":
            return {
                "ok": False,
                "tool": name,
                "error": "هذه الأداة للمالك فقط (مقفولة باختيار الجمهور).",
            }
        # Record 39 privacy firewall: secret-bearing arguments never reach
        # a handler (they would echo back through the model planning the
        # call). Sandbox credentials travel via the owner endpoint instead.
        if name != "sandbox_verify":
            try:
                from zimil.core.privacy_firewall import args_contain_secret, record_findings

                if args_contain_secret(args or {}):
                    record_findings({"tool_arg_secret": 1}, context=f"tool:{name}")
                    return {
                        "ok": False,
                        "tool": name,
                        "error": "تم حجب التنفيذ: المعاملات تحتوي على سر ظاهر. الأسرار لا تمر من الشات أبداً — استخدم قناة الأسرار الخاصة بالمالك.",
                    }
            except Exception:
                pass
        try:
            result = tool.handler(args or {}, context)
            if not isinstance(result, dict):
                return {"ok": True, "tool": name, "result": result}
            result.setdefault("ok", True)
            result.setdefault("tool", name)
            # Record 39: tool results headed back to a model pass the
            # privacy firewall too (e.g. a file read that surfaces secrets
            # or owner data must not echo them to any provider).
            if getattr(context, "source", "web") != "test":
                try:
                    from zimil.core.privacy_firewall import scrub_deep

                    result, _found = scrub_deep(result, context=f"tool-result:{name}")
                except Exception:
                    pass
            return result
        except Exception as exc:
            return {"ok": False, "tool": name, "error": str(exc)}

    def prompt_catalog(self) -> str:
        """Compact summary of enabled read-only tools for LLM tool-calling prompts."""
        lines = []
        for tool in self._tools.values():
            if not tool.enabled or tool.permission != "read_only":
                continue
            params = ", ".join(f"{k}: {v}" for k, v in tool.parameters.items()) or "بدون معاملات"
            lines.append(f"- {tool.name} ({params}): {tool.description}")
        if not lines:
            return ""
        return (
            "الأدوات المتاحة للقراءة فقط (لا تستخدمها إلا عند الحاجة الفعلية):\n"
            + "\n".join(lines)
            + '\nلاستدعاء أداة، أرجع سطراً واحداً فقط بالصيغة:\n'
            + '<<TOOL>>{"name":"اسم_الأداة","args":{}}<</TOOL>>'
        )

    def load_plugins(self, plugins_dir: Path | None = None) -> int:
        """Load external tool plugins from tools/plugins/*.py."""
        folder = plugins_dir or config.PLUGINS_DIR
        if not folder.exists():
            return 0
        loaded = 0
        for path in sorted(folder.glob("*.py")):
            if path.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"dooz_plugin_{path.stem}", path)
                if not spec or not spec.loader:
                    raise RuntimeError("Unable to create module spec")
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                manifest = getattr(module, "TOOL_MANIFEST", None)
                handler = getattr(module, "handler", None)
                if not isinstance(manifest, dict) or not callable(handler):
                    raise RuntimeError("Plugin must define TOOL_MANIFEST dict and handler(args, ctx)")
                tool = ToolDefinition(
                    name=str(manifest["name"]),
                    description=str(manifest.get("description") or "إضافة خارجية"),
                    permission=str(manifest.get("permission") or "read_only"),
                    parameters=dict(manifest.get("parameters") or {}),
                    handler=handler,
                    origin=f"plugin:{path.name}",
                    enabled=bool(manifest.get("enabled_default", True)),
                )
                self.register(tool)
                loaded += 1
            except Exception as exc:
                self.plugin_errors.append(f"{path.name}: {exc}")
        return loaded


def build_default_registry(disabled_names: list[str] | None = None) -> ToolRegistry:
    """Create a registry populated with safe built-in tools plus discovered plugins."""
    from tools.builtin import register_builtin_tools

    registry = ToolRegistry()
    register_builtin_tools(registry)
    registry.load_plugins()
    if disabled_names:
        registry.apply_overrides(disabled_names)
    return registry
