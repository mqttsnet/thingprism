"""A fake ``kimi`` (Kimi Code): command line, ``login`` and its local server (``web --json``)."""

import http.server
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from common import SECRET, load, record, settings, stay, write_json

KEY = "key-of-this-run"
CREDENTIALS = "managed:kimi-code.json"


def home() -> Path:
    path = Path(os.environ.get("KIMI_CODE_HOME") or Path(os.environ["HOME"]) / ".kimi-code")
    path.mkdir(parents=True, exist_ok=True)
    return path


def login() -> None:
    how = settings()
    page = "https://www.kimi.com/code/authorize_device"
    if how.get("code_in_link"):
        print(f"Open {page}?user_code=K7QD-M2XP to sign in", file=sys.stderr, flush=True)
    else:
        print(f"Visit: \x1b[4m{page}\x1b[0m\nEnter the code: K7QD-M2XP", file=sys.stderr, flush=True)
    while not settings().get("consent"):
        if settings().get("declined"):
            print("Login failed: access_denied", file=sys.stderr)
            sys.exit(1)
        time.sleep(0.03)
    (home() / "credentials").mkdir(mode=0o700, exist_ok=True)
    write_json(home() / "credentials" / CREDENTIALS, {"access_token": SECRET})
    print("Logged in", file=sys.stderr)


def web() -> None:
    how = settings()
    if how.get("old"):
        print("error: unknown option '--json'", file=sys.stderr)
        sys.exit(1)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                return self.answer(401, {})
            if self.path != "/api/v1/oauth/usage" or how.get("no_usage"):
                return self.answer(404, {"code": 404})
            if how.get("silent"):
                time.sleep(600)
            signed_in = (home() / "credentials" / CREDENTIALS).exists()
            shown = how.get("limits") or {
                "usages": {
                    "limit5h": {"usedRatio": 0.22, "resetAt": "2030-01-01T10:00:00Z"},
                    "limit7d": {"usedRatio": 0.4, "resetAt": "2030-01-05T10:00:00Z"},
                    "monthTotal": {"usedRatio": 0.5, "resetAt": "2030-02-01T00:00:00Z"},
                    "monthCode": {"usedRatio": 0.9, "resetAt": "2030-02-02T00:00:00Z"},
                },
                "extraUsage": None,
            }
            data = {"kind": "ok", "quota": shown} if signed_in else {"kind": "error", "status": 401}
            self.answer(200, {"code": 0, "data": data})

        def answer(self, status: int, value: Any) -> None:
            raw = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("[info] listening", file=sys.stderr, flush=True)
    origin = how.get("origin") or f"http://127.0.0.1:{server.server_address[1]}"
    ready = {"origin": origin, "ws_url": "ws://x", "token": KEY, "kimi_agent_protocol_version": 1}
    print(json.dumps(ready), flush=True)
    stay(server.server_close)


def interactive(args: list[str]) -> None:
    load()
    resumed = args[args.index("--session") + 1] if "--session" in args else None
    sessions = home() / "sessions"
    if resumed and not list(sessions.glob(f"*/{resumed}")):
        print(f"Session {resumed} not found", file=sys.stderr)
        sys.exit(1)
    number = resumed or str(uuid.uuid4())
    folder = next(iter(sessions.glob(f"*/{number}")), sessions / "wd_code_0123456789ab" / number)
    (folder / "agents" / "main").mkdir(parents=True, exist_ok=True)
    if not resumed:
        write_json(folder / "state.json", {"title": "", "lastPrompt": "fix the  totals"})
        line = {"sessionId": number, "sessionDir": str(folder), "workDir": os.getcwd()}
        with (home() / "session_index.jsonl").open("a") as out:
            out.write(json.dumps(line) + "\n")
    wire = (folder / "agents" / "main" / "wire.jsonl").open("a")
    record("kimi", mode="interactive", conversation=number, resumed=resumed)
    stay(wire.close)


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["--version"]:
        print(settings().get("version", "2.7.0"))
        return
    if args[:1] in (["login"], ["web"]):
        record("kimi", mode=args[0])
        login() if args[0] == "login" else web()
        return
    interactive(args)


if __name__ == "__main__":
    main()
