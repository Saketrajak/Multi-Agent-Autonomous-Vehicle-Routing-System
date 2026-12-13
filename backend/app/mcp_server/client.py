"""MCP Tool Dispatcher Client: invokes FastMCP tools with schema guardrails & audit logging."""

import json
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from app.mcp_server.server import mcp
from app.security.guardrails import validate_tool_arguments


@dataclass
class MCPCallRecord:
    tool_name: str
    arguments: dict[str, Any]
    latency_ms: float
    status: str
    timestamp: str
    result_preview: str


class MCPClientDispatcher:
    """Dispatches tool calls through FastMCP's tool registry and records inspectable traces."""

    def __init__(self, maxlen: int = 80) -> None:
        self.history: deque[MCPCallRecord] = deque(maxlen=maxlen)

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        ok, msg = validate_tool_arguments(tool_name, args)
        if not ok:
            self.history.append(
                MCPCallRecord(tool_name, args, 0.0, f"BLOCKED: {msg}", datetime.now(timezone.utc).isoformat(), "")
            )
            return {"error": msg}

        t0 = time.perf_counter()
        try:
            raw = await mcp.call_tool(tool_name, args)
            # FastMCP call_tool returns a list of TextContent or a tuple (content, structured)
            parsed: Any = {}
            if isinstance(raw, tuple) and len(raw) >= 2 and isinstance(raw[1], dict):
                parsed = raw[1]
            elif isinstance(raw, list) and raw:
                text = getattr(raw[0], "text", "")
                parsed = json.loads(text) if text else {}
            elif isinstance(raw, dict):
                parsed = raw

            dur = round((time.perf_counter() - t0) * 1000.0, 2)
            preview = json.dumps(parsed, default=str)[:140]
            self.history.append(
                MCPCallRecord(tool_name, args, dur, "OK", datetime.now(timezone.utc).isoformat(), preview)
            )
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except Exception as exc:
            dur = round((time.perf_counter() - t0) * 1000.0, 2)
            self.history.append(
                MCPCallRecord(tool_name, args, dur, f"ERROR: {exc}", datetime.now(timezone.utc).isoformat(), "")
            )
            return {"error": str(exc)}

    def recent_calls(self, limit: int = 15) -> list[dict[str, Any]]:
        return [asdict(r) for r in list(self.history)[-limit:]][::-1]


_mcp_dispatcher = MCPClientDispatcher()


def get_mcp_dispatcher() -> MCPClientDispatcher:
    return _mcp_dispatcher
