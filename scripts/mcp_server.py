#!/usr/bin/env python3
"""ZiMiL MCP Server (stdio JSON-RPC 2.0, zero external deps).

Allows VS Code / Cursor / desktop MCP clients to safely query Zimil's verified
memory, playbooks, and Hub packs — strictly read-first with zero .env access.
Run via: dooz mcp
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zimil.core import config as config  # noqa: E402
from zimil.brain.goal_hub import create_goal_plan, list_hub_packs  # noqa: E402
from zimil.ops.phone_actions import list_notes  # noqa: E402
from zimil.memory.router_memory import MemoryStore  # noqa: E402
from zimil.brain.zimil_suite import list_playbooks  # noqa: E402

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "zimil_search_memory",
        "description": "Search Zimil's verified general engineering/domain memory (read-only, zero secrets).",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "zimil_list_hub_packs",
        "description": "List Zimil Hub curated Brain Packs with حارس+غربال safety status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "zimil_list_playbooks",
        "description": "List saved Zimil playbooks (read-only).",
        "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}}},
    },
    {
        "name": "zimil_list_notes",
        "description": "Read local Zimil notes (requires DOOZ_MCP_ALLOW_NOTES=1).",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
    },
    {
        "name": "zimil_create_goal",
        "description": "Create a multi-step Goal Plan across Zimil's 13 agents (sensitive steps still require owner approval).",
        "inputSchema": {
            "type": "object",
            "properties": {"goal": {"type": "string"}},
            "required": ["goal"],
        },
    },
]


def handle_rpc(msg: dict[str, Any], db_path: Path | None = None) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    target_db = db_path or config.DB_PATH

    if msg_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "zimil-mcp", "version": config.APP_VERSION},
                "capabilities": {"tools": {}},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        try:
            if name == "zimil_search_memory":
                mem = MemoryStore(target_db)
                hits = mem.search_lessons(str(args.get("query") or ""), limit=int(args.get("limit") or 5))
                payload: Any = {"items": hits}
            elif name == "zimil_list_hub_packs":
                payload = {"items": list_hub_packs(target_db)}
            elif name == "zimil_list_playbooks":
                payload = {"items": list_playbooks(target_db, limit=int(args.get("limit") or 20))}
            elif name == "zimil_list_notes":
                if os.environ.get("DOOZ_MCP_ALLOW_NOTES") != "1":
                    raise PermissionError("Set DOOZ_MCP_ALLOW_NOTES=1 to allow MCP read access to personal notes.")
                payload = {"items": list_notes(target_db, query=str(args.get("query") or ""))}
            elif name == "zimil_create_goal":
                payload = {"item": create_goal_plan(target_db, str(args.get("goal") or ""), owner_id="mcp")}
            else:
                return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
            }

    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> int:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            resp = handle_rpc(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
