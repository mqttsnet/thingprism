"""A fake ``grok`` (Grok Build): ``login --device-auth``, ``version`` and the conversation."""

import json
import os
import sys
import time
from pathlib import Path

from common import SECRET, load, record, settings, stay, write_json


def home() -> Path:
    path = Path(os.environ.get("GROK_HOME") or Path(os.environ["HOME"]) / ".grok")
    path.mkdir(parents=True, exist_ok=True)
    return path


def login() -> None:
    page = "https://auth.x.ai/device"
    print("Help: https://docs.grok.com/build", flush=True)
    if settings().get("code_in_link"):
        print(f"Open {page}?user_code=K7QD-M2XP to sign in", flush=True)
    else:
        print(f"Visit: \x1b[4m{page}\x1b[0m\nEnter the code: K7QD-M2XP", flush=True)
    while not settings().get("consent"):
        if settings().get("declined"):
            print("Error: access_denied", file=sys.stderr)
            sys.exit(1)
        time.sleep(0.03)
    write_json(home() / "auth.json", {"access_token": SECRET})


def agent_stdio() -> None:
    record("grok", mode="agent_stdio")
    how = settings()
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        msg = json.loads(raw)
        req_id = msg.get("id")
        method = msg.get("method")
        if method == "initialize":
            reply = {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "1"}}
            print(json.dumps(reply), flush=True)
        elif method == "_x.ai/billing":
            if how.get("grok_billing_error"):
                reply = {"jsonrpc": "2.0", "id": req_id, "error": how["grok_billing_error"]}
            else:
                reply = {"jsonrpc": "2.0", "id": req_id, "result": how.get("grok_billing", {})}
            print(json.dumps(reply), flush=True)
            return


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["version"]:
        print("grok 0.9.4")
    elif args == ["login", "--device-auth"]:
        login()
    elif args[:1] == ["login"]:
        sys.exit("a test let Grok open the browser by itself")
    elif args[:2] == ["agent", "stdio"]:
        agent_stdio()
    elif args[:2] == ["usage", "--json"]:
        record("grok", mode="usage_json")
        print(json.dumps(settings().get("grok_usage_json", {})))
    else:
        load()
        record("grok", mode="interactive", key=os.environ.get("XAI_API_KEY"))
        stay(lambda: None)


main()
