"""Connects the agent to the FiberLab MCP server (MCP client side).

The graph calls tools through here, over the real MCP protocol (stdio).
Every call is measured: see metrics.py and ADR-0003.
"""

import json
import os
import sys
import time
from contextlib import asynccontextmanager

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from fiberlab import metrics


def _parse(result) -> dict:
    """MCP tool results arrive as text or content blocks; normalize to a dict."""
    if isinstance(result, tuple):  # (content, artifact)
        result = result[0]
    if isinstance(result, list):
        result = "".join(b.get("text", "") if isinstance(b, dict) else getattr(b, "text", str(b)) for b in result)
    if isinstance(result, str):
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return {"ok": False, "error": result}
    return result


class Toolbox:
    def __init__(self, tools):
        self.tools = {t.name: t for t in tools}
        self.calls: list[str] = []  # audit trail of tool names, in order

    async def call(self, name: str, **args) -> dict:
        self.calls.append(name)
        start = time.perf_counter()
        status = "error"
        try:
            result = _parse(await self.tools[name].ainvoke(args))
            status = "ok"
            return result
        finally:
            # finally runs even when the try block returns or raises:
            # a measurement is never lost.
            metrics.tool_duration.labels(tool=name).observe(time.perf_counter() - start)
            metrics.tool_calls.labels(tool=name, status=status).inc()

    @classmethod
    @asynccontextmanager
    async def open(cls):
        """Start the MCP server as a subprocess and keep one session open."""
        client = MultiServerMCPClient({
            "fiberlab": {
                "transport": "stdio",
                "command": sys.executable,
                "args": ["-m", "fiberlab.mcp_server"],
                "env": dict(os.environ),
            }
        })
        async with client.session("fiberlab") as session:
            yield cls(await load_mcp_tools(session))