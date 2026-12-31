"""A fake ``copilot``: the version, headless JSON-RPC quota and the session. Its sign-in is in the
system's key store, so there is nothing here that says who is signed in."""

import json
import sys

from common import load, record, settings, stay


def _read_rpc() -> dict | None:
    headers: dict[str, str] = {}
    while True:
        raw = sys.stdin.buffer.readline()
        if not raw:
            return None
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            if headers:
                break
            continue
        key, sep, val = line.partition(":")
        if sep:
            headers[key.strip().lower()] = val.strip()
    length = int(headers.get("content-length") or 0)
    if length <= 0:
        return None
    body = sys.stdin.buffer.read(length)
    return json.loads(body.decode("utf-8"))


def _write_rpc(msg: dict) -> None:
    payload = json.dumps(msg).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload)
    sys.stdout.buffer.flush()


def headless() -> None:
    record("copilot", mode="headless")
    how = settings()
    while (msg := _read_rpc()) is not None:
        req_id = msg.get("id")
        method = msg.get("method")
        if method == "account.getQuota":
            if how.get("copilot_quota_error"):
                _write_rpc({"jsonrpc": "2.0", "id": req_id, "error": how["copilot_quota_error"]})
            else:
                _write_rpc({"jsonrpc": "2.0", "id": req_id, "result": how.get("copilot_quota", {})})
            return


def main() -> None:
    args = sys.argv[1:]
    if args[:1] in (["--version"], ["-v"], ["version"]):
        print("GitHub Copilot CLI 1.0.129")
        return
    if "--headless" in args and "--stdio" in args:
        headless()
        return
    load()
    record("copilot", mode="interactive")
    stay(lambda: None)


main()
