"""Model Context Protocol server (stdio, JSON-RPC 2.0) exposing the ad-ops warehouse.

    python -m shadowops.mcp_server --seed 0

Any MCP client (Claude Desktop, Claude Code, an Agent SDK app, the MCP Inspector) can then
list and call the same read-only tools the agents use, and fetch each SKILL.md as a prompt.
No SDK dependency: the protocol subset needed here is small and implemented directly.

Claude Desktop config example:
    {"mcpServers": {"shadowops": {"command": "python", "args": ["-m", "shadowops.mcp_server"],
                                  "cwd": "/path/to/ShadowOps"}}}
"""
from __future__ import annotations

import argparse
import json
import sys

from .sim.exchange import build_world
from .skills.loader import load_skills
from .tools.registry import ToolRegistry

PROTOCOL = "2024-11-05"


class MCPServer:
    def __init__(self, seed: int = 0):
        self.registry = ToolRegistry(build_world(seed).db)
        self.skills = {s.name: s for s in load_skills().values()}

    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:                      # notification (e.g. notifications/initialized)
            return None
        try:
            result = self._dispatch(method, params)
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except KeyError as e:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown: {e}"}}
        except NotImplementedError:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}

    def _dispatch(self, method, params):
        if method == "initialize":
            return {"protocolVersion": PROTOCOL, "serverInfo": {"name": "shadowops", "version": "1.0"},
                    "capabilities": {"tools": {}, "prompts": {}}}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"]}
                              for t in self.registry.schemas()]}
        if method == "tools/call":
            name, args = params["name"], params.get("arguments") or {}
            if name not in self.registry.tools:
                raise KeyError(name)
            try:
                _, res = self.registry.session().call(name, **args)
                return {"content": [{"type": "text", "text": json.dumps(res, default=str)}], "isError": False}
            except (ValueError, PermissionError, TypeError) as e:     # bad args / write attempt: tool error, not protocol error
                return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        if method == "prompts/list":
            return {"prompts": [{"name": s.name, "description": s.description} for s in self.skills.values()]}
        if method == "prompts/get":
            s = self.skills[params["name"]]
            return {"description": s.description,
                    "messages": [{"role": "user", "content": {"type": "text", "text": s.body}}]}
        raise NotImplementedError(method)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    server = MCPServer(ap.parse_args().seed)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            out = server.handle(msg)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
