"""Talks to the MCP server as a real client would: a subprocess over stdio, JSON-RPC lines."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _session(messages):
    p = subprocess.run([sys.executable, "-m", "shadowops.mcp_server", "--seed", "1"], cwd=ROOT,
                       input="\n".join(json.dumps(m) for m in messages) + "\n", capture_output=True, text=True, timeout=60)
    return [json.loads(line) for line in p.stdout.splitlines()]


def test_mcp_handshake_tools_and_prompts():
    out = _session([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_campaign", "arguments": {"campaign_id": "CMP00", "day": 4}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "query_sql", "arguments": {"sql": "DROP TABLE campaigns"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "prompts/get", "params": {"name": "billing-check"}},
        {"jsonrpc": "2.0", "id": 6, "method": "nope"},
    ])
    by = {m["id"]: m for m in out}
    assert len(out) == 6                                             # the notification gets no reply
    assert by[1]["result"]["serverInfo"]["name"] == "shadowops"
    assert {t["name"] for t in by[2]["result"]["tools"]} >= {"billing_reports", "query_sql", "get_campaign"}
    assert all("inputSchema" in t for t in by[2]["result"]["tools"])
    assert json.loads(by[3]["result"]["content"][0]["text"])["campaign_id"] == "CMP00"
    assert by[4]["result"]["isError"] and "read-only" in by[4]["result"]["content"][0]["text"]
    assert "Billing check" in by[5]["result"]["messages"][0]["content"]["text"]
    assert by[6]["error"]["code"] == -32601
