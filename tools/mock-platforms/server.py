"""Stand-in creator sites for testing publishing, without touching a real platform.

One small server (Python standard library only) plays four creator sites under path prefixes:

    /douyin/…  /kuaishou/…  /xiaohongshu/…  /xianyu/…

Point ThingPrism at it with ``THINGPRISM_PLATFORM_ORIGINS``, e.g.
``{"douyin": "http://mock-platforms:9100/douyin", …}``. The pages have the fields, labels and
buttons the adapters in ``server/src/thingprism/integrations/platforms`` look for; they share
nothing else with the real sites (no names, logos, styles or code).

Under ``/official/<platform>/…`` it plays the official publishing APIs of Instagram, Facebook,
Threads, X, LinkedIn, TikTok, YouTube, Pinterest and Bluesky (``official.py``), with their
authorization pages; point ThingPrism at it with ``THINGPRISM_OFFICIAL_ORIGINS``.

It also answers ``GET /ipinfo`` (an exit-address lookup) and works as a plain HTTP forward proxy
for ``http://`` URLs, so proxy settings can be exercised end to end. With ``--smtp-port`` it also
catches mail: a minimal SMTP server (no encryption, any or no login) that keeps every message.

Tests control it over HTTP:

    GET  /_mock/state                    posts, login and mode per site, proxied request count
    POST /_mock/reset
    POST /_mock/mode    {"platform", "mode"}   normal | challenge | no-receipt | upload-fails
    POST /_mock/login   {"platform"}           every browser counts as signed in
    POST /_mock/logout  {"platform"}           every browser is signed out
    GET  /_mock/mail                     messages caught by the SMTP server, oldest first
    GET  /_mock/official                 official APIs: posts, modes and authorizations per platform
    POST /_mock/official/mode {"platform", "mode"}   normal | reject | down | revoked
    POST /_mock/official/stats {"platform", "stats", "post_id"?}   a post's metrics (latest post by default)

Run it: ``python tools/mock-platforms/server.py --port 9100 --smtp-port 2525``.
"""

import argparse
import email
import email.policy
import json
import mimetypes
import secrets
import socketserver
import sys
import threading
import urllib.request
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
sys.path.insert(0, str(HERE))
import official  # noqa: E402
PLATFORMS = {
    "douyin": "短视频创作平台（测试）",
    "kuaishou": "视频创作平台（测试）",
    "xiaohongshu": "笔记创作平台（测试）",
    "xianyu": "闲置交易平台（测试）",
}
MODES = {"normal", "challenge", "no-receipt", "upload-fails"}
EXIT = {
    "ip": "203.0.113.10",
    "city": "Shanghai",
    "region": "Shanghai",
    "country": "CN",
    "org": "AS64500 Test Net",
}


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.posts: dict[str, list[dict[str, Any]]] = {p: [] for p in PLATFORMS}
        self.tokens: dict[str, set[str]] = {p: set() for p in PLATFORMS}
        self.open_login: dict[str, bool] = dict.fromkeys(PLATFORMS, False)
        self.modes: dict[str, str] = dict.fromkeys(PLATFORMS, "normal")
        self.proxied = 0
        self.mail: list[dict[str, Any]] = []
        if not hasattr(self, "official"):
            self.official = official.OfficialApis(_download)
        else:
            self.official.reset()

    def snapshot(self) -> dict[str, Any]:
        return {
            "posts": self.posts,
            "logged_in": {p: self.open_login[p] or bool(self.tokens[p]) for p in PLATFORMS},
            "modes": self.modes,
            "proxied": self.proxied,
        }


def _download(url: str) -> bytes:
    """How the official-API stand-ins fetch picture links: a plain GET, like the real platforms."""
    with urllib.request.urlopen(url, timeout=20) as response:  # noqa: S310 - test helper
        return response.read()


class Handler(BaseHTTPRequestHandler):
    server_version = "MockPlatforms/1"
    state: State

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - quiet by default
        pass

    # ------------------------------------------------------------ plumbing

    def _target(self) -> str:
        """The request path; absolute-form targets (proxy requests) are served the same way."""
        if self.path.startswith("http://"):
            with self.state.lock:
                self.state.proxied += 1
            parts = urlsplit(self.path)
            return parts.path + (f"?{parts.query}" if parts.query else "")
        return self.path

    def _send(
        self, status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8", **headers: str
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _body(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw) if raw else {}

    def _token(self, platform: str) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie") or "")
        morsel = cookie.get(f"mp_{platform}")
        return morsel.value if morsel else None

    def _signed_in(self, platform: str) -> bool:
        with self.state.lock:
            return self.state.open_login[platform] or self._token(platform) in self.state.tokens[platform]

    # ------------------------------------------------------------ routes

    def do_CONNECT(self) -> None:  # noqa: N802
        self._send(HTTPStatus.METHOD_NOT_ALLOWED, b"https is not proxied by the mock")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def _official(self) -> bool:
        """Serve ``/official/…``; False for other paths."""
        target = urlsplit(self._target())
        rest = official.strip_prefix(target.path)
        if rest is None:
            return False
        length = int(self.headers.get("Content-Length") or 0)
        request = official.Request(
            method=self.command,
            path=rest,
            query={k: v[0] for k, v in parse_qs(target.query, keep_blank_values=True).items()},
            headers={k.lower(): v for k, v in self.headers.items()},
            body=self.rfile.read(length) if length else b"",
            origin=f"http://{self.headers.get('Host') or 'mock-platforms:9100'}",
            multi=parse_qs(target.query, keep_blank_values=True),
        )
        reply = self.state.official.handle(request)
        headers = {k.replace("-", "_"): v for k, v in reply.headers.items() if k.lower() != "content-type"}
        self._send(reply.status, reply.body, reply.headers.get("Content-Type", "application/octet-stream"), **headers)
        return True

    def do_PUT(self) -> None:  # noqa: N802
        if not self._official():
            self._send(HTTPStatus.NOT_FOUND)

    def do_GET(self) -> None:  # noqa: N802
        if self._official():
            return
        path = urlsplit(self._target()).path
        if path == "/_mock/official":
            return self._json(self.state.official.state())
        if path == "/ipinfo":
            return self._json(EXIT)
        if path == "/_mock/state":
            with self.state.lock:
                return self._json(self.state.snapshot())
        if path == "/_mock/mail":
            with self.state.lock:
                return self._json(self.state.mail)
        if path.startswith("/static/"):
            file = (STATIC / path.removeprefix("/static/")).resolve()
            if file.parent != STATIC or not file.is_file():
                return self._send(HTTPStatus.NOT_FOUND)
            kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            return self._send(HTTPStatus.OK, file.read_bytes(), f"{kind}; charset=utf-8")
        platform = path.strip("/").split("/", 1)[0]
        if platform not in PLATFORMS:
            return self._send(HTTPStatus.NOT_FOUND, b"unknown site")
        with self.state.lock:
            mode = self.state.modes[platform]
        page = {
            "platform": platform,
            "name": PLATFORMS[platform],
            "base": f"/{platform}",
            "signedIn": self._signed_in(platform),
            "mode": mode,
        }
        html = (
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<title>{PLATFORMS[platform]}</title>"
            "<link rel='stylesheet' href='/static/mock.css'></head><body><div id='app'></div>"
            f"<script>window.MOCK = {json.dumps(page, ensure_ascii=False)}</script>"
            "<script src='/static/mock.js'></script></body></html>"
        )
        self._send(HTTPStatus.OK, html.encode(), "text/html; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        if self._official():
            return
        path = urlsplit(self._target()).path
        try:
            body = self._body()
        except ValueError:
            return self._send(HTTPStatus.BAD_REQUEST, b"bad json")
        if path.startswith("/_mock/"):
            return self._control(path.removeprefix("/_mock/"), body)
        platform, _, action = path.strip("/").partition("/")
        if platform not in PLATFORMS:
            return self._send(HTTPStatus.NOT_FOUND)
        if action == "_login":
            token = secrets.token_urlsafe(12)
            with self.state.lock:
                self.state.tokens[platform].add(token)
            return self._send(
                HTTPStatus.NO_CONTENT,
                Set_Cookie=f"mp_{platform}={token}; Path=/{platform}; HttpOnly; SameSite=Lax",
            )
        if action == "_posts":
            if not self._signed_in(platform):
                return self._send(HTTPStatus.UNAUTHORIZED)
            with self.state.lock:
                self.state.posts[platform].append(body)
            return self._json({"id": len(self.state.posts[platform])})
        self._send(HTTPStatus.NOT_FOUND)

    def _control(self, action: str, body: dict[str, Any]) -> None:
        platform = body.get("platform")
        if action == "official/mode":
            try:
                self.state.official.set_mode(str(platform), str(body.get("mode")))
            except ValueError:
                return self._send(HTTPStatus.BAD_REQUEST, b"platform or mode?")
            return self._json(self.state.official.state())
        if action == "official/stats":
            try:
                post_id = self.state.official.set_stats(str(platform), dict(body.get("stats") or {}), body.get("post_id"))
            except ValueError as exc:
                return self._send(HTTPStatus.BAD_REQUEST, str(exc).encode())
            return self._json({"post_id": post_id})
        with self.state.lock:
            if action == "reset":
                self.state.reset()
            elif platform not in PLATFORMS:
                return self._send(HTTPStatus.BAD_REQUEST, b"platform?")
            elif action == "mode" and body.get("mode") in MODES:
                self.state.modes[platform] = body["mode"]
            elif action == "login":
                self.state.open_login[platform] = True
            elif action == "logout":
                self.state.open_login[platform] = False
                self.state.tokens[platform].clear()
            else:
                return self._send(HTTPStatus.BAD_REQUEST, b"action?")
            return self._json(self.state.snapshot())


class SMTPHandler(socketserver.StreamRequestHandler):
    """Just enough SMTP for ``smtplib``: every command succeeds and DATA is kept in ``state.mail``."""

    state: State

    def reply(self, line: str) -> None:
        self.wfile.write(f"{line}\r\n".encode())

    def handle(self) -> None:
        self.reply("220 mock-mail ready")
        sender, recipients = "", []
        while line := self.rfile.readline():
            command = line.decode(errors="replace").strip()
            verb = command.split(" ", 1)[0].upper()
            if verb in ("EHLO", "HELO"):
                self.reply("250-mock-mail\r\n250-8BITMIME\r\n250-SMTPUTF8\r\n250 AUTH PLAIN LOGIN")
            elif verb == "AUTH":
                self.reply("235 accepted")
            elif verb == "MAIL":
                sender, recipients = command.partition(":")[2].split()[0].strip("<>"), []
                self.reply("250 ok")
            elif verb == "RCPT":
                recipients.append(command.partition(":")[2].split()[0].strip("<>"))
                self.reply("250 ok")
            elif verb == "DATA":
                self.reply("354 end with .")
                data = bytearray()
                while (chunk := self.rfile.readline()) not in (b".\r\n", b".\n", b""):
                    data += chunk[1:] if chunk.startswith(b"..") else chunk
                self.keep(sender, recipients, bytes(data))
                self.reply("250 queued")
            elif verb == "QUIT":
                self.reply("221 bye")
                return
            else:  # RSET, NOOP, STARTTLS (not offered) …
                self.reply("250 ok" if verb in ("RSET", "NOOP") else "502 not implemented")

    def keep(self, sender: str, recipients: list[str], data: bytes) -> None:
        message = email.message_from_bytes(data, policy=email.policy.default)
        text = message.get_body(("plain",))
        html = message.get_body(("html",))
        with self.state.lock:
            self.state.mail.append(
                {
                    "from": sender,
                    "to": recipients,
                    "subject": str(message["Subject"] or ""),
                    "text": text.get_content() if text else "",
                    "html": html.get_content() if html else "",
                }
            )


def serve_smtp(state: State, host: str, port: int) -> socketserver.ThreadingTCPServer:
    handler = type("BoundSMTPHandler", (SMTPHandler,), {"state": state})
    server = socketserver.ThreadingTCPServer((host, port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="mock-mail", daemon=True).start()
    return server


def serve(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, State]:
    """Start in a background thread (for tests). Returns the server and its state."""
    state = State()
    handler = type("BoundHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="mock-platforms", daemon=True).start()
    return server, state


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--smtp-port", type=int, default=0, help="also catch mail on this port")
    args = parser.parse_args()
    state = State()
    if args.smtp_port:
        serve_smtp(state, args.host, args.smtp_port)
        print(f"mock mail on smtp://{args.host}:{args.smtp_port}", flush=True)
    handler = type("BoundHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"mock platforms on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
