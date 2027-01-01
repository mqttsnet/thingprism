"""A fake ``codex``: command line, ``login`` and ``app-server``."""

import json
import os
import re
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from common import FOLDER, SECRET, CallbackServer, load, read_json, record, settings, stay, write_json

VERSION = "codex-cli 0.98.0"


def home() -> Path:
    path = Path(os.environ.get("CODEX_HOME") or Path(os.environ["HOME"]) / ".codex")
    if not path.is_dir():
        print(f"Error: CODEX_HOME points to {path}, but that path does not exist", file=sys.stderr)
        sys.exit(1)
    if not (path / "installation_id").exists():
        (path / "installation_id").write_text(str(uuid.uuid4()))
    return path


def sign_in(email: str) -> None:
    """``workspace``: what was chosen on the page, as ``{"id", "name", "kind"}``."""
    kept = {"tokens": {"access_token": SECRET}, "email": email, "workspace": settings().get("workspace")}
    write_json(home() / "auth.json", kept)


def link(port: int, state: str) -> str:
    query = {
        "response_type": "code",
        "client_id": "app_fake",
        "redirect_uri": f"http://localhost:{port}/auth/callback",
        "state": state,
    }
    return "https://auth.openai.com/oauth/authorize?" + urlencode(query)


def begin_sign_in() -> tuple[CallbackServer, str]:
    state = uuid.uuid4().hex
    email = settings().get("email", "work@example.com")
    server = CallbackServer("/auth/callback", state, settings().get("port", 0), lambda _code: sign_in(email))
    return server, link(server.port, state)


# ------------------------------------------------------------------ login


def login(args: list[str]) -> None:
    how = settings()
    if "status" in args:
        signed_in = (home() / "auth.json").exists()
        print("Logged in using ChatGPT" if signed_in else "Not logged in", file=sys.stderr)
        sys.exit(0 if signed_in else 1)
    if "--with-api-key" in args:
        key = sys.stdin.read().strip()
        if not key:
            sys.exit(1)
        write_json(home() / "auth.json", {"OPENAI_API_KEY": key})
        print("API key saved.", file=sys.stderr)
        return
    if "--device-auth" in args:
        print("\nWelcome to Codex [v\x1b[90m0.98.0\x1b[0m]\n")
        print("1. Open this link in your browser and sign in to your account")
        print("   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n")
        print("2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m")
        print("   \x1b[94mK7QD-M2XPW\x1b[0m\n", flush=True)
        wait_for_consent()
        sign_in(how.get("email", "work@example.com"))
        print("Successfully logged in", file=sys.stderr)
        return
    server, address = begin_sign_in()
    print(f"Starting local login server on http://localhost:{server.port}.", file=sys.stderr)
    print(
        f"If your browser did not open, navigate to this URL to authenticate:\n\n{address}\n",
        file=sys.stderr,
        flush=True,
    )
    server.done.wait()
    server.close()
    print("Successfully logged in", file=sys.stderr)


def wait_for_consent() -> None:
    while not settings().get("consent"):
        time.sleep(0.03)


# ------------------------------------------------------------------ app-server


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def app_server() -> None:
    folder = home()
    print("codex app-server listening", file=sys.stderr, flush=True)
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        with (FOLDER / "codex-asked").open("a") as out:
            out.write(message["method"] + "\n")
        try:
            send(
                {
                    "id": message["id"],
                    "result": answer(folder, message["method"], message.get("params") or {}),
                }
            )
        except LookupError as exc:
            send({"id": message["id"], "error": {"code": exc.args[0], "message": exc.args[1]}})


def answer(folder: Path, method: str, params: dict[str, Any]) -> dict[str, Any]:
    how = settings()
    if method == "initialize":
        global experimental
        experimental = bool((params.get("capabilities") or {}).get("experimentalApi"))
        return {"userAgent": "fake", "codexHome": str(folder)}
    if how.get("silent"):
        time.sleep(600)
    if method == "account/read":
        auth = read_json(folder / "auth.json")
        if not auth or how.get("signed_out"):
            return {"account": None, "requiresOpenaiAuth": True}
        if "OPENAI_API_KEY" in auth:
            return {"account": {"type": "apiKey"}, "requiresOpenaiAuth": True}
        account = {"type": "chatgpt", "email": auth["email"], "planType": how.get("plan", "plus")}
        return {"account": account, "userId": "user-1", "requiresOpenaiAuth": True}
    if method == "accountSession/list":
        return workspaces(read_json(folder / "auth.json"), params, how)
    if method == "account/login/start":
        return start_login(params, how)
    if method == "account/login/cancel":
        return {"status": "canceled"}
    if method == "account/rateLimits/read":
        if not (folder / "auth.json").exists():
            raise LookupError(-32600, "codex account authentication required to read rate limits")
        return how.get("limits") or {
            "rateLimitResetCredits": how.get("resets"),
            "rateLimits": {
                "limitId": "codex",
                "primary": {
                    "usedPercent": how.get("used", 22),
                    "windowDurationMins": 300,
                    "resetsAt": 1900000000,
                },
                "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": 1900400000},
                "credits": {"hasCredits": True, "unlimited": False, "balance": "12.50"},
                "planType": how.get("plan", "plus"),
            },
        }
    if method == "account/rateLimitResetCredit/consume":
        return consume(params, how)
    if method == "thread/list":
        return {"data": threads(folder)[: params.get("limit") or 25]}
    raise LookupError(-32601, f"Method not found: {method}")


def consume(params: dict[str, Any], how: dict[str, Any]) -> dict[str, Any]:
    """Since 0.145. ``consume``: what OpenAI says, or how it goes wrong. What it has done is written down by
    the number of the attempt, and an attempt is done once."""
    wanted = how.get("consume", "reset")
    if wanted == "unknown_method":
        raise LookupError(-32600, "Invalid request: unknown variant `account/rateLimitResetCredit/consume`")
    if wanted == "signed_out":
        raise LookupError(-32600, "codex account authentication required for rate limit reset credits")
    if "creditId" in params:
        raise LookupError(-32603, "this stand-in wants OpenAI to choose")
    used = FOLDER / "resets-used"
    before = used.read_text().split() if used.exists() else []
    if params["idempotencyKey"] in before:
        return {"outcome": "alreadyRedeemed"}
    if wanted in ("nothingToReset", "noCredit", "somethingNew"):
        return {"outcome": wanted}
    used.write_text("\n".join([*before, params["idempotencyKey"]]))
    if wanted == "lost":  # it was done, and the answer never arrived
        raise LookupError(-32603, "rate limit reset consume timed out")
    return {"outcome": "reset"}


experimental = False


def workspaces(auth: dict[str, Any], params: dict[str, Any], how: dict[str, Any]) -> dict[str, Any]:
    """Since 0.168. Only with ``refreshWorkspaceMetadata`` is OpenAI asked what a workspace is called."""
    chosen = auth.get("workspace")
    if not chosen or how.get("no_workspaces"):
        raise LookupError(-32600, "Invalid request: unknown variant `accountSession/list`")
    if not experimental:
        raise LookupError(-32600, "accountSession/list requires experimentalApi capability")
    fresh = params.get("refreshWorkspaceMetadata")
    if fresh and how.get("no_names"):
        raise LookupError(-32603, "failed to fetch workspaces")
    about = (
        {"name": chosen.get("name"), "kind": chosen.get("kind")} if fresh else {"name": None, "kind": None}
    )
    session = {
        "sessionId": "s1",
        "email": auth["email"],
        "isActive": True,
        "selectedWorkspaceAccountId": chosen["id"],
        "workspaces": [
            {"accountId": "another", "name": "Another", "kind": "workspace"},
            {"accountId": chosen["id"], **about},
        ],
    }
    return {"activeSessionId": "s1", "sessions": [session]}


def start_login(params: dict[str, Any], how: dict[str, Any]) -> dict[str, Any]:
    if how.get("old"):
        raise LookupError(-32600, "Invalid request: unknown variant `account/login/start`")
    number = str(uuid.uuid4())
    if how.get("login_error"):
        raise LookupError(-32603, how["login_error"])

    def report(success: bool, error: str | None = None) -> None:
        done = {"loginId": number, "success": success, "error": error}
        send({"method": "account/login/completed", "params": done})

    if params["type"] == "chatgptDeviceCode":

        def consent() -> None:
            wait_for_consent()
            sign_in(how.get("email", "work@example.com"))
            report(True)

        threading.Thread(target=consent, daemon=True).start()
        page = "https://auth.openai.com/codex/device"
        return {"type": params["type"], "loginId": number, "verificationUrl": page, "userCode": "K7QD-M2XPW"}
    server, address = begin_sign_in()

    def finish() -> None:
        server.done.wait()
        report(not settings().get("login_fails"), settings().get("login_fails"))

    threading.Thread(target=finish, daemon=True).start()
    return {"type": "chatgpt", "loginId": number, "authUrl": address}


def threads(folder: Path) -> list[dict[str, Any]]:
    found = []
    for path in (folder / "sessions").glob("*/*/*/rollout-*.jsonl"):
        meta = json.loads(path.read_text().splitlines()[0])["payload"]
        at = int(path.stat().st_mtime)
        found.append(
            {
                "id": meta["id"],
                "preview": "fix the  totals",
                "cwd": meta["cwd"],
                "updatedAt": at,
                "createdAt": at,
            }
        )
    return sorted(found, key=lambda t: -t["updatedAt"])


# ------------------------------------------------------------------ a conversation


def interactive(args: list[str]) -> None:
    folder = home()
    with_key = os.environ.get("THINGPRISM_API_KEY") is not None
    if not with_key and not (folder / "auth.json").exists():
        print("Sign in with ChatGPT to continue")
        stay(lambda: None)
    load()
    if read_json(folder / "auth.json").get("email") == settings().get("refuse", ""):
        print("Error: something went wrong", file=sys.stderr)
        sys.exit(1)
    resumed = args[args.index("resume") + 1] if "resume" in args else None
    path = conversation(folder, resumed)
    # Held open for as long as the window is, like the real one.
    out = path.open("a")

    def note(kind: str, **more: Any) -> None:
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        out.write(
            json.dumps({"timestamp": now, "type": "event_msg", "payload": {"type": kind, **more}}) + "\n"
        )
        out.flush()

    state = {"busy": False}
    note("task_started")
    note("task_complete")

    def tick(how: dict[str, Any]) -> None:
        if bool(how.get("busy")) != state["busy"]:
            state["busy"] = not state["busy"]
            note("task_started" if state["busy"] else "task_complete")

    record("codex", mode="interactive", conversation=path.name[-42:-6], resumed=resumed)
    stay(out.close, tick)


def conversation(folder: Path, resumed: str | None) -> Path:
    if resumed:
        found = list((folder / "sessions").glob(f"*/*/*/rollout-*-{resumed}.jsonl"))
        if not found:
            print(f"Error: no rollout found for thread id {resumed}", file=sys.stderr)
            sys.exit(1)
        return found[0]
    number, now = str(uuid.uuid4()), datetime.now(UTC)
    day = folder / "sessions" / now.strftime("%Y/%m/%d")
    day.mkdir(parents=True, exist_ok=True)
    path = day / f"rollout-{now.strftime('%Y-%m-%dT%H-%M-%S')}-{number}.jsonl"
    meta = {"id": number, "timestamp": now.isoformat(), "cwd": os.getcwd(), "originator": "codex_cli_rs"}
    path.write_text(
        json.dumps({"timestamp": now.isoformat(), "type": "session_meta", "payload": meta}) + "\n"
    )
    return path


def by_itself(args: list[str]) -> list[str]:
    """``--no-daemon``, which came with 0.156. Like every switch it is refused the second time."""
    times = args.count("--no-daemon")
    number = [int(part) for part in re.findall(r"\d+", settings().get("version", VERSION))]
    known = number[:2] >= [0, 156]
    if times > 1 or (times and not known):
        print("error: unexpected argument '--no-daemon' found", file=sys.stderr)
        sys.exit(2)
    return [word for word in args if word != "--no-daemon"]


def main() -> None:
    args = sys.argv[1:]
    while args[:1] == ["-c"]:
        args = args[2:]
    args = by_itself(args)
    if args[:1] == ["--version"]:
        print(settings().get("version", VERSION))
        return
    if args[:1] in (["login"], ["app-server"]):
        record("codex", mode=args[0])
        login(args[1:]) if args[0] == "login" else app_server()
        return
    interactive(args)


if __name__ == "__main__":
    main()
