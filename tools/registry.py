"""Tool registry with permission tiers and dynamic plugin loading."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import types
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from zimil.core import config

VALID_PERMISSIONS = ("read_only", "workspace_write", "shell_confirm")
VALID_AUDIENCES = ("all", "owner")


@dataclass
class ToolContext:
    """Runtime context passed into every tool handler."""

    source: str = "web"
    allow_write: bool = False
    memory_api: Any = None
    chats_api: Any = None
    status_fn: Callable[[], dict[str, Any]] | None = None
    chat_id: str | None = None
    session_repo: str = ""
    user_id: str = ""
    user_role: str = "user"
    event_cb: Callable[[str, dict[str, Any]], None] | None = None
    assistant_name: str = ""
    notify_fn: Callable[[str, str, str], Any] | None = None


@dataclass
class ToolDefinition:
    """Metadata and callable handler for a registered tool."""

    name: str
    description: str
    permission: str
    handler: Callable[[dict[str, Any], ToolContext], dict[str, Any]]
    parameters: dict[str, str] = field(default_factory=dict)
    origin: str = "builtin"
    enabled: bool = True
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
        if tool.audience not in VALID_AUDIENCES:
            raise ValueError(f"Unsupported tool audience: {tool.audience}")
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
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
        """Apply persisted disables without re-enabling manifest-disabled tools."""
        for name in set(disabled_names or []):
            tool = self._tools.get(name)
            if tool is not None:
                tool.enabled = False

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
        if tool.permission == "workspace_write":
            if context.user_role != "owner":
                return {
                    "ok": False,
                    "tool": name,
                    "error": "أدوات تعديل مساحة المشروع متاحة للمالك فقط.",
                }
            if not context.allow_write:
                return {
                    "ok": False,
                    "tool": name,
                    "error": "هذه الأداة تحتاج موافقة كتابة صريحة من المالك.",
                }
        if getattr(tool, "audience", "all") == "owner" and str(getattr(context, "user_role", "") or "") != "owner":
            return {
                "ok": False,
                "tool": name,
                "error": "هذه الأداة للمالك فقط (مقفولة باختيار الجمهور).",
            }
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
            except Exception as exc:
                logging.getLogger(__name__).error(
                    "Tool %s blocked because argument privacy inspection failed (%s)",
                    name,
                    type(exc).__name__,
                )
                return {
                    "ok": False,
                    "tool": name,
                    "error": "تم إيقاف التنفيذ بأمان لأن فحص خصوصية معاملات الأداة تعذّر. أعد المحاولة بعد إصلاح خدمة الحماية.",
                }
        try:
            raw_result = tool.handler(args or {}, context)
            result = raw_result if isinstance(raw_result, dict) else {"result": raw_result}
            result.setdefault("ok", True)
            result.setdefault("tool", name)
            if getattr(context, "source", "web") != "test":
                try:
                    from zimil.core.privacy_firewall import scrub_deep

                    result, _found = scrub_deep(result, context=f"tool-result:{name}")
                except Exception as exc:
                    logging.getLogger(__name__).error(
                        "Tool %s result withheld because privacy scrubbing failed (%s)",
                        name,
                        type(exc).__name__,
                    )
                    return {
                        "ok": False,
                        "tool": name,
                        "error": "تم حجب نتيجة الأداة لأن تنقية الخصوصية تعذّرت. لم يتم إرجاع أي بيانات غير منقّاة.",
                    }
            return result
        except Exception as exc:
            logging.getLogger(__name__).error(
                "Tool %s handler failed (%s)", name, type(exc).__name__
            )
            safe_error = "تعذّر تنفيذ الأداة بسبب خطأ داخلي."
            try:
                from zimil.core.privacy_firewall import scrub_outbound

                safe_error, _found = scrub_outbound(str(exc))
            except Exception as scrub_exc:
                logging.getLogger(__name__).error(
                    "Tool %s error details withheld because privacy scrubbing failed (%s)",
                    name,
                    type(scrub_exc).__name__,
                )
                safe_error = "تعذّر تنفيذ الأداة، وتم حجب تفاصيل الخطأ لأن فحص الخصوصية غير متاح."
            return {"ok": False, "tool": name, "error": safe_error}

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
        """Load only exact owner-approved plugin bytes from tools/plugins/*.py.

        Importing a plugin executes Python code, so loading is disabled by
        default and requires both explicit opt-in and a SHA256 allowlist.
        """
        if os.environ.get("DOOZ_ENABLE_PLUGINS", "").strip() != "1":
            return 0
        trusted_raw = os.environ.get("DOOZ_PLUGIN_TRUSTED_SHA256", "").strip()
        try:
            trusted_hashes = json.loads(trusted_raw) if trusted_raw else {}
        except json.JSONDecodeError:
            self.plugin_errors.append("Plugin loading blocked: trusted SHA256 map is invalid JSON.")
            return 0
        if not isinstance(trusted_hashes, dict) or not trusted_hashes:
            self.plugin_errors.append("Plugin loading blocked: no owner-approved plugin SHA256 hashes are configured.")
            return 0
        folder = plugins_dir or config.PLUGINS_DIR
        if not folder.exists():
            return 0
        loaded = 0
        for path in sorted(folder.glob("*.py")):
            if path.name.startswith("_"):
                continue
            try:
                if path.is_symlink() or not path.is_file():
                    self.plugin_errors.append(f"{path.name}: blocked; plugin must be a regular file.")
                    continue
                expected_hash = trusted_hashes.get(path.name)
                if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash):
                    self.plugin_errors.append(f"{path.name}: blocked; no valid owner-approved SHA256 hash.")
                    continue
                plugin_source = path.read_bytes()
                actual_hash = hashlib.sha256(plugin_source).hexdigest()
                if not hmac.compare_digest(actual_hash, expected_hash.lower()):
                    self.plugin_errors.append(f"{path.name}: blocked; SHA256 does not match the owner-approved value.")
                    continue
                # Execute the same in-memory bytes that were hashed, avoiding a
                # path re-open between verification and execution (TOCTOU).
                module = types.ModuleType(f"dooz_plugin_{path.stem}")
                module.__file__ = str(path)
                exec(compile(plugin_source, str(path), "exec"), module.__dict__)
                manifest = getattr(module, "TOOL_MANIFEST", None)
                handler = getattr(module, "handler", None)
                if not isinstance(manifest, dict) or not callable(handler):
                    raise RuntimeError("Plugin must define TOOL_MANIFEST dict and handler(args, ctx)")
                plugin_name = manifest.get("name")
                enabled_default = manifest.get("enabled_default", True)
                parameters = manifest.get("parameters") or {}
                audience = manifest.get("audience") or "owner"
                if not isinstance(plugin_name, str) or not plugin_name.strip():
                    raise ValueError("Plugin name must be a non-empty string")
                if not isinstance(enabled_default, bool):
                    raise ValueError("Plugin enabled_default must be a boolean")
                if not isinstance(parameters, dict):
                    raise ValueError("Plugin parameters must be a dictionary")
                if not isinstance(audience, str) or audience not in VALID_AUDIENCES:
                    raise ValueError("Plugin audience must be 'owner' or 'all'")
                tool = ToolDefinition(
                    name=plugin_name.strip(),
                    description=str(manifest.get("description") or "إضافة خارجية"),
                    permission=str(manifest.get("permission") or "read_only"),
                    parameters=dict(parameters),
                    handler=handler,
                    origin=f"plugin:{path.name}",
                    enabled=enabled_default,
                    audience=audience,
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
