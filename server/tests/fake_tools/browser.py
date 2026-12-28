"""A stand-in for Chrome: takes its switches, loads the page through the proxy it was given, writes down
what it saw into its profile, and stays open until it is closed. With a control pipe it answers the few
questions of a check. It draws nothing."""

import http.client
import json
import os
import signal
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from common import settings

ARGS = sys.argv[1:]
FOLDER = Path(os.environ["FAKE_TOOLS"])


def switch(name: str) -> str | None:
    return next((a.split("=", 1)[1] for a in ARGS if a.startswith(f"--{name}=")), None)


PROFILE = Path(switch("user-data-dir") or ".")


def note(kind: str, **more: object) -> None:
    with (FOLDER / "browser.jsonl").open("a") as out:
        out.write(json.dumps({"kind": kind, "profile": str(PROFILE), "pid": os.getpid(), **more}) + "\n")


def goes_direct(host: str, port: int) -> bool:
    return f"{host}:{port}" in (switch("proxy-bypass-list") or "").split(";")


def load(url: str, hops: int = 3) -> tuple[int, str]:
    to, proxy = urlsplit(url), switch("proxy-server")
    host, port = to.hostname or "", to.port or 80
    direct = proxy is None or goes_direct(host, port)
    way = urlsplit(proxy or "")
    connection = (
        http.client.HTTPConnection(host, port, timeout=10)
        if direct
        else http.client.HTTPConnection(way.hostname or "", way.port, timeout=10)
    )
    path = (to.path or "/") + (f"?{to.query}" if to.query else "")
    connection.request("GET", path if direct else url, headers={"Host": host})
    answer = connection.getresponse()
    body = answer.read().decode()
    note("page", url=url, status=answer.status, body=body[:500], direct=direct)
    if (back := parse_qs(to.query).get("redirect_uri")) and settings().get("browser_signs_in"):
        # The user has signed in: the site sends the page back to the program that waits for it.
        load(f"{back[0]}?code=one-time&state={parse_qs(to.query)['state'][0]}", 2)
    if answer.status in (302, 303) and hops and (then := answer.getheader("Location")):
        return load(urljoin(url, then), hops - 1)
    return answer.status, body


PARTS = {  # by a word of the question
    "readyState": None,
    "resolvedOptions": {
        "timezone": os.environ.get("TZ", "UTC"),
        "locale": switch("accept-lang") or "de-DE",
        "dates": switch("lang") or "de-DE",
    },
    "RTCPeerConnection": switch("webrtc-ip-handling-policy") is not None,
    "toDataURL": "picture",
    "webgl": {"renderer": "A renderer", "traits": "traits"},
}


def with_pipe() -> None:
    text, rest = "", b""
    while data := os.read(3, 1 << 16):
        rest += data
        while b"\0" in rest:
            raw, _, rest = rest.partition(b"\0")
            asked = json.loads(raw)
            method, result = asked["method"], {}
            if method == "Browser.getVersion":
                result = {"product": "HeadlessChrome/159.0.1.2"}
            elif method == "Target.getTargets":
                result = {"targetInfos": [{"type": "page", "targetId": "t"}]}
            elif method == "Target.attachToTarget":
                result = {"sessionId": "s"}
            elif method == "Page.navigate":
                try:
                    text = load(asked["params"]["url"])[1]
                except OSError:
                    result = {"errorText": "net::ERR_NAME_NOT_RESOLVED"}
            elif method == "Runtime.evaluate":
                part = next(name for name in PARTS if name in asked["params"]["expression"])
                if part in settings().get("browser_says_nothing_of", ()):
                    continue
                result = {"result": {"value": text if part == "readyState" else PARTS[part]}}
            os.write(4, json.dumps({"id": asked["id"], "result": result}).encode() + b"\0")
            if method == "Browser.close":
                return


def main() -> None:
    lock, handed_over = PROFILE / "in-use", PROFILE / "next"
    prefs = PROFILE / "Default" / "Preferences"
    note(
        "start",
        args=ARGS,
        tz=os.environ.get("TZ"),
        language=os.environ.get("LANGUAGE"),
        prefs=json.loads(prefs.read_text()) if prefs.exists() else None,
    )
    if "--remote-debugging-pipe" in ARGS:
        return with_pipe()
    if lock.exists():
        note("forwarded", url=switch("app"))
        with handed_over.open("a") as out:
            out.write(f"{switch('app')}\n")
        return
    lock.touch()
    (PROFILE / "Cookies").write_text("fake-secret-token")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        pages = [switch("app") or ""]
        while not (PROFILE / "close").exists():
            for url in pages:
                try:
                    load(url)
                except OSError as exc:
                    note("page", url=url, status=0, body=repr(exc), direct=None)
            time.sleep(0.05)
            pages = []
            if handed_over.exists():
                taken = handed_over.rename(PROFILE / "taken")
                pages = taken.read_text().split()
        (PROFILE / "close").unlink()
    finally:
        lock.unlink()
        note("end")


main()
