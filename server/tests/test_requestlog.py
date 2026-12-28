"""No secret of an address in a log: asked of a real server, whose real output is read afterwards."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from thingprism.core.requestlog import shown

from .conftest import OWNER
from .test_cli import _free_port, _healthy

ID = "01a2b849-f4bd-7781-adf4-553e28d658c9"


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("/api/workspaces", "/api/workspaces"),
        (f"/api/workspaces/{ID}/toolkit", f"/api/workspaces/{ID}/toolkit"),
        ("/api/toolkit/sign-in?code=canary&state=x", "/api/toolkit/sign-in?…"),
        ("/invite/Zm9vYmFyLWNhbmFyeQ", "/invite/…"),
        ("/api/invitations/abcdefgh1/accept", "/api/invitations/…/accept"),
        ("/connect/ABCD-EFGH", "/connect/…"),
        ("/w/%2e%2e/canary%20", "/w/…/…"),
        ("/assets/index-BqX3k9a2.js", "/assets/index-BqX3k9a2.js"),
        ("/v1/chat/completions", "/v1/chat/completions"),
        ("/.well-known/openid-configuration", "/.well-known/openid-configuration"),
        ("/", "/"),
        ("/api/codes/123456", "/api/codes/…"),
        ("/pair#canary", "/pair?…"),
    ],
)
def test_only_what_is_plainly_no_secret_stays(address: str, expected: str) -> None:
    assert shown(address) == expected


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[str, Path, Path]]:
    """Its address, its data folder and the file with everything it has said."""
    port, said = _free_port(), tmp_path / "said.txt"
    env = {k: v for k, v in os.environ.items() if not k.startswith("THINGPRISM_")}
    env |= {"THINGPRISM_DATA_DIR": str(tmp_path / "data"), "PYTHONUNBUFFERED": "1"}
    command = [sys.executable, "-m", "thingprism.cli", "all", "--host", "127.0.0.1", "--port", str(port)]
    with said.open("wb") as out:
        process = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT, env=env)  # noqa: S603
        try:
            deadline = time.monotonic() + 60
            while not _healthy(port):
                assert process.poll() is None and time.monotonic() < deadline, said.read_text()
                time.sleep(0.2)
            yield f"http://127.0.0.1:{port}", tmp_path / "data", said
        finally:
            process.terminate()
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def test_a_real_server_keeps_them_to_itself(server: tuple[str, Path, Path]) -> None:
    address, data, said = server
    code, state = "canary-code-4711", "canary-state-0815"
    with httpx2.Client(base_url=address, timeout=30) as client:
        setup = {**OWNER, "setup_token": (data / "setup-token").read_text().strip()}
        assert client.post("/api/setup", json=setup).status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["tp_csrf"]
        base = f"/api/workspaces/{client.get('/api/workspaces').json()[0]['id']}"

        invited = client.post(f"{base}/invitations", json={}).json()["token"]
        assert client.get(f"/api/invitations/{invited}").status_code == 200
        client.get(f"/invite/{invited}")
        for back in ("/api/auth/oauth/google/callback", "/api/toolkit/sign-in"):
            client.get(back, params={"code": code, "state": state})
        key = client.post(f"{base}/gateway/apps", json={"name": "x", "mcp": True}).json()["key"]
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        assert client.post("/mcp", json=ping, headers={"authorization": f"Bearer {key}"}).status_code == 200
        client.post("/mcp", json=ping, params={"key": key})
        files = "".join(path.read_text() for path in (data / "logs").glob("*"))
        kept = client.get(f"{base}/logs").text
    written = said.read_text() + files + kept
    # It did write down that all of this was asked …
    for asked in ("GET /api/invitations/… ", "GET /invite/… ", "callback?… ", "sign-in?… ", "POST /mcp "):
        assert asked in written, asked
    # … and with nothing that opens a door.
    for secret in (invited, code, state, key, OWNER["password"]):
        assert secret not in written
    # The console says it on purpose, for the first start in a container; it is worth nothing any more.
    assert setup["setup_token"] not in files + kept
