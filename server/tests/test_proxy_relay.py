"""The local relay: every kind of proxy behind one plain HTTP entrance, and never a way around it."""

import base64
import json
import logging
import os
import signal
import socket
import ssl
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from thingprism.integrations.proxies import Family, ProxyEndpoint, ProxyKind, Relay, can_tell
from thingprism.integrations.proxies import family as families
from thingprism.integrations.proxies.local_networks import is_local
from thingprism.integrations.proxies.relay_process import is_running

from .proxy_fakes import (
    PASSWORD,
    USER,
    FakeProxy,
    Site,
    certificate,
    free_port,
    http_proxy,
    site,
    socks_proxy,
    stop,
)


@pytest.fixture
def web() -> Iterator[Site]:
    with site() as state:
        yield state


@pytest.fixture(params=["http", "http-auth", "socks5", "socks5-auth"])
def upstream(request: pytest.FixtureRequest, web: Site) -> Iterator[tuple[FakeProxy, ProxyEndpoint]]:
    kind: ProxyKind = "socks5" if request.param.startswith("socks5") else "http"
    auth = request.param.endswith("auth")
    make = socks_proxy if kind == "socks5" else http_proxy
    with make(web.port, auth=auth) as proxy:
        yield (
            proxy,
            ProxyEndpoint(kind, "127.0.0.1", proxy.port, USER if auth else None, PASSWORD if auth else None),
        )


def _until(sock: socket.socket, end: bytes) -> bytes:
    """Reads until ``end`` came or the other side closed: one ``recv`` may bring only a part."""
    data = b""
    while end not in data and (chunk := sock.recv(4096)):
        data += chunk
    return data


def _all(sock: socket.socket) -> bytes:
    data = b""
    while chunk := sock.recv(4096):
        data += chunk
    return data


def _client(relay: Relay, **options: object) -> httpx2.Client:
    return httpx2.Client(proxy=relay.url, timeout=10, trust_env=False, **options)  # type: ignore[arg-type]


def test_plain_requests_pass_through_every_kind_of_proxy(
    web: Site, upstream: tuple[FakeProxy, ProxyEndpoint]
) -> None:
    proxy, endpoint = upstream
    with Relay(endpoint) as relay, _client(relay) as client:
        assert client.get("http://site.test/a?b=1").text == "hello"
        # A second request on the same client may go to another host: it is not sent to the first.
        assert client.post("http://other.test:8080/c", content=b"x" * 200_000).status_code == 200
        assert client.post("http://site.test/d", content=iter([b"one", b"two"])).status_code == 200
    assert web.requests[0][1] == "/a?b=1"
    assert [(r[0], len(r[3])) for r in web.requests] == [("GET", 0), ("POST", 200_000), ("POST", 6)]
    assert proxy.asked == ["site.test:80", "other.test:8080", "site.test:80"] or proxy.asked == [
        "site.test",
        "other.test:8080",
        "site.test",
    ]
    for _, _, headers, _ in web.requests:
        # The website learns nothing about the relay's own password.
        assert "tp:" not in str(headers) and headers["connection"] == "close"


def test_tls_goes_through_untouched(tmp_path: Path) -> None:
    server, trusting = certificate(tmp_path, "site.test")
    with (
        site(server) as web,
        socks_proxy(web.port, auth=True) as proxy,
        Relay(ProxyEndpoint("socks5", "127.0.0.1", proxy.port, USER, PASSWORD)) as relay,
        _client(relay, verify=trusting) as client,
    ):
        assert client.get("https://site.test/secret").text == "hello"
    # The name was passed on, not resolved here (site.test does not exist).
    assert proxy.asked == ["site.test:443"] and web.requests[0][1] == "/secret"


def test_an_https_proxy_works_for_tls_inside_tls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server, trusting = certificate(tmp_path, "site.test")
    monkeypatch.setattr(ssl, "create_default_context", lambda *_, **__: trusting)
    with site(server) as web, http_proxy(web.port, auth=True, tls=server) as proxy:
        endpoint = ProxyEndpoint("https", "127.0.0.1", proxy.port, USER, PASSWORD)
        with Relay(endpoint) as relay, _client(relay, verify=trusting) as client:
            assert client.post("https://site.test/", content=b"y" * 300_000).text == "hello"
    assert proxy.asked == ["site.test:443"] and len(web.requests[0][3]) == 300_000


def test_an_https_proxy_with_an_unknown_certificate_is_refused(tmp_path: Path, web: Site) -> None:
    server, _ = certificate(tmp_path, "site.test")
    with (
        http_proxy(web.port, tls=server) as proxy,
        Relay(ProxyEndpoint("https", "127.0.0.1", proxy.port)) as relay,
        _client(relay) as client,
    ):
        assert client.get("http://site.test/").status_code == 502
        assert relay.last_error and relay.last_error.code == "proxy_tls"
    assert not proxy.asked


def test_a_dead_proxy_never_becomes_a_direct_connection(web: Site) -> None:
    """The website is reachable from here, so a fallback would succeed and show in its log."""
    with http_proxy(web.port) as proxy:
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port)
        with Relay(endpoint, allow_local=True) as relay, _client(relay) as client:
            address = f"http://127.0.0.1:{web.port}/"
            assert client.get(address).text == "hello"
            stop(proxy)
            answer = client.get(address)
            assert answer.status_code == 502 and answer.headers["x-thingprism-error"] == "proxy_unreachable"
            assert relay.last_error and relay.last_error.code == "proxy_unreachable"
            with pytest.raises(httpx2.ProxyError, match="502"):
                client.get(f"https://127.0.0.1:{web.port}/")
    assert len(web.requests) == 1


def test_open_connections_end_with_the_proxy_and_with_the_relay(web: Site) -> None:
    waiting = socket.create_server(("127.0.0.1", 0))
    with http_proxy(waiting.getsockname()[1]) as proxy:
        relay = Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port), secret=False)
        sock = socket.create_connection(("127.0.0.1", relay.port), timeout=5)
        sock.sendall(b"CONNECT site.test:443 HTTP/1.1\r\n\r\n")
        far, _ = waiting.accept()
        assert _until(sock, b"\r\n\r\n").startswith(b"HTTP/1.1 200")
        far.sendall(b"ping")
        assert _until(sock, b"ping") == b"ping"
        relay.close()
        relay.close()  # closing twice is fine
        assert sock.recv(4) == b""
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", relay.port), timeout=1).recv(1)
        assert far.recv(1) == b""
    waiting.close()


def test_a_held_relay_cuts_what_is_open_and_lets_nothing_new_through(web: Site) -> None:
    waiting = socket.create_server(("127.0.0.1", 0))
    with (
        http_proxy(waiting.getsockname()[1]) as proxy,
        Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port), secret=False) as relay,
    ):
        sock = socket.create_connection(("127.0.0.1", relay.port), timeout=5)
        sock.sendall(b"CONNECT site.test:443 HTTP/1.1\r\n\r\n")
        far, _ = waiting.accept()
        assert _until(sock, b"\r\n\r\n").startswith(b"HTTP/1.1 200")
        relay.hold("出口换了国家，确认后才能继续")
        assert far.recv(1) == b""
        with httpx2.Client(proxy=relay.url, trust_env=False) as client:
            answer = client.get("http://site.test/")
            assert answer.status_code == 502 and "确认" in answer.text
            assert answer.headers["x-thingprism-error"] == "proxy_held"
        assert len(proxy.asked) == 1 and relay.last_error is None  # the proxy itself is fine
    waiting.close()
    with (
        http_proxy(web.port) as proxy,
        Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port)) as relay,
        _client(relay) as client,
    ):
        relay.hold("先等等")
        assert client.get("http://site.test/").status_code == 502
        relay.resume()
        assert client.get("http://site.test/").text == "hello"


def test_a_web_view_signs_in_with_the_one_time_password(web: Site) -> None:
    """How a browser does it: it is asked once, then sends the password with every request."""
    with http_proxy(web.port) as proxy, Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port)) as relay:
        assert relay.username and relay.password
        with socket.create_connection(("127.0.0.1", relay.port), timeout=5) as sock:
            sock.sendall(b"CONNECT site.test:443 HTTP/1.1\r\n\r\n")
            asked = _all(sock)
        assert asked.startswith(b"HTTP/1.1 407") and b"Proxy-Authenticate: Basic" in asked
        secret = base64.b64encode(f"{relay.username}:{relay.password}".encode())
        with socket.create_connection(("127.0.0.1", relay.port), timeout=5) as sock:
            # A WebSocket is an upgraded request inside a tunnel; the relay sees only the tunnel.
            sock.sendall(
                b"CONNECT site.test:443 HTTP/1.1\r\nProxy-Authorization: Basic " + secret + b"\r\n\r\n"
            )
            assert _until(sock, b"\r\n\r\n").startswith(b"HTTP/1.1 200")
            sock.sendall(
                b"GET /ws HTTP/1.1\r\nHost: site.test\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n"
            )
            assert _until(sock, b"hello").endswith(b"hello")
        assert web.requests[0][2]["upgrade"] == "websocket"


def test_one_side_may_finish_sending_before_the_answer_comes() -> None:
    server = socket.create_server(("127.0.0.1", 0))
    with (
        socks_proxy(server.getsockname()[1]) as proxy,
        Relay(ProxyEndpoint("socks5", "127.0.0.1", proxy.port), secret=False) as relay,
        socket.create_connection(("127.0.0.1", relay.port), timeout=5) as sock,
    ):
        sock.sendall(b"CONNECT site.test:9 HTTP/1.1\r\n\r\n")
        far, _ = server.accept()
        assert _until(sock, b"\r\n\r\n").startswith(b"HTTP/1.1 200")
        sock.sendall(b"question")
        sock.shutdown(socket.SHUT_WR)
        assert _all(far) == b"question"
        far.sendall(b"answer")
        far.close()
        assert _all(sock) == b"answer"
    server.close()


def test_the_one_time_password_keeps_other_programs_out(web: Site) -> None:
    with http_proxy(web.port) as proxy:
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port)
        with Relay(endpoint) as relay, Relay(endpoint) as other:
            assert relay.url != relay.server and relay.url.split("@")[0] != other.url.split("@")[0]
            for borrowed in (
                relay.server,
                relay.url.replace("//tp:", "//tp:x"),
                f"http://tp:@127.0.0.1:{relay.port}",
            ):
                with httpx2.Client(proxy=borrowed, trust_env=False) as client:
                    answer = client.get("http://site.test/")
                    assert answer.status_code == 407
                    assert answer.headers["x-thingprism-error"] == "relay_auth"
            assert not proxy.heads  # refused before the real proxy hears of it
            assert relay.last_error is None
        with Relay(endpoint, secret=False) as relay:
            assert relay.url == relay.server


def test_wrong_credentials_are_named_and_not_shown_to_the_client(web: Site) -> None:
    for make, kind in ((http_proxy, "http"), (socks_proxy, "socks5")):
        with make(web.port, auth=True) as proxy:
            for username, password in ((USER, "canary-secret"), (None, None)):
                endpoint = ProxyEndpoint(kind, "127.0.0.1", proxy.port, username, password)  # type: ignore[arg-type]
                with Relay(endpoint) as relay, _client(relay) as client:
                    answer = client.get("http://site.test/")
                    # A 407 passed on would make a browser ask for the proxy's password.
                    assert answer.status_code == 502 and "proxy-authenticate" not in answer.headers
                    assert answer.headers["x-thingprism-error"] == "proxy_auth"
                    assert "canary-secret" not in answer.text + str(answer.headers)
    assert not web.requests


@pytest.mark.parametrize(
    ("kind", "refuse", "code", "status"),
    [
        ("http", 403, "target_refused", 403),
        ("http", 503, "target_unreachable", 502),
        ("http", 405, "proxy_protocol", 502),
        ("socks5", 2, "target_refused", 403),
        ("socks5", 4, "target_unreachable", 502),
        ("socks5", 7, "proxy_protocol", 502),
        ("socks5", 99, "target_unreachable", 502),
    ],
)
def test_refusals_of_the_proxy_are_told_apart(
    web: Site, kind: ProxyKind, refuse: int, code: str, status: int
) -> None:
    with (http_proxy if kind == "http" else socks_proxy)(web.port) as proxy:
        proxy.refuse = refuse
        with Relay(ProxyEndpoint(kind, "127.0.0.1", proxy.port), secret=False) as relay:
            with socket.create_connection(("127.0.0.1", relay.port), timeout=5) as sock:
                sock.sendall(b"CONNECT site.test:443 HTTP/1.1\r\n\r\n")
                answer = _all(sock)
            assert answer.startswith(f"HTTP/1.1 {status} ".encode()) and code.encode() in answer
            # Only the proxy's own faults count against it.
            assert (relay.last_error is not None) == code.startswith("proxy_")


def test_the_wrong_type_is_explained(web: Site) -> None:
    with http_proxy(web.port) as http, socks_proxy(web.port) as socks:
        for kind, port in (
            ("socks5", http.port),
            ("http", socks.port),
            ("https", http.port),
            ("http", web.port),
        ):
            endpoint = ProxyEndpoint(kind, "127.0.0.1", port)  # type: ignore[arg-type]
            with Relay(endpoint, secret=False, connect_timeout=3) as relay:
                with socket.create_connection(("127.0.0.1", relay.port), timeout=10) as sock:
                    sock.sendall(b"CONNECT site.test:443 HTTP/1.1\r\n\r\n")
                    assert _all(sock).startswith(b"HTTP/1.1 502")
                assert relay.last_error and relay.last_error.code in ("proxy_protocol", "proxy_timeout")
    assert not http.asked and not socks.asked


def test_this_machine_and_its_network_are_refused(web: Site) -> None:
    with http_proxy(web.port) as proxy, Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port)) as relay:
        with _client(relay) as client:
            for host in ("localhost", "127.0.0.1", "192.168.1.1", "[::1]", "169.254.169.254"):
                assert client.get(f"http://{host}/").status_code == 403
        assert not proxy.heads and relay.last_error is None


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("localhost", True),
        ("app.localhost", True),
        ("10.1.2.3", True),
        ("::ffff:192.168.0.1", True),
        ("fe80::1", True),
        ("8.8.8.8", False),
        ("site.test", False),
        ("198.18.0.1", False),  # proxy programs hand out these for every site (fake-ip)
    ],
)
def test_local_addresses(host: str, local: bool) -> None:
    assert is_local(host) is local


@pytest.mark.parametrize(
    "request_bytes",
    [
        b"GET / HTTP/1.1\r\nHost: x\r\n\r\n",
        b"nonsense\r\n\r\n",
        b"CONNECT site.test HTTP/1.1\r\n\r\n",
        b"CONNECT site.test:0 HTTP/1.1\r\n\r\n",
        b"GET http:///x HTTP/1.1\r\n\r\n",
        b"GET http://site.test:abc/ HTTP/1.1\r\n\r\n",
    ],
)
def test_malformed_requests_are_answered(web: Site, request_bytes: bytes) -> None:
    with (
        http_proxy(web.port) as proxy,
        Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port), secret=False) as relay,
        socket.create_connection(("127.0.0.1", relay.port), timeout=5) as sock,
    ):
        sock.sendall(request_bytes)
        assert _all(sock).startswith((b"HTTP/1.1 400", b"HTTP/1.1 403"))
        assert not proxy.heads


def test_many_connections_at_once(web: Site) -> None:
    with socks_proxy(web.port) as proxy, Relay(ProxyEndpoint("socks5", "127.0.0.1", proxy.port)) as relay:
        failures: list[Exception] = []

        def work() -> None:
            try:
                with _client(relay) as client:
                    for _ in range(5):
                        assert client.get("http://site.test/").text == "hello"
            except Exception as exc:
                failures.append(exc)

        threads = [threading.Thread(target=work) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert not failures and len(web.requests) == 100


def test_secrets_stay_out_of_texts_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    endpoint = ProxyEndpoint("socks5", "127.0.0.1", free_port(), "u1", "canary-secret")
    with Relay(endpoint, secret=False) as relay, _client(relay) as client:
        answer = client.get("http://site.test/")
    shown = f"{endpoint!r} {endpoint.address} {relay.last_error} {answer.text} {caplog.text}"
    assert "canary-secret" not in shown and "canary-secret" in endpoint.url


def test_a_relay_can_come_back_at_its_old_address() -> None:
    endpoint = ProxyEndpoint("http", "127.0.0.1", free_port())
    first = Relay(endpoint, token="same-token")
    port, url = first.port, first.url
    with pytest.raises(OSError):
        Relay(endpoint, port=port, token="same-token")
    first.close()
    with Relay(endpoint, port=port, token="same-token") as second:
        assert second.url == url


def _start_process(tmp_path: Path, **settings: object) -> tuple[subprocess.Popen[str], Path]:
    path = tmp_path / "relay.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    command = [sys.executable, "-m", "thingprism.integrations.proxies.relay_process", "--config", str(path)]
    return subprocess.Popen(command, stdout=subprocess.PIPE, text=True), path  # noqa: S603


def test_a_relay_as_its_own_process(tmp_path: Path, web: Site) -> None:
    with http_proxy(web.port, auth=True) as proxy:
        process, path = _start_process(
            tmp_path,
            kind="http",
            host="127.0.0.1",
            port=proxy.port,
            username=USER,
            password=PASSWORD,
            token="tok-123",
        )
        assert process.stdout is not None
        line = process.stdout.readline()
        port = json.loads(line)["port"]
        assert "tok-123" not in line and not path.exists()  # the file with the password is gone
        with httpx2.Client(proxy=f"http://tp:tok-123@127.0.0.1:{port}", trust_env=False) as client:
            assert client.get("http://site.test/").text == "hello"
        process.send_signal(signal.SIGTERM)
        assert process.wait(10) == 0
        process.stdout.close()


def test_the_relay_process_ends_with_the_tool_it_serves(tmp_path: Path) -> None:
    tool = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    process, _ = _start_process(
        tmp_path, kind="http", host="127.0.0.1", port=free_port(), token="t", watch_pid=tool.pid
    )
    assert process.stdout is not None and "port" in process.stdout.readline()
    assert is_running(tool.pid) and is_running(os.getpid())
    tool.communicate(b"\n")
    assert process.wait(15) == 0 and not is_running(tool.pid)
    process.stdout.close()


def test_the_relay_process_refuses_bad_settings_without_quoting_them(tmp_path: Path) -> None:
    process, path = _start_process(tmp_path, kind="ftp", host="canary-secret", port=1)
    out, _ = process.communicate(timeout=30)
    assert process.returncode == 1 and "error" in out and "canary" not in out and not path.exists()


# ------------------------------------------------------------------ a browser, which cannot send a password

ASKS = """
import subprocess, sys, urllib.request
if sys.argv[2] == "helper":  # like a browser, whose network lives in a process of its own
    raise SystemExit(subprocess.call([sys.executable, "-c", sys.stdin.read(), sys.argv[1], "self"]))
input_ = sys.stdin.readline() if sys.argv[2] == "waits" else ""
opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": sys.argv[1]}))
try:
    print(opener.open("http://site.test/", timeout=20).read().decode())
except urllib.error.HTTPError as error:
    print(error.code, error.headers["X-ThingPrism-Error"])
"""


def _program(server: str, how: str) -> "subprocess.Popen[str]":
    pipe = subprocess.PIPE
    command = [sys.executable, "-c", ASKS, server, how]
    return subprocess.Popen(command, stdin=pipe, stdout=pipe, text=True)  # noqa: S603


@pytest.fixture
def private(web: Site) -> Iterator[tuple[Relay, Family, FakeProxy]]:
    family = Family()
    with (
        http_proxy(web.port) as proxy,
        Relay(ProxyEndpoint("http", "127.0.0.1", proxy.port), secret=False, family=family) as relay,
    ):
        yield relay, family, proxy


def test_this_system_tells_whose_a_connection_is() -> None:
    assert can_tell()


@pytest.mark.parametrize("how", ["waits", "helper"])
def test_only_the_program_and_its_helpers_get_in(private: tuple[Relay, Family, FakeProxy], how: str) -> None:
    relay, family, proxy = private
    ours = _program(relay.server, how)
    family.adopt(ours.pid)
    # Another program of the same user, at the same time.
    with httpx2.Client(proxy=relay.server, trust_env=False) as client:
        answer = client.get("http://site.test/")
    assert (answer.status_code, answer.headers["x-thingprism-error"]) == (403, "relay_auth")
    assert relay.strangers == 1 and not proxy.heads and relay.last_error is None
    out, _ = ours.communicate(ASKS if how == "helper" else "\n", timeout=30)
    assert out.strip() == "hello" and relay.strangers == 1


def test_a_program_that_is_faster_than_its_name_waits(private: tuple[Relay, Family, FakeProxy]) -> None:
    relay, family, _ = private
    ours = _program(relay.server, "self")
    threading.Timer(0.5, family.adopt, [ours.pid]).start()
    out, _ = ours.communicate(timeout=30)
    assert out.strip() == "hello"


def test_without_a_name_nobody_gets_in(
    private: tuple[Relay, Family, FakeProxy], monkeypatch: pytest.MonkeyPatch
) -> None:
    relay, family, proxy = private
    monkeypatch.setattr(families.Family.owns, "__kwdefaults__", {"wait": 0.1})
    out, _ = _program(relay.server, "self").communicate(timeout=30)
    assert out.strip() == "403 relay_auth" and not proxy.heads
    ended = _program(relay.server, "self")
    ended.communicate(timeout=30)
    with pytest.raises(LookupError):
        family.adopt(ended.pid)
    with pytest.raises(LookupError):  # the number is taken, but by a program that started at another time
        family.adopt(os.getpid(), started=1.0)
    out, _ = _program(relay.server, "self").communicate(timeout=30)
    assert out.strip() == "403 relay_auth"


def test_when_the_system_does_not_tell_nobody_gets_in(
    private: tuple[Relay, Family, FakeProxy], monkeypatch: pytest.MonkeyPatch
) -> None:
    relay, family, proxy = private

    def denied(*_: object, **__: object) -> None:
        raise families.psutil.AccessDenied

    monkeypatch.setattr(families.psutil.Process, "net_connections", denied)
    ours = _program(relay.server, "waits")
    family.adopt(ours.pid)
    out, _ = ours.communicate("\n", timeout=30)
    assert out.strip() == "403 relay_auth" and not proxy.heads and not can_tell()


def test_the_relay_process_learns_later_whom_it_serves(tmp_path: Path, web: Site) -> None:
    import psutil

    with http_proxy(web.port) as proxy:
        family = tmp_path / "family.json"
        process, _ = _start_process(
            tmp_path, kind="http", host="127.0.0.1", port=proxy.port, token=None, family_file=str(family)
        )
        assert process.stdout is not None
        server = f"http://127.0.0.1:{json.loads(process.stdout.readline())['port']}"
        ours = _program(server, "waits")
        fresh = tmp_path / "family.new"
        fresh.write_text(json.dumps({"pid": ours.pid, "started": psutil.Process(ours.pid).create_time()}))
        fresh.rename(family)
        out, _ = ours.communicate("\n", timeout=30)
        assert out.strip() == "hello" and not family.exists()
        out, _ = _program(server, "self").communicate(timeout=30)
        assert out.strip() == "403 relay_auth"
        process.terminate()
        assert process.wait(10) == 0
        process.stdout.close()
