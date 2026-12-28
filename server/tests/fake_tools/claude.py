"""A fake ``claude``: command line, ``auth login``, ``auth status`` and ``/usage``."""

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from common import SECRET, CallbackServer, load, read_json, record, settings, stay, write_json

VERSION = "2.1.353 (Claude Code)"


def config() -> Path:
    chosen = os.environ.get("CLAUDE_CONFIG_DIR")
    path = Path(chosen) if chosen else Path(os.environ["HOME"]) / ".claude"
    path.mkdir(parents=True, exist_ok=True)
    return path


def profile() -> Path:
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return config() / ".claude.json"
    return Path(os.environ["HOME"]) / ".claude.json"


def sign_in() -> None:
    how = settings()
    email = how.get("email", "work@example.com")
    write_json(config() / ".credentials.json", {"claudeAiOauth": {"accessToken": SECRET}})
    doc = read_json(profile())
    doc.setdefault("userID", uuid.uuid4().hex * 2)
    doc["oauthAccount"] = {
        "accountUuid": f"account-of-{email}",
        "organizationUuid": how.get("organization", "org-1"),
        "emailAddress": email,
    }
    write_json(profile(), doc)


def authorize(redirect: str, state: str) -> str:
    query = {"code": "true", "client_id": "fake", "redirect_uri": redirect, "state": state}
    return "https://claude.ai/oauth/authorize?" + urlencode(query)


def login() -> None:
    state = uuid.uuid4().hex
    server = CallbackServer("/callback", state, 0, lambda _code: sign_in())
    print("Opening browser to sign in…")
    manual = authorize("https://platform.claude.com/oauth/code/callback", state)
    print(f"If the browser didn't open, visit: {manual}")
    sys.stdout.write("Paste code here if prompted > ")
    sys.stdout.flush()
    browser = os.environ.get("BROWSER")
    if browser and Path(browser).exists():
        link = authorize(f"http://localhost:{server.port}/callback", state)
        subprocess.run([browser, link], check=False)  # noqa: S603

    def read_code() -> None:
        for line in sys.stdin:
            code, _, given = line.strip().partition("#")
            if code == "bad" or given != state:
                print("Invalid code. Please make sure the full code was copied", file=sys.stderr, flush=True)
                os._exit(1)
            sign_in()
            server.done.set()

    threading.Thread(target=read_code, daemon=True).start()
    server.done.wait()
    server.close()
    print("Login successful.")


def status() -> None:
    account = read_json(profile()).get("oauthAccount")
    signed_in = account is not None and (config() / ".credentials.json").exists()
    answer: dict[str, Any] = {"loggedIn": signed_in}
    if signed_in and account is not None:
        answer |= {
            "authMethod": "claude.ai",
            "email": account["emailAddress"],
            "subscriptionType": settings().get("plan", "max"),
        }
    print(json.dumps(answer, indent=2))
    sys.exit(0 if signed_in else 1)


def usage() -> None:
    if not (config() / ".credentials.json").exists():
        print(json.dumps({"is_error": True, "result": "Not logged in · Please run /login"}))
        sys.exit(1)
    how = settings()
    if how.get("usage") is False:
        return
    doc = read_json(profile())
    doc["cachedUsageUtilization"] = {
        "accountUuid": doc["oauthAccount"]["accountUuid"],
        "fetchedAtMs": int(time.time() * 1000),
        "utilization": how.get("usage")
        or {
            "five_hour": {"utilization": 13.0, "resets_at": "2030-01-01T10:00:00+00:00"},
            "seven_day": {"utilization": 60.0, "resets_at": "2030-01-05T10:00:00+00:00"},
            "seven_day_opus": None,
        },
    }
    write_json(profile(), doc)
    print(json.dumps({"is_error": False, "result": "usage", "num_turns": how.get("usage_turns", 0)}))


def interactive(args: list[str]) -> None:
    account = read_json(profile()).get("oauthAccount") or {}
    load()
    if account.get("emailAddress") == settings().get("refuse", ""):
        print("Error: something went wrong", file=sys.stderr)
        sys.exit(1)
    if sys.stdout.isatty():
        print("fake claude is here", flush=True)
    resumed = args[args.index("--resume") + 1] if "--resume" in args else None
    slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in os.getcwd())
    folder = config() / "projects" / slug
    folder.mkdir(parents=True, exist_ok=True)
    number = resumed or str(uuid.uuid4())
    path = folder / f"{number}.jsonl"
    if resumed and not path.exists():  # only from the folder it belongs to
        print(f"No conversation found with session ID: {resumed}", file=sys.stderr)
        sys.exit(1)
    if not resumed:
        message = {"role": "user", "content": "fix the  totals"}
        now = datetime.now(UTC).isoformat()
        line = {"type": "user", "sessionId": number, "cwd": os.getcwd(), "timestamp": now, "message": message}
        path.write_text(json.dumps(line) + "\n")
    sessions = config() / "sessions"
    sessions.mkdir(exist_ok=True)
    own = sessions / f"{os.getpid()}.json"
    base = {"pid": os.getpid(), "sessionId": number, "cwd": os.getcwd(), "startedAt": int(time.time() * 1000)}
    shown = {"status": ""}

    def tick(how: dict[str, Any]) -> None:
        now = "waiting" if how.get("waiting") else "busy" if how.get("busy") else "idle"
        if now != shown["status"]:
            shown["status"] = now
            write_json(own, base | {"status": now})

    tick(settings())
    record("claude", mode="interactive", conversation=number, resumed=resumed)
    stay(lambda: own.unlink(missing_ok=True), tick)


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["--version"]:
        print(settings().get("version", VERSION))
        return
    if args[:1] == ["auth"]:
        record("claude", mode=f"auth {args[1]}")
        login() if args[1] == "login" else status()
        return
    if args[:2] == ["-p", "/usage"]:
        record("claude", mode="usage")
        usage()
        return
    interactive(args)


if __name__ == "__main__":
    main()
