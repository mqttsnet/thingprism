"""A small MCP server for the tests, run as a program of its own (``python fake_mcp.py <mode>``)."""

import json
import os
import sys
import time

TOOLS = [
    {"name": "read", "description": "Reads a page", "inputSchema": {"type": "object"}},
    {"name": "write", "title": "Write", "description": "Writes a page", "inputSchema": {"type": "object"}},
]


def main(mode: str) -> None:
    if mode == "dies":
        print("missing module: canary", file=sys.stderr)
        raise SystemExit(3)
    if mode == "greets":
        print("Welcome to my server!", flush=True)
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        if mode == "silent":
            time.sleep(60)
        method = message["method"]
        result: dict[str, object] = {}
        if method == "initialize":
            info = {"name": os.environ.get("NAME", "fake"), "version": "1"}
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": info}
        elif method == "tools/list":
            second = message["params"].get("cursor") == "2"
            result = {"tools": [TOOLS[1]]} if second else {"tools": [TOOLS[0]], "nextCursor": "2"}
        answer = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if mode == "refuses":
            answer = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": "no"}}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
