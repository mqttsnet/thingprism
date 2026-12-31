"""An MCP server that wants a sign-in, together with the place where people sign in. It is strict about
everything the protocol asks of a client, so that a test fails where a real server would refuse."""

import base64
import contextlib
import hashlib
import json
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

TOOL = {"name": "read", "description": "Reads", "inputSchema": {"type": "object"}}


@dataclass
class SignInServer:
    port: int = 0
    resource_metadata: dict[str, Any] | None = None
    """``None``: there is none, as at servers from before 2025-06."""
    issuer_metadata: dict[str, Any] = field(default_factory=dict)
    register_status: int = 201
    seconds: int | None = 3600
    refresh_works: bool = True
    clients: dict[str, list[str]] = field(default_factory=dict)
    codes: dict[str, dict[str, str]] = field(default_factory=dict)
    access: set[str] = field(default_factory=set)
    refresh: set[str] = field(default_factory=set)
    revoked: list[str] = field(default_factory=list)
    forms: list[dict[str, str]] = field(default_factory=list)
    """What came to the token address."""
    seen: list[tuple[str, str, str | None]] = field(default_factory=list)
    """Method, path and ``Authorization`` of every request."""
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def url(self) -> str:
        return f"{self.base}/mcp"

    def approve(self, page: str, **changes: str) -> dict[str, str]:
        """The user opens the page and says yes. Answers what the browser is sent back with."""
        parts = urlsplit(page)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{self.base}/authorize"
        asked = {name: values[0] for name, values in parse_qs(parts.query).items()}
        assert asked["response_type"] == "code" and asked["code_challenge_method"] == "S256"
        assert asked["redirect_uri"] in self.clients[asked["client_id"]]
        code = f"code-{uuid.uuid4().hex}"
        self.codes[code] = asked
        return {"code": code, "state": asked["state"], "iss": self.base} | changes

    def tokens(self) -> dict[str, Any]:
        access, refresh = f"access-{uuid.uuid4().hex}", f"refresh-{uuid.uuid4().hex}"
        self.access.add(access)
        self.refresh.add(refresh)
        out: dict[str, Any] = {"access_token": access, "refresh_token": refresh, "token_type": "Bearer"}
        return out | ({"expires_in": self.seconds} if self.seconds else {})

    # -------------------------------------------------------------- what it answers

    def token(self, form: dict[str, str]) -> tuple[int, dict[str, Any]]:
        self.forms.append(form)
        with self.lock:
            if form["client_id"] not in self.clients or form.get("resource") != self.url:
                return 400, {"error": "invalid_client"}
            if form["grant_type"] == "refresh_token":
                if not self.refresh_works or form["refresh_token"] not in self.refresh:
                    return 400, {"error": "invalid_grant"}
                self.refresh.discard(form["refresh_token"])  # each is good once
                return 200, self.tokens()
            asked = self.codes.pop(form["code"], None)  # and so is a code
            if asked is None or form["redirect_uri"] != asked["redirect_uri"]:
                return 400, {"error": "invalid_grant"}
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != asked["code_challenge"]:
                return 400, {"error": "invalid_grant"}
            return 200, self.tokens()

    def mcp(self, message: dict[str, Any], sign_in: str | None) -> tuple[int, dict[str, Any] | None]:
        scheme, _, token = (sign_in or "").partition(" ")
        if scheme != "Bearer" or token not in self.access:
            return 401, None
        if "id" not in message:
            return 202, None
        results = {
            "initialize": {"capabilities": {"tools": {}}, "serverInfo": {"name": "Board"}},
            "tools/list": {"tools": [TOOL]},
            "tools/call": {"content": [{"type": "text", "text": "a page"}]},
        }
        return 200, {"jsonrpc": "2.0", "id": message["id"], "result": results[message["method"]]}


@contextlib.contextmanager
def sign_in_server() -> Iterator[SignInServer]:
    state = SignInServer()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _body(self) -> bytes:
            return self.rfile.read(int(self.headers.get("content-length") or 0))

        def _say(self, status: int, data: Any = None, **headers: str) -> None:
            raw = json.dumps(data).encode() if data is not None else b""
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _note(self) -> str:
            path = urlsplit(self.path).path
            state.seen.append((self.command, path, self.headers.get("authorization")))
            return path

        def do_GET(self) -> None:
            match self._note():
                case "/.well-known/oauth-protected-resource/mcp" if state.resource_metadata is not None:
                    self._say(200, state.resource_metadata)
                case "/.well-known/oauth-authorization-server":
                    self._say(200, state.issuer_metadata)
                case _:
                    self._say(404, {})

        def do_POST(self) -> None:
            path, body = self._note(), self._body()
            match path:
                case "/mcp":
                    status, data = state.mcp(json.loads(body), self.headers.get("authorization"))
                    about = f"{state.base}/.well-known/oauth-protected-resource/mcp"
                    told = f'Bearer error="invalid_token", resource_metadata="{about}"'
                    more = {"WWW_Authenticate": told} if status == 401 and state.resource_metadata else {}
                    self._say(status, data, **more)
                case "/register":
                    asked = json.loads(body)
                    id = f"client-{uuid.uuid4().hex}"
                    state.clients[id] = asked["redirect_uris"]
                    self._say(state.register_status, {"client_id": id})
                case "/token":
                    form = {name: values[0] for name, values in parse_qs(body.decode()).items()}
                    self._say(*state.token(form))
                case "/revoke":
                    state.revoked.append(parse_qs(body.decode())["token"][0])
                    self._say(200, {})
                case _:
                    self._say(404, {})

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    state.port = server.server_address[1]
    state.resource_metadata = {"resource": state.url, "authorization_servers": [state.base]}
    state.issuer_metadata = {
        "issuer": state.base,
        "authorization_endpoint": f"{state.base}/authorize",
        "token_endpoint": f"{state.base}/token",
        "registration_endpoint": f"{state.base}/register",
        "revocation_endpoint": f"{state.base}/revoke",
        "code_challenge_methods_supported": ["S256"],
    }
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


def query(values: dict[str, str]) -> str:
    return urlencode(values)
