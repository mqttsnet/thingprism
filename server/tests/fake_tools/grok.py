"""A fake ``grok`` (Grok Build): ``login --device-auth``, ``version`` and the conversation."""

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


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["version"]:
        print("grok 0.9.4")
    elif args == ["login", "--device-auth"]:
        login()
    elif args[:1] == ["login"]:
        sys.exit("a test let Grok open the browser by itself")
    else:
        load()
        record("grok", mode="interactive", key=os.environ.get("XAI_API_KEY"))
        stay(lambda: None)


main()
