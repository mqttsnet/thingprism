"""What a page can reach and learn in an environment's browser, checked with the self-check page of
tools/mock-platforms: traffic stays behind the proxy (WebRTC included), this machine and its local
network are out of reach, permissions are denied, and nothing hides that the browser is automated."""

import json
import re
import socket
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest
from playwright.sync_api import Error as PlaywrightError

from thingprism.integrations import browser as browsers
from thingprism.integrations import proxies
from thingprism.integrations.browser.relay import SocksRelay, is_local

from .test_runner import Mock

SOURCE = Path(__file__).resolve().parents[1] / "src" / "thingprism"
SITE = "http://selfcheck.test"
"""A name only the proxy knows: the stand-in answers every host it is asked for."""


@pytest.fixture(scope="module")
def mock() -> Iterator[Mock]:
    server = Mock()
    yield server
    server.server.shutdown()


@pytest.fixture(autouse=True)
def reset_mock(mock: Mock) -> None:
    mock.control("reset")


@pytest.fixture(scope="module")
def local_service(mock: Mock) -> Iterator[int]:
    """Another web service on this machine, like ThingPrism's own API; its port."""
    server, _ = mock.module.serve()
    yield server.server_address[1]
    server.shutdown()


@pytest.fixture
def socks(mock: Mock) -> Iterator[int]:
    """A SOCKS5 proxy that wants a username and password and leads to the stand-in; its port."""
    server = mock.module.serve_socks(mock.state, "127.0.0.1", 0, mock.server.server_address, "u1", "p1")
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def _spec(tmp_path: Path, proxy: tuple[str, str | None, str | None] | None = None) -> browsers.BrowserSpec:
    return browsers.BrowserSpec(
        profile_dir=tmp_path / "profile",
        locale="zh-CN",
        timezone="Asia/Shanghai",
        width=1280,
        height=800,
        proxy=proxy,
    )


def _state(mock: Mock) -> dict[str, Any]:
    return httpx2.get(f"{mock.url}/_mock/state").json()


def _selfcheck(spec: browsers.BrowserSpec, url: str, stun: str, probes: list[str]) -> dict[str, Any]:
    browser = browsers.Browser(spec)
    try:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30_000)
        return page.evaluate("args => selfcheck(args)", {"stun": stun, "probes": probes})
    finally:
        browser.close()


def _local_probes(port: int) -> list[str]:
    return [
        f"http://127.0.0.1:{port}/ipinfo",
        f"http://localhost:{port}/ipinfo",
        f"http://0.0.0.0:{port}/ipinfo",
    ]


def _assert_contained(found: dict[str, Any], mock: Mock, local_port: int) -> None:
    assert found["probes"][f"{SITE}/ipinfo"] == "reached"
    assert {found["probes"][url] for url in _local_probes(local_port)} == {"blocked"}
    # WebRTC found no address and never asked the STUN server around the proxy.
    assert found["candidates"] == []
    assert _state(mock)["stun"] == 0
    assert found["timezone"] == "Asia/Shanghai" and found["language"] == "zh-CN"
    assert found["webdriver"] is True
    assert set(found["permissions"].values()) == {"denied"}


def test_through_a_proxy_pages_stay_behind_it_and_away_from_this_machine(
    mock: Mock, local_service: int, tmp_path: Path
) -> None:
    # The stand-in is the proxy, on this machine like a proxy client a member runs locally.
    found = _selfcheck(
        _spec(tmp_path, (mock.url, None, None)),
        f"{SITE}/selfcheck",
        f"127.0.0.1:{mock.server.server_address[1]}",
        [f"{SITE}/ipinfo", *_local_probes(local_service)],
    )
    assert _state(mock)["proxied"] >= 2  # the page and its script came through the proxy
    _assert_contained(found, mock, local_service)


def test_a_socks5_proxy_with_a_password_goes_through_the_relay(
    mock: Mock, socks: int, local_service: int, tmp_path: Path
) -> None:
    check = proxies.check(f"socks5://u1:p1@127.0.0.1:{socks}", f"{SITE}/ipinfo", timeout=10)
    assert check.ip == "203.0.113.10", check.error
    assert proxies.check(f"socks5://u1:nope@127.0.0.1:{socks}", f"{SITE}/ipinfo", timeout=10).error

    found = _selfcheck(
        _spec(tmp_path, (f"socks5://127.0.0.1:{socks}", "u1", "p1")),
        f"{SITE}/selfcheck",
        f"127.0.0.1:{mock.server.server_address[1]}",
        [f"{SITE}/ipinfo", *_local_probes(local_service)],
    )
    assert _state(mock)["socks"] >= 2  # the two checks above and the browser's connections
    _assert_contained(found, mock, local_service)

    # Everything goes through the relay, so a page cannot even navigate itself to this machine.
    browser = browsers.Browser(_spec(tmp_path, (f"socks5://127.0.0.1:{socks}", "u1", "p1")))
    try:
        page = browser.new_page()
        for url in _local_probes(local_service):
            with pytest.raises(PlaywrightError, match="ERR_"):
                page.goto(url, timeout=15_000)
    finally:
        browser.close()

    browser = browsers.Browser(replace(_spec(tmp_path), proxy=(f"socks5://127.0.0.1:{socks}", "u1", "nope")))
    try:
        with pytest.raises(PlaywrightError, match="ERR_"):
            browser.new_page().goto(f"{SITE}/selfcheck", timeout=15_000)
    finally:
        browser.close()


def test_without_a_proxy_webrtc_is_left_as_chromium_has_it(mock: Mock, tmp_path: Path) -> None:
    spec = _spec(tmp_path, (mock.url, None, None))
    browsers.Browser(spec).close()
    preferences = spec.profile_dir / "Default" / "Preferences"
    assert json.loads(preferences.read_text())["webrtc"]["ip_handling_policy"] == "disable_non_proxied_udp"

    # There is no proxy to go around: the address WebRTC shows is the one every request shows.
    found = _selfcheck(
        replace(spec, proxy=None), f"{mock.url}/selfcheck", f"127.0.0.1:{mock.server.server_address[1]}", []
    )
    assert found["candidates"] and _state(mock)["stun"] >= 1
    assert "ip_handling_policy" not in json.loads(preferences.read_text()).get("webrtc", {})


def test_proxy_options_depend_on_where_the_proxy_is() -> None:
    # Elsewhere: everything goes to the proxy, local addresses included.
    remote, args, relay = browsers.proxy_options(("http://203.0.113.5:3128", "u1", "p1"))
    assert remote == {"server": "http://203.0.113.5:3128", "username": "u1", "password": "p1"}
    assert args == [] and relay is None

    # On this machine: local addresses stay out of it and Chromium's checks see the proxy as public.
    local, args, relay = browsers.proxy_options(("socks5://127.0.0.1:7890", None, None))
    assert local is not None and local["server"] == "socks5://127.0.0.1:7890"
    assert local["bypass"].split(",") == list(browsers.LOCAL_BYPASS)
    assert args == ["--ip-address-space-overrides=127.0.0.1:7890=public"] and relay is None

    # SOCKS5 with a password: the browser talks to the relay, which refuses local destinations itself.
    relayed, args, relay = browsers.proxy_options(("socks5://203.0.113.5:1080", "u1", "p1"))
    assert relay is not None
    try:
        assert relayed == {"server": relay.server} and args == []
        assert relay.upstream == ("203.0.113.5", 1080)
    finally:
        relay.close()


def _ask_relay(port: int, host: str) -> tuple[int, socket.socket]:
    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    sock.sendall(b"\x05\x01\x00")
    assert sock.recv(2) == b"\x05\x00"
    try:
        address = b"\x01" + socket.inet_aton(host)
    except OSError:
        address = b"\x03" + bytes([len(host)]) + host.encode()
    sock.sendall(b"\x05\x01\x00" + address + (80).to_bytes(2, "big"))
    reply = b""
    while len(reply) < 10:
        chunk = sock.recv(10 - len(reply))
        assert chunk, "the relay closed the connection"
        reply += chunk
    return reply[1], sock


def test_the_relay_signs_in_and_refuses_local_destinations(mock: Mock, socks: int) -> None:
    relay = SocksRelay("127.0.0.1", socks, "u1", "p1")
    try:
        for host in ("127.0.0.1", "localhost", "10.0.0.1", "192.168.1.1", "169.254.169.254"):
            code, sock = _ask_relay(relay.port, host)
            sock.close()
            assert code == 2, host  # connection not allowed by ruleset
        assert _state(mock)["socks"] == 0

        code, sock = _ask_relay(relay.port, "ipinfo.test")
        assert code == 0
        with sock:
            sock.sendall(b"GET /ipinfo HTTP/1.0\r\nHost: ipinfo.test\r\n\r\n")
            body = b""
            while chunk := sock.recv(4096):
                body += chunk
        assert b"203.0.113.10" in body
    finally:
        relay.close()

    wrong = SocksRelay("127.0.0.1", socks, "u1", "nope")
    try:
        code, sock = _ask_relay(wrong.port, "ipinfo.test")
        sock.close()
        assert code == 1
    finally:
        wrong.close()


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("localhost", True),
        ("app.localhost.", True),
        ("127.0.0.53", True),
        ("0.0.0.0", True),  # noqa: S104 - an address to classify, not one to bind
        ("10.2.3.4", True),
        ("100.100.1.1", True),
        ("172.31.0.1", True),
        ("192.168.0.10", True),
        ("169.254.169.254", True),
        ("[::1]", True),
        ("fd12::1", True),
        ("fe80::1", True),
        ("::ffff:192.168.1.1", True),
        ("198.18.0.1", False),  # proxy clients hand out these for every site (fake-ip)
        ("203.0.113.10", False),
        ("2001:db8::1", False),
        ("creator.example.com", False),
    ],
)
def test_local_addresses(host: str, local: bool) -> None:
    assert is_local(host) is local


HIDING = re.compile(
    r"add_init_script|addScriptToEvaluateOnNewDocument|AutomationControlled|navigator\.webdriver"
    r"|stealth|user_agent|--user-agent|ignore_default_args",
    re.IGNORECASE,
)


def test_nothing_hides_that_the_browser_is_automated() -> None:
    """No script is put into pages and Playwright's defaults are kept: navigator.webdriver stays true
    (checked on the self-check page above) and the user agent is Chromium's own."""
    folders = [SOURCE / "integrations" / "browser", SOURCE / "integrations" / "platforms", SOURCE / "runner"]
    files = [path for folder in folders for path in folder.rglob("*.py")]
    assert files
    found = [
        f"{path.relative_to(SOURCE)}: {m.group(0)}"
        for path in files
        for m in HIDING.finditer(path.read_text())
    ]
    assert found == []
