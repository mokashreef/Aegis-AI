"""Local MCP server (v2.3.0): expose Aegis to MCP clients, for free.

A minimal Model Context Protocol server over stdio (JSON-RPC 2.0,
newline-delimited), with no extra dependency and no network listener:
an MCP client (editor/agent) launches ``python -m aegis_core.mcp_server``
and talks to it on stdin/stdout. Only read-only, local tools are
exposed; nothing here can open apps, delete files or change settings,
so connecting an MCP client never widens Aegis's safety surface.
"""

import json
import sys
from typing import Any, Dict, List

PROTOCOL_VERSION = "2024-11-05"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "aegis_version",
        "description": "Aegis AI version and platform.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "aegis_personas",
        "description": "List the assistant personas and the active one.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "aegis_visual_memory_search",
        "description": "Search opt-in visual-memory screen summaries (cleaned text only).",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
        },
    },
    {
        "name": "aegis_setups",
        "description": "List saved workspace setups/routines (names and steps).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name == "aegis_version":
        from aegis_core.config import settings

        return {"version": settings.app_version, "platform": sys.platform}
    if name == "aegis_personas":
        from aegis_core.automation.ayo_features import PERSONAS
        from aegis_core.memory.session_manager import session_manager

        return {
            "active": session_manager.get_all_preferences().get("persona", "assistant"),
            "personas": sorted(PERSONAS.keys()),
        }
    if name == "aegis_visual_memory_search":
        from aegis_core.automation.ayo_features import get_visual_memory_store
        from aegis_core.memory.session_manager import session_manager

        prefs = session_manager.get_all_preferences()
        if prefs.get("incognito_mode"):
            return {"entries": [], "note": "Incognito mode is on; visual memory is not read."}
        # An explicit off in Settings must hold for MCP clients too;
        # get_preference distinguishes stored False from never-set.
        try:
            stored = session_manager.get_preference(
                "visual_memory_enabled", None
            )
        except Exception:
            stored = prefs.get("visual_memory_enabled")
        if stored is False:
            return {"entries": [], "note": "Visual memory is turned off in Settings; it is not read."}
        entries = get_visual_memory_store().recall(str(arguments.get("query") or ""))
        return {"entries": entries}
    if name == "aegis_setups":
        from aegis_core.automation.routines import get_routine_store

        return {"setups": get_routine_store().list()}
    raise ValueError(f"Unknown tool: {name}")


def handle_request(request: Any) -> Dict[str, Any]:
    """One JSON-RPC request -> one response (notifications return {})."""
    if not isinstance(request, dict):
        # A JSON array/string/number line is not a request object.
        # Answer with Invalid Request instead of raising AttributeError
        # out of the stdio loop and killing the whole server.
        return {
            "jsonrpc": "2.0", "id": None,
            "error": {"code": -32600, "message": "Invalid Request: expected a JSON-RPC object"},
        }
    method = request.get("method", "")
    request_id = request.get("id")
    if "id" not in request:  # notification, e.g. notifications/initialized
        return {}
    # An explicit "id": null is still a request: treating it as a
    # notification swallowed it and left the client waiting forever.
    try:
        if method == "initialize":
            from aegis_core.config import settings

            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "aegis-ai", "version": settings.app_version},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = request.get("params") or {}
            if not isinstance(params, dict):
                return {
                    "jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32602, "message": "Invalid params: 'params' must be an object"},
                }
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return {
                    "jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32602, "message": "Invalid params: 'arguments' must be an object"},
                }
            payload = _call_tool(params.get("name", ""), arguments)
            result = {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "isError": False,
            }
        elif method == "ping":
            result = {}
        else:
            return {
                "jsonrpc": "2.0", "id": request_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
    except Exception as exc:
        return {
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32000, "message": str(exc)},
        }
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            # JSON-RPC 2.0: malformed input gets a -32700 Parse Error
            # with id null; silence would hang the client.
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        response = handle_request(request)
        if response:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
