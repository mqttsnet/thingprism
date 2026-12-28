"""A small MCP server for the tests, run as a program of its own (``python fake_mcp.py <mode>``)."""

import json
import os
import sys
import time

TOOLS = [
    {
        "name": "read",
        "description": "Reads a page",
        "inputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": True},
    },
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
        elif method == "tools/call":
            asked = message["params"]
            if asked["arguments"].get("page") == "none":
                error = {"code": -32050, "message": "There is no such page"}
                print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "error": error}), flush=True)
                continue
            if asked["arguments"].get("page") == "flood":
                sys.stdout.write("x" * 5_000_000)
                sys.stdout.flush()
                continue
            if asked["arguments"].get("page") == "crash":
                raise SystemExit(4)
            said = f"{asked['name']} {asked['arguments'].get('page')} pid={os.getpid()}"
            if asked["arguments"].get("page") == "key":
                said = os.environ.get("KEY", "")
            result = {"content": [{"type": "text", "text": said}]}
        answer = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if mode == "refuses":
            answer = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": "no"}}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
