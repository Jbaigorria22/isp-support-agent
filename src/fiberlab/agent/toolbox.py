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
    """Normalize a tool result to a dict, whichever path produced it.

    Two shapes reach here. The LangChain wrapper yields text, a list of content
    blocks, or a (content, artifact) tuple. The raw MCP session (call_untraced)
    yields a CallToolResult object whose blocks live in .content.
    """
    if hasattr(result, "content"):  # CallToolResult, straight from the session
        result = result.content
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
    def __init__(self, tools, session=None):
        self.tools = {t.name: t for t in tools}
        self.session = session      # raw MCP session, for calls that must not be traced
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

    async def call_untraced(self, name: str, **args) -> dict:
        """Call a tool whose ARGUMENTS are secret, bypassing the LangChain wrapper.

        The normal path goes through a LangChain tool, and LangChain reports its
        inputs to LangSmith - so a new WiFi password would be stored in plain
        text on someone else's servers. Masking it there means trusting a
        tracing config to hold; going around the wrapper means there is nothing
        to mask, because LangChain never sees the call.

        The cost is deliberate: this call does not appear in the LangSmith
        trace. The metrics below still record that it happened and how long it
        took, so the operation stays observable - only its arguments are gone.
        """
        if self.session is None:                      # tests may build a Toolbox without a session
            return await self.call(name, **args)

        self.calls.append(name)
        start = time.perf_counter()
        status = "error"
        try:
            result = _parse(await self.session.call_tool(name, args))
            status = "ok"
            return result
        finally:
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
            yield cls(await load_mcp_tools(session), session=session)